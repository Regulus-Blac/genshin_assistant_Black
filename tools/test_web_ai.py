"""Test the free DeepSeek web chat path against a local fake server."""
from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEST = ROOT / "build" / "web_ai"
if TEST.exists():
    shutil.rmtree(TEST, ignore_errors=True)
(TEST / "data").mkdir(parents=True)
(TEST / "journal").mkdir()
(TEST / "cache").mkdir()
os.environ["BLACK_DATA_DIR"] = str(TEST / "data")
os.environ["BLACK_JOURNAL_DIR"] = str(TEST / "journal")
os.environ["BLACK_CACHE_DIR"] = str(TEST / "cache")
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from black import ai, deepseek_web
from black.mainwindow import MainWindow
from black.pages.settings import SettingsDialog
from black.store import Store
from black.theme import apply_theme

TOKEN = "test-user-token-123"
POW_SALT = "fake-salt"
POW_EXPIRE = 1700000123
POW_ANSWER = 4242
POW_DIFFICULTY = 6000
REPLY = "我在。先把今晚的目标缩小一点：做二十分钟算法，再休息五分钟。"
THINKING = "（思维链：用户学不进去，先共情，再把任务拆小。这段绝不能出现在回答里）"

state = {
    "sessions_created": [],
    "sessions_deleted": [],
    "completions": [],
    "completion_headers": [],
    "invalid_pow": 0,
}


def make_challenge() -> dict:
    prefix = f"{POW_SALT}_{POW_EXPIRE}_"
    return {
        "algorithm": "DeepSeekHashV1",
        "challenge": deepseek_web.deepseek_hash_v1(f"{prefix}{POW_ANSWER}".encode()).hex(),
        "salt": POW_SALT,
        "signature": "fake-signature",
        "difficulty": POW_DIFFICULTY,
        "expire_at": POW_EXPIRE,
        "target_path": "/api/v0/chat/completion",
    }


def sse_body() -> bytes:
    chunks = [
        {"request_message_id": 1},
        {"v": {"response": {"status": "WIP", "fragments": []}}},
        {"v": {"response": {"status": "WIP", "fragments": [{"type": "THINK", "status": "WIP", "content": ""}]}}},
        {"p": "response/fragments/-1/content", "o": "APPEND", "v": THINKING},
        {"p": "response/fragments/-1/status", "o": "SET", "v": "FINISHED"},
        {"p": "response/fragments", "o": "APPEND", "v": [{"type": "RESPONSE", "status": "WIP", "content": "我在。"}]},
        {"p": "response", "o": "BATCH", "v": [{"p": "fragments/-1/content", "v": "先把今晚的目标缩小一点："}]},
        {"p": "response/fragments/-1/content", "o": "APPEND", "v": "做二十分钟算法，再休息五分钟。"},
        {"p": "response/fragments/-1/content", "o": "APPEND", "v": "FINISHED"},
        {"p": "response", "o": "BATCH", "v": [
            {"p": "accumulated_token_usage", "v": 58},
            {"p": "quasi_status", "v": "FINISHED"},
        ]},
        {"p": "response/status", "o": "SET", "v": "FINISHED"},
    ]
    lines = [": keep-alive", "event: message"]
    for chunk in chunks:
        lines.append("data: " + json.dumps(chunk, ensure_ascii=False))
        lines.append("")
    lines.append("data: [DONE]")
    lines.append("")
    return ("\n".join(lines) + "\n").encode("utf-8")


def envelope(biz_data: dict | None = None, code: int = 0, msg: str = "", biz_code: int = 0, biz_msg: str = "") -> dict:
    return {"code": code, "msg": msg, "data": {"biz_code": biz_code, "biz_msg": biz_msg, "biz_data": biz_data or {}}}


class Handler(BaseHTTPRequestHandler):
    def _json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        if self.headers.get("Authorization") == f"Bearer {TOKEN}":
            return True
        self._json({"code": 40003, "msg": "Invalid token", "data": None}, status=401)
        return False

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw or b"{}")
        except ValueError:
            payload = {}
        if self.path == "/api/v0/chat_session/create":
            if not self._authorized():
                return
            sid = f"session-{len(state['sessions_created']) + 1}"
            state["sessions_created"].append(sid)
            self._json(envelope({"chat_session": {"id": sid}}))
            return
        if self.path == "/api/v0/chat/create_pow_challenge":
            if not self._authorized():
                return
            self._json(envelope({"challenge": make_challenge()}))
            return
        if self.path == "/api/v0/chat/completion":
            if not self._authorized():
                return
            if not self._pow_ok():
                state["invalid_pow"] += 1
                self._json({"code": 40301, "msg": "INVALID_POW_RESPONSE", "data": None}, status=403)
                return
            state["completions"].append(payload)
            state["completion_headers"].append(
                {
                    "authorization": self.headers.get("Authorization"),
                    "platform": self.headers.get("x-client-platform"),
                    "version": self.headers.get("x-client-version"),
                    "bundle": self.headers.get("x-client-bundle-id"),
                    "locale": self.headers.get("x-client-locale"),
                    "origin": self.headers.get("Origin"),
                    "accept": self.headers.get("Accept"),
                }
            )
            data = sse_body()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path == "/api/v0/chat_session/delete":
            if not self._authorized():
                return
            state["sessions_deleted"].append(payload.get("chat_session_id"))
            self._json(envelope({}))
            return
        self._json({"code": 404, "msg": "not found", "data": None}, status=404)

    def _pow_ok(self) -> bool:
        header = self.headers.get("x-ds-pow-response", "")
        try:
            decoded = json.loads(base64.b64decode(header))
            prefix = f"{POW_SALT}_{POW_EXPIRE}_"
            answer = int(decoded.get("answer", -1))
            return (
                decoded.get("algorithm") == "DeepSeekHashV1"
                and decoded.get("salt") == POW_SALT
                and decoded.get("signature") == "fake-signature"
                and decoded.get("target_path") == "/api/v0/chat/completion"
                and answer == POW_ANSWER
                and decoded.get("challenge") == deepseek_web.deepseek_hash_v1(f"{prefix}{answer}".encode()).hex()
            )
        except Exception:
            return False

    def log_message(self, fmt, *args):
        pass


def check_pow_vectors() -> None:
    vectors = {
        b"": "e594808bc5b7151ac160c6d39a02e0a8e261ed588578403099e3561dc40c26b3",
        b"testsalt_1700000000_42": "d4a2ea58c89e40887c933484868380c6f803eaa8dc53a3b9df8e431b921a4f09",
        b"testsalt_1700000000_100000": "abea2f35796b65486e9be1b36f7878c66cab021e96faa473fdf4decd31f9ba30",
        b"abc123salt_1700000000_12345": "74b3b7452745b70e85eb32ee7f0a9ec0381d42dd5137b695da915e104fc390e1",
    }
    for raw, expected in vectors.items():
        got = deepseek_web.deepseek_hash_v1(raw).hex()
        assert got == expected, (raw, got)
    for answer, difficulty in ((0, 1500), (4321, 9000)):
        salt, expire = "unit-salt", 1700000000
        challenge = {
            "algorithm": "DeepSeekHashV1",
            "challenge": deepseek_web.deepseek_hash_v1(f"{salt}_{expire}_{answer}".encode()).hex(),
            "salt": salt,
            "signature": "sig",
            "difficulty": difficulty,
            "expire_at": expire,
            "target_path": "/api/v0/chat/completion",
        }
        got = deepseek_web.solve_pow(challenge)
        assert got == answer, (got, answer)
        decoded = json.loads(base64.b64decode(deepseek_web.build_pow_header(challenge, got)))
        assert decoded["answer"] == answer and decoded["target_path"] == "/api/v0/chat/completion"
    print("pow vectors OK")


def check_helpers() -> None:
    assert deepseek_web.normalize_web_token("  Bearer abc.def ") == "abc.def"
    assert deepseek_web.normalize_web_token(json.dumps({"value": "abc.def", "__version": "0"})) == "abc.def"
    assert deepseek_web.normalize_web_token("") == ""
    assert ai.configured_mode({}) == "web"
    assert ai.configured_mode({"ai_mode": "api"}) == "api"
    assert ai.configured_mode({"ai_mode": "weird"}) == "web"
    assert ai.active_mode({"ai_mode": "web", "web_token": ""}) == "offline"
    assert ai.active_mode({"ai_mode": "web", "web_token": f"Bearer {TOKEN}"}) == "web"
    assert ai.active_mode({"ai_mode": "api", "api_key": "", "web_token": TOKEN}) == "offline"
    assert ai.active_mode({"ai_mode": "api", "api_key": "k"}) == "api"
    prompt = ai.build_web_prompt(
        {"exams": [], "today_seconds": 1200, "today_text": "20 分钟", "active_name": "算法"},
        [{"role": "user", "content": "上一句"}, {"role": "assistant", "content": "上一答"}],
        "现在的问题",
    )
    assert "你是 Black" in prompt and "项目说明" not in prompt
    assert "项目说明" in ai.build_system_prompt({}, "软件怎么用")
    assert "旅行者：上一句" in prompt and "Black：上一答" in prompt
    assert prompt.rstrip().endswith("旅行者：现在的问题")
    print("helpers OK")


def check_client(base: str) -> None:
    prompt = ai.build_web_prompt({"exams": []}, [], "我有点学不进去")
    reply = deepseek_web.web_chat(f"Bearer {TOKEN}", prompt, base=base)
    assert reply == REPLY, reply
    assert "思维链" not in reply and "这段绝不能出现" not in reply
    assert len(state["completions"]) == 1
    payload = state["completions"][0]
    assert payload["thinking_enabled"] is False and payload["search_enabled"] is False
    assert payload["prompt"] == prompt
    assert payload["chat_session_id"] == "session-1"
    headers = state["completion_headers"][0]
    assert headers["platform"] == "web" and headers["version"] == "2.4.0"
    assert headers["bundle"] == "com.deepseek.chat" and headers["locale"] == "zh_CN"
    assert headers["origin"] == base and headers["authorization"] == f"Bearer {TOKEN}"
    assert state["invalid_pow"] == 0
    assert state["sessions_deleted"] == ["session-1"], state["sessions_deleted"]

    assert deepseek_web.web_chat(TOKEN, "查询最新天气", base=base, search=True) == REPLY
    assert state["completions"][-1]["search_enabled"] is True
    failed: list[str] = []
    bad = ai.WebChatWorker("wrong-token", "ping", base)
    bad.failed.connect(failed.append)
    bad.run()
    assert failed and "凭证" in failed[-1], failed
    print("client OK")


def check_ui(base: str) -> None:
    app = QApplication.instance()
    store = Store()
    store.update_settings(ai_mode="web", web_token=TOKEN, web_base=base, api_key="")

    window = MainWindow(store)
    window.show()
    QTest.qWait(400)
    window._goto_page(3)
    page = window.chat_page
    assert "网页版" in page.status.text(), page.status.text()
    assert page.banner.isHidden()

    before = len(state["completions"])
    sessions_before = len(state["sessions_created"])
    deleted_before = len(state["sessions_deleted"])
    page.input.setPlainText("我有点学不进去")
    page.send()
    waited = 0
    while waited < 20000 and not (store.chat and store.chat[-1]["role"] == "assistant"):
        QTest.qWait(100)
        waited += 100
    assert store.chat and store.chat[-1]["role"] == "assistant", store.chat
    assert store.chat[-1]["content"] == REPLY, store.chat[-1]
    assert "思维链" not in store.chat[-1]["content"]
    first_prompt = state["completions"][before]["prompt"]
    assert f"你是 {store.chat_speaker}" in first_prompt and "项目说明" not in first_prompt
    assert first_prompt.rstrip().endswith("旅行者：我有点学不进去")
    assert "二十分钟" not in first_prompt

    page.input.setPlainText("那英语呢？")
    page.send()
    waited = 0
    while waited < 20000 and not (len(store.chat) >= 4 and store.chat[-1]["role"] == "assistant"):
        QTest.qWait(100)
        waited += 100
    assert len(state["completions"]) == before + 2, state["completions"]
    second_prompt = state["completions"][before + 1]["prompt"]
    assert "我有点学不进去" in second_prompt and "二十分钟" in second_prompt
    assert second_prompt.rstrip().endswith("旅行者：那英语呢？")
    made = state["sessions_created"][sessions_before:]
    assert len(made) == 2 and made[0] != made[1], made
    assert state["sessions_deleted"][deleted_before:] == made, state["sessions_deleted"]
    assert state["invalid_pow"] == 0
    print("chat page OK")

    dlg = SettingsDialog(window, store)
    dlg.show()
    QTest.qWait(120)
    assert dlg._selected_ai_mode() == "web"
    assert dlg.web_box.isVisible() and not dlg.api_box.isVisible()
    api_btn = next(b for b in dlg.ai_mode_group.buttons() if b.property("ai_mode") == "api")
    api_btn.click()
    QTest.qWait(60)
    assert dlg._selected_ai_mode() == "api"
    assert dlg.api_box.isVisible() and not dlg.web_box.isVisible()
    web_btn = next(b for b in dlg.ai_mode_group.buttons() if b.property("ai_mode") == "web")
    web_btn.click()
    QTest.qWait(60)
    assert dlg.web_box.isVisible() and not dlg.api_box.isVisible()
    dlg.web_token_edit.setText(f"  Bearer {TOKEN}  ")
    before_test = len(state["completions"])
    dlg.test_btn.click()
    waited = 0
    while waited < 25000 and "连接成功" not in dlg.test_status.text():
        QTest.qWait(100)
        waited += 100
    assert "连接成功" in dlg.test_status.text(), dlg.test_status.text()
    assert len(state["completions"]) == before_test + 1
    dlg.copy_cmd_btn.click()
    assert "localStorage.userToken" in QApplication.clipboard().text()
    dlg._save()
    assert dlg.result_data is not None
    assert dlg.result_data["ai_mode"] == "web"
    assert dlg.result_data["web_token"] == TOKEN
    assert dlg.result_data["api_key"] == ""
    print("settings dialog OK")

    saved = dict(store.settings)
    store.settings.pop("ai_mode", None)
    store.settings["api_key"] = "sk-legacy"
    store._normalise()
    assert store.settings["ai_mode"] == "api", store.settings["ai_mode"]
    store.settings.pop("ai_mode", None)
    store.settings["api_key"] = ""
    store._normalise()
    assert store.settings["ai_mode"] == "web", store.settings["ai_mode"]
    store.settings.update(saved)
    store.save()
    print("legacy migration OK")

    window._shutdown()
    window.close()
    window.deleteLater()
    QTest.qWait(100)
    app.quit()


def main() -> int:
    check_pow_vectors()
    check_helpers()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    print("fake DeepSeek web on", port)
    check_client(base)
    check_ui(base)
    server.shutdown()
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
