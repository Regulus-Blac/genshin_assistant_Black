"""DeepSeek 网页版（chat.deepseek.com）的轻量客户端。

流程与浏览器一致：创建会话 -> 领取 DeepSeekHashV1 验证挑战并在本地求解 ->
发送 completion 请求并解析 SSE（只保留 RESPONSE 片段，丢弃 THINK 思维链）-> 删除临时会话。
登录凭证 userToken 只保存在本机 data/black.json。
"""
from __future__ import annotations

import base64
import json
import re
import struct

import requests

WEB_BASE = "https://chat.deepseek.com"
WEB_CLIENT_VERSION = "2.4.0"
WEB_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
COMPLETION_PATH = "/api/v0/chat/completion"
_AUTH_MESSAGE = "DeepSeek 网页版登录凭证已失效或填写有误，请到「接口设置」重新粘贴 userToken。"


class DeepSeekWebError(Exception):
    """网页版调用失败；消息可以直接展示给用户。"""


class WebAuthError(DeepSeekWebError):
    """登录凭证缺失、失效或被拒绝。"""


# ---------------------------------------------------------------------------
# DeepSeekHashV1：Keccak-f[1600] 跳过 round 0（只做 1..23 轮）的 SHA3-256 变体
# ---------------------------------------------------------------------------
_MASK64 = (1 << 64) - 1
_RC = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
_ROT_MAP = (
    (0, 0, 0), (1, 1, 10), (2, 62, 20), (3, 28, 5), (4, 27, 15),
    (5, 36, 16), (6, 44, 1), (7, 6, 11), (8, 55, 21), (9, 20, 6),
    (10, 3, 7), (11, 10, 17), (12, 43, 2), (13, 25, 12), (14, 39, 22),
    (15, 41, 23), (16, 45, 8), (17, 15, 18), (18, 21, 3), (19, 8, 13),
    (20, 18, 14), (21, 2, 24), (22, 61, 9), (23, 56, 19), (24, 14, 4),
)
_RATE = 136


def _keccak_f23_single(s: list[int]) -> list[int]:
    a = list(s)
    for rnd in range(1, 24):
        c = [a[x] ^ a[x + 5] ^ a[x + 10] ^ a[x + 15] ^ a[x + 20] for x in range(5)]
        d = [
            c[(x - 1) % 5] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & _MASK64)
            for x in range(5)
        ]
        for x in range(5):
            for y in range(5):
                a[x + 5 * y] ^= d[x]
        b = [0] * 25
        for src, rot, dst in _ROT_MAP:
            v = a[src]
            b[dst] = ((v << rot) | (v >> (64 - rot))) & _MASK64 if rot else v
        for y in range(0, 25, 5):
            for x in range(5):
                a[y + x] = b[y + x] ^ ((~b[y + (x + 1) % 5] & _MASK64) & b[y + (x + 2) % 5])
        a[0] ^= _RC[rnd]
    return a


def deepseek_hash_v1(data: bytes) -> bytes:
    s = [0] * 25
    off = 0
    while off + _RATE <= len(data):
        for i in range(_RATE // 8):
            s[i] ^= struct.unpack_from("<Q", data, off + i * 8)[0]
        s = _keccak_f23_single(s)
        off += _RATE
    final = bytearray(_RATE)
    rest = data[off:]
    final[: len(rest)] = rest
    final[len(rest)] = 0x06
    final[_RATE - 1] |= 0x80
    for i in range(_RATE // 8):
        s[i] ^= struct.unpack_from("<Q", final, i * 8)[0]
    s = _keccak_f23_single(s)
    return b"".join(struct.pack("<Q", s[i]) for i in range(4))


class _BatchKeccak:
    """一次排列 N 个候选 nonce：每个 64 位块是一条 lane，用位掩码避免块间进位。"""

    def __init__(self, lanes: int) -> None:
        n = self.n = lanes
        self.rep = ((1 << (64 * n)) - 1) // _MASK64
        self.all_ones = _MASK64 * self.rep
        self.high_bit = (1 << 63) * self.rep
        self.hi = [0] * 64
        self.lo = [0] * 64
        for r in range(1, 64):
            self.hi[r] = (_MASK64 ^ ((1 << r) - 1)) * self.rep
            self.lo[r] = ((1 << r) - 1) * self.rep
        self.rc_scaled = [0] + [_RC[r] * self.rep for r in range(1, 24)]

    def permute(self, a: list[int]) -> None:
        hi, lo, all_ones = self.hi, self.lo, self.all_ones
        rc = self.rc_scaled
        for rnd in range(1, 24):
            c0 = a[0] ^ a[5] ^ a[10] ^ a[15] ^ a[20]
            c1 = a[1] ^ a[6] ^ a[11] ^ a[16] ^ a[21]
            c2 = a[2] ^ a[7] ^ a[12] ^ a[17] ^ a[22]
            c3 = a[3] ^ a[8] ^ a[13] ^ a[18] ^ a[23]
            c4 = a[4] ^ a[9] ^ a[14] ^ a[19] ^ a[24]
            d0 = c4 ^ (((c1 << 1) & hi[1]) | ((c1 >> 63) & lo[1]))
            d1 = c0 ^ (((c2 << 1) & hi[1]) | ((c2 >> 63) & lo[1]))
            d2 = c1 ^ (((c3 << 1) & hi[1]) | ((c3 >> 63) & lo[1]))
            d3 = c2 ^ (((c4 << 1) & hi[1]) | ((c4 >> 63) & lo[1]))
            d4 = c3 ^ (((c0 << 1) & hi[1]) | ((c0 >> 63) & lo[1]))
            a[0] ^= d0; a[5] ^= d0; a[10] ^= d0; a[15] ^= d0; a[20] ^= d0
            a[1] ^= d1; a[6] ^= d1; a[11] ^= d1; a[16] ^= d1; a[21] ^= d1
            a[2] ^= d2; a[7] ^= d2; a[12] ^= d2; a[17] ^= d2; a[22] ^= d2
            a[3] ^= d3; a[8] ^= d3; a[13] ^= d3; a[18] ^= d3; a[23] ^= d3
            a[4] ^= d4; a[9] ^= d4; a[14] ^= d4; a[19] ^= d4; a[24] ^= d4
            b = [0] * 25
            for src, rot, dst in _ROT_MAP:
                v = a[src]
                if rot:
                    b[dst] = ((v << rot) & hi[rot]) | ((v >> (64 - rot)) & lo[rot])
                else:
                    b[dst] = v
            for y in range(0, 25, 5):
                b0, b1, b2, b3, b4 = b[y], b[y + 1], b[y + 2], b[y + 3], b[y + 4]
                a[y] = b0 ^ ((all_ones ^ b1) & b2)
                a[y + 1] = b1 ^ ((all_ones ^ b2) & b3)
                a[y + 2] = b2 ^ ((all_ones ^ b3) & b4)
                a[y + 3] = b3 ^ ((all_ones ^ b4) & b0)
                a[y + 4] = b4 ^ ((all_ones ^ b0) & b1)
            a[0] ^= rc[rnd]

    def _const_lane(self, word8: bytes) -> int:
        return int.from_bytes(word8 * self.n, "little")

    def solve(self, challenge_hex: str, salt: str, expire_at: int, difficulty: int) -> int | None:
        prefix = f"{salt}_{expire_at}_".encode()
        plen = len(prefix)
        target = bytes.fromhex(challenge_hex)
        t0, t1, t2, t3 = struct.unpack("<4Q", target)
        rep = self.rep
        t0 *= rep; t1 *= rep; t2 *= rep; t3 *= rep
        n_lanes = self.n
        max_d = len(str(max(difficulty - 1, 0)))
        for d in range(1, max_d + 1):
            start = 0 if d == 1 else 10 ** (d - 1)
            end = min(difficulty, 10 ** d)
            if start >= end:
                continue
            total_len = plen + d
            if total_len + 1 > _RATE:
                raise DeepSeekWebError("DeepSeek 网页版的验证参数过长，请稍后重试。")
            base = bytearray(_RATE)
            base[:plen] = prefix
            base[total_len] = 0x06
            base[_RATE - 1] |= 0x80
            const_words = [self._const_lane(bytes(base[w * 8:(w + 1) * 8])) for w in range(17)]
            vary_lo = plen // 8
            vary_hi = (plen + d - 1) // 8
            buf_size = 8 * n_lanes
            for batch_start in range(start, end, n_lanes):
                count = min(n_lanes, end - batch_start)
                bufs = {w: bytearray(buf_size) for w in range(vary_lo, vary_hi + 1)}
                for i in range(n_lanes):
                    nonce = batch_start + i if i < count else start
                    digits = str(nonce).encode()
                    for w in range(vary_lo, vary_hi + 1):
                        w_start = w * 8
                        a = max(plen, w_start)
                        bnd = min(plen + d, w_start + 8)
                        seg = digits[a - plen:bnd - plen]
                        if seg:
                            buf = bufs[w]
                            off = i * 8 + (a - w_start)
                            buf[off:off + len(seg)] = seg
                a_state = [0] * 25
                for w in range(17):
                    if w in bufs:
                        a_state[w] = const_words[w] | int.from_bytes(bufs[w], "little")
                    else:
                        a_state[w] = const_words[w]
                self.permute(a_state)
                nz = (a_state[0] ^ t0) | (a_state[1] ^ t1) | (a_state[2] ^ t2) | (a_state[3] ^ t3)
                flag = (nz - rep) & (self.all_ones ^ nz) & self.high_bit
                while flag:
                    lowbit = flag & -flag
                    pos = lowbit.bit_length() - 1
                    idx = pos // 64
                    flag ^= lowbit
                    if idx < count:
                        nonce = batch_start + idx
                        if deepseek_hash_v1(prefix + str(nonce).encode()) == target:
                            return nonce
        return None


_SOLVERS: dict[int, _BatchKeccak] = {}


def _solver(lanes: int = 256) -> _BatchKeccak:
    solver = _SOLVERS.get(lanes)
    if solver is None:
        solver = _BatchKeccak(lanes)
        _SOLVERS[lanes] = solver
    return solver


def solve_pow(challenge: dict, lanes: int = 256) -> int:
    algorithm = str(challenge.get("algorithm") or "")
    if algorithm and "DeepSeekHash" not in algorithm:
        raise DeepSeekWebError(f"DeepSeek 网页版发来了暂不支持的验证算法：{algorithm}")
    challenge_hex = str(challenge.get("challenge") or "").strip()
    salt = str(challenge.get("salt") or "")
    try:
        expire_at = int(challenge.get("expire_at"))
        difficulty = int(challenge.get("difficulty") or 0)
        target = bytes.fromhex(challenge_hex)
    except (TypeError, ValueError):
        raise DeepSeekWebError("DeepSeek 网页版的验证参数不完整，请稍后重试。") from None
    if len(target) != 32 or difficulty <= 0:
        raise DeepSeekWebError("DeepSeek 网页版的验证参数不完整，请稍后重试。")
    answer = _solver(lanes).solve(challenge_hex, salt, expire_at, difficulty)
    if answer is None:
        raise DeepSeekWebError("没能通过 DeepSeek 网页版的本地验证，请再试一次。")
    return answer


def build_pow_header(challenge: dict, answer: int) -> str:
    payload = {
        "algorithm": str(challenge.get("algorithm") or "DeepSeekHashV1"),
        "challenge": str(challenge.get("challenge") or ""),
        "salt": str(challenge.get("salt") or ""),
        "answer": int(answer),
        "signature": str(challenge.get("signature") or ""),
        "target_path": str(challenge.get("target_path") or COMPLETION_PATH),
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return base64.b64encode(raw).decode("ascii")


# ---------------------------------------------------------------------------
# 登录凭证
# ---------------------------------------------------------------------------
def normalize_web_token(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    if text[:1] in "\"'":
        text = text.strip("\"'").strip()
    if text.lower().startswith("bearer "):
        text = text[7:].strip()
    if text.startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError:
            obj = None
        if isinstance(obj, dict) and isinstance(obj.get("value"), str):
            text = obj["value"]
    return "".join(text.split())


# ---------------------------------------------------------------------------
# SSE：JSON-Patch 风格协议 -> 只取 RESPONSE 正文
# ---------------------------------------------------------------------------
_SENTINELS = frozenset(("FINISHED", "THINKING", "SEARCHING"))
_TRAILING_FINISHED = re.compile(r"FINISHED\s*$")
_FRAGMENT_PATH = re.compile(r"fragments/(-?\d+)(?:/|$)")


class _DeltaState:
    def __init__(self) -> None:
        self.fragment_types: dict[int, str] = {}
        self.active_frag_index = 0
        self.fragment_count = 0

    @property
    def active_type(self) -> str | None:
        return self.fragment_types.get(self.active_frag_index)


def _clean_delta(text: str) -> str:
    if not text:
        return ""
    if text.strip() in _SENTINELS:
        return ""
    return _TRAILING_FINISHED.sub("", text)


def _is_thinking_type(kind: str | None) -> bool:
    return bool(kind) and "THINK" in kind.upper()


def _is_response_type(kind: str | None) -> bool:
    if not kind:
        return True
    upper = kind.upper()
    return upper == "RESPONSE" or "RESPONSE" in upper or upper in ("TEXT", "CONTENT")


def _fragment_type_for(path: str | None, state: _DeltaState) -> str | None:
    if not path:
        return state.active_type
    match = _FRAGMENT_PATH.search(path)
    if not match:
        return None
    idx = int(match.group(1))
    if idx >= 0:
        return state.fragment_types.get(idx)
    return state.active_type


def _extract_delta(chunk: dict, state: _DeltaState) -> tuple[str, str]:
    v = chunk.get("v")
    p = chunk.get("p")
    o = chunk.get("o")
    # 完整状态块 {"v": {"response": {"status": ..., "fragments": [{type, content}]}}}
    if isinstance(v, dict):
        response = v.get("response")
        fragments = response.get("fragments") if isinstance(response, dict) else None
        if isinstance(fragments, list):
            thinking = ""
            content = ""
            for i, frag in enumerate(fragments):
                if not isinstance(frag, dict):
                    continue
                raw = frag.get("content")
                if isinstance(raw, str):
                    text = _clean_delta(raw)
                    if text:
                        if _is_thinking_type(frag.get("type")):
                            thinking += text
                        elif _is_response_type(frag.get("type")):
                            content += text
                kind = frag.get("type")
                if kind:
                    state.fragment_types[i] = str(kind)
            if fragments:
                state.active_frag_index = len(fragments) - 1
                state.fragment_count = len(fragments)
            return thinking, content
        return "", ""
    # 新增 fragment 块 {"p": "response/fragments", "o": "APPEND", "v": [{type, content}]}
    if p == "response/fragments" and o != "BATCH" and isinstance(v, list):
        thinking = ""
        content = ""
        for frag in v:
            if not isinstance(frag, dict):
                continue
            raw = frag.get("content")
            if isinstance(raw, str):
                text = _clean_delta(raw)
                if text:
                    if _is_thinking_type(frag.get("type")):
                        thinking += text
                    elif _is_response_type(frag.get("type")):
                        content += text
            kind = frag.get("type")
            if kind:
                state.fragment_types[state.fragment_count] = str(kind)
                state.fragment_count += 1
                state.active_frag_index = state.fragment_count - 1
        return thinking, content
    # A batch can start with a SEARCH -> RESPONSE transition, then append the answer.
    if o == "BATCH" and isinstance(v, list):
        result = []
        for item in v:
            if not isinstance(item, dict):
                continue
            path = item.get("p") or ""
            if not isinstance(path, str):
                continue
            if p and not path.startswith("response/"):
                path = f"{p}/{path}".rstrip("/")
            _, answer = _extract_delta({**item, "p": path}, state)
            result.append(answer)
        return "", "".join(result)
    if isinstance(p, str) and p.endswith("/type") and isinstance(v, str):
        match = _FRAGMENT_PATH.search(p)
        if match:
            index = int(match[1])
            if index < 0:
                index = state.active_frag_index
            state.fragment_types[index] = v
            state.active_frag_index = index
            state.fragment_count = max(state.fragment_count, index + 1)
        return "", ""
    # 增量追加块 {"p": "response/fragments/-1/content", "o": "APPEND", "v": "..."}
    if isinstance(v, str):
        text = _clean_delta(v)
        if not text:
            return "", ""
        kind = _fragment_type_for(p if isinstance(p, str) else None, state)
        if _is_thinking_type(kind):
            return text, ""
        if not _is_response_type(kind) or (p and not (
            p in ("response/content", "content") or re.fullmatch(r"(?:response/)?fragments/-?\d+/content", p)
        )):
            return "", ""
        return "", text
    # 元数据 / 控制块
    return "", ""


def _consume_completion(lines) -> str:
    state = _DeltaState()
    parts: list[str] = []
    event = ""
    for raw in lines:
        if not raw:
            continue
        line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else str(raw).strip()
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            chunk = json.loads(data)
        except ValueError:
            continue
        if not isinstance(chunk, dict):
            continue
        if event == "error" or chunk.get("error") or chunk.get("code") not in (None, 0, "0"):
            raise DeepSeekWebError("DeepSeek 网页版返回了错误事件，请稍后重试或关闭搜索。")
        _, content = _extract_delta(chunk, state)
        event = ""
        if content:
            parts.append(content)
    return "".join(parts).strip()


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _normalize_base(base: str) -> str:
    base = str(base or "").strip().rstrip("/")
    return base or WEB_BASE


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _headers(base: str, token: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {
        "User-Agent": WEB_USER_AGENT,
        "Accept": "*/*",
        "Content-Type": "application/json",
        "x-client-bundle-id": "com.deepseek.chat",
        "x-client-locale": "zh_CN",
        "x-client-platform": "web",
        "x-client-timezone-offset": "28800",
        "x-client-version": WEB_CLIENT_VERSION,
        "Referer": base + "/",
        "Origin": base,
        "Authorization": "Bearer " + token,
    }
    if extra:
        headers.update(extra)
    return headers


def _looks_like_auth(code: int, msg: str) -> bool:
    if code in (40001, 40002, 40003):
        return True
    low = (msg or "").lower()
    return any(word in low for word in ("token", "unauthorized", "expired", "not login", "login required", "invalid jwt"))


def _post(http: requests.Session, url: str, *, headers: dict, payload: dict, timeout, stream: bool = False, action: str):
    try:
        return http.post(url, headers=headers, json=payload, timeout=timeout, stream=stream)
    except requests.Timeout:
        raise DeepSeekWebError(f"DeepSeek 网页版{action}超时，请稍后再试。") from None
    except requests.RequestException:
        raise DeepSeekWebError("连接不上 DeepSeek 网页版，请检查网络后再试。") from None


def _biz_data(http: requests.Session, base: str, token: str, path: str, payload: dict, *, action: str, timeout) -> dict:
    r = _post(http, base + path, headers=_headers(base, token), payload=payload, timeout=timeout, action=action)
    try:
        try:
            body = r.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            if r.status_code in (401, 403):
                raise WebAuthError(_AUTH_MESSAGE)
            raise DeepSeekWebError(f"DeepSeek 网页版{action}返回了无法识别的内容（HTTP {r.status_code}）。")
        code = _int(body.get("code"))
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        biz_code = _int(data.get("biz_code"))
        biz = data.get("biz_data") if isinstance(data.get("biz_data"), dict) else {}
        msg = str(body.get("msg") or data.get("biz_msg") or biz.get("msg") or "").strip()
        if r.status_code == 200 and code == 0 and biz_code == 0:
            return biz
        if r.status_code == 401 or _looks_like_auth(code, msg) or _looks_like_auth(biz_code, msg):
            raise WebAuthError(_AUTH_MESSAGE)
        raise DeepSeekWebError(f"DeepSeek 网页版{action}失败：{msg or f'HTTP {r.status_code}'}")
    finally:
        r.close()


def create_session(http: requests.Session, base: str, token: str, *, timeout=(12, 30)) -> str:
    biz = _biz_data(
        http, base, token, "/api/v0/chat_session/create", {"agent": "chat"}, action="创建会话", timeout=timeout
    )
    chat_session = biz.get("chat_session") if isinstance(biz.get("chat_session"), dict) else {}
    session_id = str(biz.get("id") or chat_session.get("id") or "").strip()
    if not session_id:
        raise DeepSeekWebError("DeepSeek 网页版没有返回会话编号，接口可能已更新。")
    return session_id


def create_pow_challenge(http: requests.Session, base: str, token: str, *, timeout=(12, 30)) -> dict:
    biz = _biz_data(
        http,
        base,
        token,
        "/api/v0/chat/create_pow_challenge",
        {"target_path": COMPLETION_PATH},
        action="领取验证",
        timeout=timeout,
    )
    challenge = biz.get("challenge")
    if not isinstance(challenge, dict) or not str(challenge.get("challenge") or "").strip():
        raise DeepSeekWebError("DeepSeek 网页版没有返回验证挑战，接口可能已更新。")
    return challenge


def delete_session(http: requests.Session, base: str, token: str, session_id: str, *, timeout=(5, 8)) -> None:
    try:
        _biz_data(
            http,
            base,
            token,
            "/api/v0/chat_session/delete",
            {"chat_session_id": session_id},
            action="删除会话",
            timeout=timeout,
        )
    except Exception:
        pass


def _stream_completion(
    http: requests.Session,
    base: str,
    token: str,
    session_id: str,
    prompt: str,
    pow_header: str,
    *,
    timeout,
    search=False,
) -> str:
    payload = {
        "chat_session_id": session_id,
        "parent_message_id": None,
        "model_type": "default",
        "prompt": prompt,
        "ref_file_ids": [],
        "thinking_enabled": False,
        "search_enabled": bool(search),
        "action": None,
        "preempt": False,
    }
    headers = _headers(base, token, {"x-ds-pow-response": pow_header})
    r = _post(http, base + COMPLETION_PATH, headers=headers, payload=payload, timeout=timeout, stream=True, action="回答")
    try:
        if r.status_code != 200:
            try:
                body = r.json()
            except ValueError:
                body = None
            if isinstance(body, dict):
                code = _int(body.get("code"))
                data = body.get("data") if isinstance(body.get("data"), dict) else {}
                biz = data.get("biz_data") if isinstance(data.get("biz_data"), dict) else {}
                msg = str(body.get("msg") or data.get("biz_msg") or biz.get("msg") or "").strip()
                if r.status_code == 401 or _looks_like_auth(code, msg) or _looks_like_auth(_int(data.get("biz_code")), msg):
                    raise WebAuthError(_AUTH_MESSAGE)
                raise DeepSeekWebError(f"DeepSeek 网页版拒绝了这次提问：{msg or f'HTTP {r.status_code}'}")
            if r.status_code == 401:
                raise WebAuthError(_AUTH_MESSAGE)
            raise DeepSeekWebError(f"DeepSeek 网页版拒绝了这次提问（HTTP {r.status_code}）。")
        content_type = str(r.headers.get("Content-Type") or "").lower()
        if "application/json" in content_type:
            try:
                body = r.json()
            except ValueError:
                body = None
            code = _int(body.get("code")) if isinstance(body, dict) else 0
            data = body.get("data") if isinstance(body, dict) and isinstance(body.get("data"), dict) else {}
            msg = str(body.get("msg") or data.get("biz_msg") or "").strip() if isinstance(body, dict) else ""
            if _looks_like_auth(code, msg):
                raise WebAuthError(_AUTH_MESSAGE)
            raise DeepSeekWebError(f"DeepSeek 网页版拒绝了这次提问：{msg or '请稍后重试'}")
        try:
            return _consume_completion(r.iter_lines(chunk_size=512))
        except DeepSeekWebError:
            raise
        except Exception as exc:
            timed_out = isinstance(exc, requests.Timeout) or "timeout" in type(exc).__name__.lower()
            if timed_out or "timed out" in str(exc).lower():
                raise DeepSeekWebError("DeepSeek 网页版回答超时，请稍后再试。") from None
            raise DeepSeekWebError("读取 DeepSeek 网页版回答时连接中断，请稍后再试。") from None
    finally:
        r.close()


def web_chat(token: str, prompt: str, *, base: str = "", timeout=(12, 90), search=False) -> str:
    """通过网页版问一次问题，返回正式回答正文（不含思维链）。"""
    token = normalize_web_token(token)
    if not token:
        raise WebAuthError("还没有填写 DeepSeek 网页版登录凭证，请到「接口设置」粘贴。")
    prompt = str(prompt or "").strip()
    if not prompt:
        raise DeepSeekWebError("要发送的内容是空的。")
    base = _normalize_base(base)
    http = requests.Session()
    session_id = ""
    try:
        session_id = create_session(http, base, token, timeout=(timeout[0], min(timeout[1], 30)))
        challenge = create_pow_challenge(http, base, token, timeout=(timeout[0], min(timeout[1], 30)))
        answer = solve_pow(challenge)
        header = build_pow_header(challenge, answer)
        reply = _stream_completion(http, base, token, session_id, prompt, header, timeout=timeout, search=search)
    finally:
        if session_id:
            delete_session(http, base, token, session_id)
        http.close()
    if not reply:
        raise DeepSeekWebError("DeepSeek 网页版未返回可显示的正文，请尝试切换搜索模式。")
    return reply


def test_connection(token: str, base: str = "") -> str:
    return web_chat(token, "这是一次连接测试。请只回复四个字：连接成功。", base=base, timeout=(12, 60))
