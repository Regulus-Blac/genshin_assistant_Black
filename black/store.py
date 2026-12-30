from __future__ import annotations

import json
import logging
import os
import shutil
import uuid
from collections import defaultdict
from datetime import date as date_cls
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

from . import styles

from .levels import (
    format_duration,
    format_short_duration,
    level_info,
)
from .paths import (
    CONFIG_PATH,
    DATA_DIR,
    JOURNAL_DIR,
    MUSIC,
    ensure_dirs,
)

log = logging.getLogger(__name__)
STYLE_FIELDS = ("character", "look", "art", "character_order", "whisper_avatar")

WEEKDAYS = "一二三四五六日"
APP_VERSION = 1
MAX_SESSIONS = 6000
MAX_CHAT = 120
USER_NOTES_MARKER = "<!-- BLACK:USER-NOTES -->"

DEFAULT_SETTINGS: dict[str, Any] = {
    "user_name": styles.base["user"],
    "assistant_name": "Black",
    "quote_interval_min": 20,
    "desktop_whisper": True,
    "voice_enabled": True,
    "voice_loose": True,
    "tts_enabled": False,
    "tts_rate": -1,
    "always_on_top": False,
    "close_to_tray": True,
    "music_folder": str(MUSIC),
    "music_volume": 42,
    "sound_volume": 80,
    "auto_play_bgm": False,
    "music_mode": "sequence",
    "music_rate": 1.0,
    "local_order": [],
    "last_local_track": "",
    "whisper_avatar": "@stage",
    "visited_packs": [styles.DEFAULT],
    "companion_migrated": True,
    "character": styles.base["default"],
    "character_order": [],
    "show_extra_art": True,
    "look": "",
    "appearance": "dark",
    "api_base": "https://api.deepseek.com",
    "api_model": "deepseek-flash",
    "api_key": "",
    "ai_mode": "web",
    "web_token": "",
    "art": "art_snow.jpg",
    "first_run_done": False,
}


def _default_exams() -> list[dict]:
    return [
        {
            "id": "cet6",
            "name": "六级考试",
            "short": "CET-6",
            "date": "2026-12-12",
            "time": "15:00",
            "end_time": "17:25",
            "note": "全国大学英语六级笔试 · 记得打印准考证",
            "element": "hydro",
            "color": "#72cfd9",
        },
        {
            "id": "algorithm",
            "name": "算法考试",
            "short": "ALGORITHM",
            "date": "2026-12-26",
            "time": "09:00",
            "end_time": "11:00",
            "note": "示例日期，点开卡片改成你的真实考试时间",
            "element": "electro",
            "color": "#b79bea",
        },
    ]


def _default_subjects() -> list[dict]:
    now = datetime.now().isoformat(timespec="seconds")
    return [
        {
            "id": "algo",
            "name": "算法",
            "element": "dendro",
            "color": "#96cc8e",
            "goal_min": 90,
            "note": "刷题 · 复杂度 · 手写模板",
            "created": now,
            "days": {},
            "seen_level": 1,
        },
        {
            "id": "english",
            "name": "英语",
            "element": "hydro",
            "color": "#73cfe0",
            "goal_min": 45,
            "note": "六级听力 · 阅读 · 单词",
            "created": now,
            "days": {},
            "seen_level": 1,
        },
        {
            "id": "research",
            "name": "科研",
            "element": "electro",
            "color": "#c1a0eb",
            "goal_min": 60,
            "note": "论文 · 实验 · 笔记",
            "created": now,
            "days": {},
            "seen_level": 1,
        },
    ]


def _default_data() -> dict:
    return {
        "version": APP_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "settings": dict(DEFAULT_SETTINGS),
        "exams": _default_exams(),
        "subjects": _default_subjects(),
        "active": None,
        "sessions": [],
        "playlists": [
            {"id": "local", "name": "本地曲库", "builtin": True, "tracks": []},
        ],
        "launches": 1,
    }


def _dt(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _today_key(d: date_cls | datetime | None = None) -> str:
    d = d or date_cls.today()
    if isinstance(d, datetime):
        d = d.date()
    return d.isoformat()


def _parse_date(value: str) -> date_cls | None:
    try:
        return date_cls.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _safe_slug(value: str) -> str:
    out = "".join(ch for ch in value.strip().lower() if ch.isalnum() or ch in "-_")
    return out[:24] or uuid.uuid4().hex[:8]


class Store:
    """Local JSON store for timers, streaks, exams and journal entries."""

    def __init__(
        self,
        config_path: Path | None = None,
        journal_dir: Path | None = None,
        *,
        now: datetime | None = None,
    ) -> None:
        ensure_dirs()
        self.config_path = Path(config_path) if config_path else CONFIG_PATH
        self.journal_dir = Path(journal_dir) if journal_dir else JOURNAL_DIR
        self.journal_dir.mkdir(parents=True, exist_ok=True)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.data: dict = {}
        self.recovered_note: str = ""
        self._last_saved: datetime | None = None
        self._load(now=now)
        self._backup_once()
        self.cleanup_v20_reef()
        self._load_style(self.settings.get("style_pack", styles.DEFAULT))
        self.data["launches"] = int(self.data.get("launches", 0)) + 1
        self.save()

    # ------------------------------------------------------------------ load
    def _load(self, *, now: datetime | None = None) -> None:
        now = now or datetime.now()
        if not self.config_path.exists():
            self.data = _default_data()
            self.save()
            return
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("not an object")
        except Exception:
            # Keep a rescue copy, then start fresh rather than crash on launch.
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            rescue = self.config_path.with_name(f"black.corrupt-{stamp}.json")
            try:
                shutil.copyfile(self.config_path, rescue)
            except Exception:
                pass
            self.data = _default_data()
            self.recovered_note = "配置文件无法读取，已启用一份新的本地数据。"
            self.save()
            return

        self.data = raw
        self._normalise()
        self._recover_active(now=now)
        self._normalise_seen_levels()
        self.save()

    def _normalise(self) -> None:
        data = self.data
        data.setdefault("version", APP_VERSION)
        data.setdefault("created_at", datetime.now().isoformat(timespec="seconds"))
        if not isinstance(data.get("settings"), dict):
            data["settings"] = {}
        settings = data["settings"]
        if not settings.get("companion_migrated"):
            settings["whisper_avatar"] = "@stage"
            settings["companion_migrated"] = True
        if "ai_mode" not in settings:
            # 1.9.3 之前只支持 API：填过 Key 的老用户留在 API，其余新默认走免费网页版。
            settings["ai_mode"] = "api" if str(settings.get("api_key", "") or "").strip() else "web"
        for k, v in DEFAULT_SETTINGS.items():
            settings.setdefault(k, v)
        if str(settings.get("ai_mode", "web")).lower() not in ("web", "api"):
            settings["ai_mode"] = "web"
        # Migrate the old bundled DeepSeek example to the current official
        # defaults, but only while the user hasn't supplied a key of their own.
        if (
            not str(settings.get("api_key", "") or "").strip()
            and str(settings.get("api_base", "")) == "https://api.deepseek.com/v1"
            and str(settings.get("api_model", "")) == "deepseek-chat"
        ):
            settings["api_base"] = "https://api.deepseek.com"
            settings["api_model"] = "deepseek-flash"
        if not settings.get("character"):
            settings["character"] = styles.base["default"]
        if str(settings.get("appearance", "dark")).lower() not in ("dark", "light", "day"):
            settings["appearance"] = "dark"
        if "exams" not in data or not isinstance(data.get("exams"), list):
            data["exams"] = _default_exams()
        if "subjects" not in data or not isinstance(data.get("subjects"), list):
            data["subjects"] = _default_subjects()
        if not isinstance(data.get("sessions"), list):
            data["sessions"] = []
        data["sessions"] = data["sessions"][-MAX_SESSIONS:]
        self._normalise_playlists(data)
        # Timers: 1.7 allows several subjects to run at the same time.  Older
        # files kept exactly one timer in "active"; fold it into the new list.
        legacy = data.get("active")
        actives = data.get("actives")
        if not isinstance(actives, list):
            actives = []
        if isinstance(legacy, dict) and legacy.get("subject_id") and legacy.get("started_at"):
            if not any(item.get("subject_id") == legacy["subject_id"] for item in actives if isinstance(item, dict)):
                actives.append(legacy)
        clean_actives = []
        seen: set[str] = set()
        for entry in actives:
            if not isinstance(entry, dict):
                continue
            sid = str(entry.get("subject_id") or "")
            if not sid or sid in seen or not entry.get("started_at"):
                continue
            seen.add(sid)
            clean_actives.append(
                {
                    "subject_id": sid,
                    "started_at": str(entry["started_at"]),
                    "heartbeat": str(entry.get("heartbeat") or entry["started_at"]),
                }
            )
        data["actives"] = clean_actives
        data["active"] = None
        data.setdefault("launches", 0)

        clean_subjects = []
        for sub in data["subjects"]:
            if not isinstance(sub, dict):
                continue
            sub.setdefault("id", uuid.uuid4().hex[:8])
            sub.setdefault("name", "未命名")
            sub.setdefault("element", "anemo")
            sub.setdefault("color", "#d9bc7d")
            sub.setdefault("goal_min", 60)
            sub.setdefault("note", "")
            sub.setdefault("created", datetime.now().isoformat(timespec="seconds"))
            if not isinstance(sub.get("days"), dict):
                sub["days"] = {}
            sub["days"] = {
                str(k): max(0, int(v))
                for k, v in sub["days"].items()
                if _parse_date(str(k)) is not None and isinstance(v, (int, float))
            }
            sub["goal_min"] = max(5, min(720, int(sub.get("goal_min", 60) or 60)))
            clean_subjects.append(sub)
        data["subjects"] = clean_subjects

        clean_exams = []
        for exam in data["exams"]:
            if not isinstance(exam, dict) or not exam.get("name"):
                continue
            exam.setdefault("id", _safe_slug(exam["name"]))
            exam.setdefault("short", exam["id"].upper())
            exam.setdefault("date", "")
            exam.setdefault("time", "09:00")
            exam.setdefault("end_time", "")
            exam.setdefault("note", "")
            exam.setdefault("element", "hydro")
            exam.setdefault("color", "#72cfd9")
            clean_exams.append(exam)
        data["exams"] = clean_exams

    def _normalise_seen_levels(self) -> None:
        for sub in self.data.get("subjects", []):
            if "seen_level" not in sub:
                total = sum(int(v) for v in sub.get("days", {}).values())
                sub["seen_level"] = level_info(total, self.best_streak(sub)).level
            else:
                try:
                    sub["seen_level"] = max(1, int(sub["seen_level"]))
                except (TypeError, ValueError):
                    sub["seen_level"] = 1

    def _normalise_playlists(self, data: dict) -> None:
        raw = data.get("playlists")
        if not isinstance(raw, list):
            raw = []
        clean: list[dict] = []
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id") or "").strip()
            if not pid or pid in seen:
                continue
            if pid == "local":
                clean.append(
                    {
                        "id": "local",
                        "name": "本地曲库",
                        "builtin": True,
                        "tracks": [],
                    }
                )
                seen.add(pid)
                continue
            tracks = item.get("tracks")
            if not isinstance(tracks, list):
                tracks = []
            clean.append(
                {
                    "id": pid,
                    "name": str(item.get("name") or "未命名歌单")[:40],
                    "builtin": False,
                    "tracks": [t for t in tracks if isinstance(t, dict)],
                }
            )
            seen.add(pid)
        if "local" not in seen:
            clean.insert(0, {"id": "local", "name": "本地曲库", "builtin": True, "tracks": []})
        data["playlists"] = clean

    def _recover_active(self, *, now: datetime) -> None:
        notes = []
        for entry in list(self.actives()):
            start = _dt(entry.get("started_at"))
            heartbeat = _dt(entry.get("heartbeat")) or start
            sid = str(entry.get("subject_id"))
            sub = self.subject(sid)
            if not start or not heartbeat or not sub:
                self._drop_active(sid)
                continue
            if (now - heartbeat).total_seconds() <= 180:
                continue
            # The app was probably force-closed; only count up to the last
            # heartbeat so hours spent with a closed laptop are not added.
            summary = self.pause(now=heartbeat, save=False, subject_id=sid)
            if summary and summary.get("seconds", 0) > 0:
                notes.append(
                    f"「{sub['name']}」在 {heartbeat.strftime('%H:%M')} 自动收尾，记录了 "
                    f"{format_short_duration(summary['seconds'])}"
                )
        if notes:
            self.recovered_note = "上次的计时" + "；".join(notes) + "。"

    def _drop_active(self, subject_id: str) -> None:
        self.data["actives"] = [
            item for item in self.actives() if item.get("subject_id") != subject_id
        ]

    def _backup_once(self) -> None:
        if not self.config_path.exists():
            return
        backup_dir = self.config_path.parent / "backup"
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d")
            target = backup_dir / f"black-{stamp}.json"
            if not target.exists():
                shutil.copyfile(self.config_path, target)
            old = sorted(backup_dir.glob("black-*.json"))
            for p in old[:-12]:
                p.unlink(missing_ok=True)
        except Exception:
            pass

    # ------------------------------------------------------------------ save
    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.config_path.with_suffix(".json.tmp")
        payload = json.dumps(self.data, ensure_ascii=False, indent=2)
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, self.config_path)
        self._last_saved = datetime.now()

    @property
    def settings(self) -> dict:
        return self.data.setdefault("settings", {})

    def update_settings(self, **values) -> None:
        self.settings.update(values)
        self.save()

    # ------------------------------------------------------------------ playlists
    def playlists(self) -> list[dict]:
        return [dict(item) for item in self.data.get("playlists", [])]

    def playlist(self, playlist_id: str) -> dict | None:
        for item in self.data.get("playlists", []):
            if item.get("id") == playlist_id:
                return item
        return None

    def create_playlist(self, name: str) -> dict:
        name = (name or "未命名歌单").strip()[:40] or "未命名歌单"
        item = {
            "id": "pl-" + uuid.uuid4().hex[:10],
            "name": name,
            "builtin": False,
            "tracks": [],
        }
        self.data.setdefault("playlists", []).append(item)
        self.save()
        return item

    def rename_playlist(self, playlist_id: str, name: str) -> bool:
        item = self.playlist(playlist_id)
        if not item or item.get("builtin"):
            return False
        item["name"] = (name or "").strip()[:40] or item.get("name", "未命名歌单")
        self.save()
        return True

    def delete_playlist(self, playlist_id: str) -> bool:
        item = self.playlist(playlist_id)
        if not item or item.get("builtin"):
            return False
        self.data["playlists"] = [p for p in self.data["playlists"] if p.get("id") != playlist_id]
        self.save()
        return True

    @staticmethod
    def playlist_entry_key(entry: dict) -> str:
        if str(entry.get("kind")) == "online":
            track = entry.get("track") or {}
            return f"online:{track.get('source', '')}:{track.get('id', '')}"
        return "local:" + str(entry.get("path", ""))

    def add_to_playlist(self, playlist_id: str, entry: dict) -> bool:
        item = self.playlist(playlist_id)
        if not item or item.get("builtin") or not isinstance(entry, dict):
            return False
        key = self.playlist_entry_key(entry)
        if not key or key == "local:":
            return False
        if any(self.playlist_entry_key(t) == key for t in item.get("tracks", [])):
            return False
        item.setdefault("tracks", []).append(entry)
        self.save()
        return True

    def remove_from_playlist(self, playlist_id: str, index: int) -> bool:
        item = self.playlist(playlist_id)
        if not item or item.get("builtin"):
            return False
        tracks = item.get("tracks", [])
        if not 0 <= index < len(tracks):
            return False
        tracks.pop(index)
        self.save()
        return True

    def move_playlist_track(self, playlist_id: str, index: int, delta: int) -> bool:
        item = self.playlist(playlist_id)
        if not item or item.get("builtin"):
            return False
        tracks = item.get("tracks", [])
        target = index + delta
        if not 0 <= index < len(tracks) or not 0 <= target < len(tracks):
            return False
        tracks[index], tracks[target] = tracks[target], tracks[index]
        self.save()
        return True

    def set_playlist_tracks(self, playlist_id: str, tracks: list[dict]) -> bool:
        item = self.playlist(playlist_id)
        if not item or item.get("builtin"):
            return False
        item["tracks"] = list(tracks)
        self.save()
        return True

    def set_local_order(self, paths: list[str]) -> None:
        self.settings["local_order"] = [str(p) for p in paths]
        self.save()

    def update_local_path(self, old: str, new: str) -> None:
        old_path = str(old)
        new_path = str(new)
        order = [new_path if str(p) == old_path else str(p) for p in self.settings.get("local_order", [])]
        self.settings["local_order"] = order
        for item in self.playlists():
            if item.get("builtin"):
                continue
            changed = False
            tracks = list(item.get("tracks", []))
            for entry in tracks:
                if not isinstance(entry, dict) or entry.get("kind") != "local":
                    continue
                if str(entry.get("path", "")) == old_path:
                    entry["path"] = new_path
                    entry["title"] = Path(new_path).stem
                    changed = True
            if changed:
                self.set_playlist_tracks(str(item["id"]), tracks)
        self.save()

    def move_track_between_playlists(self, source_id: str, target_id: str, index: int) -> bool:
        source = self.playlist(source_id)
        target = self.playlist(target_id)
        if not source or not target or target.get("builtin"):
            return False
        tracks = source.get("tracks", [])
        if not 0 <= index < len(tracks):
            return False
        entry = tracks[index]
        if any(self.playlist_entry_key(t) == self.playlist_entry_key(entry) for t in target.get("tracks", [])):
            return False
        target.setdefault("tracks", []).append(entry)
        tracks.pop(index)
        self.save()
        return True

    # ------------------------------------------------------------------ active
    def actives(self) -> list[dict]:
        """Every running timer, one entry per subject (several may run at once).

        Returns the live list object when nothing needed cleaning, so callers
        can append/remove entries directly.
        """
        raw = self.data.get("actives")
        if not isinstance(raw, list):
            raw = []
            self.data["actives"] = raw
            return raw
        valid: list[dict] = []
        changed = False
        for entry in raw:
            if not isinstance(entry, dict) or not self.subject(entry.get("subject_id")):
                changed = True
                continue
            valid.append(entry)
        if changed:
            self.data["actives"] = valid
            return valid
        return raw

    def active(self, subject_id: str | None = None) -> dict | None:
        """First running timer (compatibility helper), or the one for a subject."""
        for entry in self.actives():
            if subject_id is None or entry.get("subject_id") == subject_id:
                return entry
        return None

    def is_active(self, subject_id: str) -> bool:
        return any(entry.get("subject_id") == subject_id for entry in self.actives())

    def active_subjects(self) -> list[dict]:
        names = []
        for entry in self.actives():
            sub = self.subject(entry.get("subject_id"))
            if sub:
                names.append(sub)
        return names

    def active_subject(self) -> dict | None:
        running = self.active_subjects()
        return running[0] if running else None

    def active_elapsed(self, now: datetime | None = None, subject_id: str | None = None) -> int:
        entry = self.active(subject_id)
        if not entry:
            return 0
        start = _dt(entry.get("started_at"))
        if not start:
            return 0
        return max(0, int(((now or datetime.now()) - start).total_seconds()))

    def _live_map(self, now: datetime | None = None) -> dict[str, dict[str, int]]:
        """Live seconds per subject and calendar day for every running timer."""
        now = now or datetime.now()
        result: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for entry in self.actives():
            start = _dt(entry.get("started_at"))
            if not start or now <= start:
                continue
            sid = str(entry.get("subject_id"))
            cursor = start
            while cursor.date() < now.date():
                boundary = datetime.combine(cursor.date() + timedelta(days=1), time.min)
                secs = int((boundary - cursor).total_seconds())
                if secs > 0:
                    result[sid][_today_key(cursor)] += secs
                cursor = boundary
            secs = int((now - cursor).total_seconds())
            if secs > 0:
                result[sid][_today_key(cursor)] += secs
        return {sid: dict(days) for sid, days in result.items()}

    def start(self, subject_id: str, now: datetime | None = None) -> bool:
        """Start a timer for one subject; other running timers keep running."""
        now = now or datetime.now()
        sub = self.subject(subject_id)
        if not sub:
            return False
        if self.is_active(subject_id):
            return False
        self.actives().append(
            {
                "subject_id": subject_id,
                "started_at": now.isoformat(timespec="seconds"),
                "heartbeat": now.isoformat(timespec="seconds"),
            }
        )
        self.data["active"] = None  # legacy single-timer key, no longer used
        self.save()
        return True

    def pause(
        self,
        now: datetime | None = None,
        *,
        save: bool = True,
        subject_id: str | None = None,
    ) -> dict | None:
        """Stop one timer (or the first running one) and record its segments."""
        entry = self.active(subject_id)
        if not entry:
            return None
        now = now or datetime.now()
        start = _dt(entry.get("started_at"))
        sid = str(entry.get("subject_id"))
        sub = self.subject(sid)
        remaining = [item for item in self.actives() if item is not entry]
        self.data["actives"] = remaining
        if not start or not sub or now <= start:
            if save:
                self.save()
            return {"subject_id": sid, "seconds": 0, "dates": []}

        total = 0
        dates: list[str] = []
        cursor = start
        while cursor.date() < now.date():
            boundary = datetime.combine(cursor.date() + timedelta(days=1), time.min)
            secs = int((boundary - cursor).total_seconds())
            if secs > 0:
                self._add_segment(sub, sid, cursor, boundary, secs)
                dates.append(_today_key(cursor))
                total += secs
            cursor = boundary
        secs = int((now - cursor).total_seconds())
        if secs > 0:
            self._add_segment(sub, sid, cursor, now, secs)
            dates.append(_today_key(cursor))
            total += secs
        if save:
            self.save()
        return {"subject_id": sid, "name": sub["name"], "seconds": total, "dates": dates}

    def pause_all(self, now: datetime | None = None, *, save: bool = True) -> list[dict]:
        """Stop every running timer, returning one summary per subject."""
        summaries = []
        for entry in list(self.actives()):
            summary = self.pause(now, save=False, subject_id=str(entry.get("subject_id")))
            if summary:
                summaries.append(summary)
        if save:
            self.save()
        return summaries

    def _add_segment(self, sub: dict, sid: str, start: datetime, end: datetime, seconds: int) -> None:
        key = _today_key(start)
        sub.setdefault("days", {})
        sub["days"][key] = int(sub["days"].get(key, 0)) + int(seconds)
        sessions = self.data.setdefault("sessions", [])
        sessions.append(
            {
                "id": uuid.uuid4().hex[:12],
                "subject_id": sid,
                "date": key,
                "start": start.isoformat(timespec="seconds"),
                "end": end.isoformat(timespec="seconds"),
                "seconds": int(seconds),
            }
        )
        if len(sessions) > MAX_SESSIONS:
            del sessions[: len(sessions) - MAX_SESSIONS]

    def heartbeat(self, now: datetime | None = None, *, save: bool = True) -> None:
        running = self.actives()
        if not running:
            return
        now = now or datetime.now()
        stamp = now.isoformat(timespec="seconds")
        for entry in running:
            entry["heartbeat"] = stamp
        if save:
            self.save()

    # ------------------------------------------------------------------ subjects
    def subject(self, subject_id: str | None) -> dict | None:
        if not subject_id:
            return None
        for sub in self.data.get("subjects", []):
            if sub.get("id") == subject_id:
                return sub
        return None

    @staticmethod
    def _study_days(sub: dict, live: dict[str, int]) -> set[str]:
        days = {k for k, v in sub.get("days", {}).items() if int(v) > 0}
        days.update(k for k, v in live.items() if v > 0)
        return days

    def best_streak(self, sub: dict, now: datetime | None = None) -> int:
        return self._longest_run(self._study_days(sub, self._live_map(now).get(sub["id"], {})))

    @staticmethod
    def _longest_run(keys: set[str]) -> int:
        dates = sorted(d for d in (_parse_date(k) for k in keys) if d is not None)
        best = 0
        run = 0
        prev = None
        for d in dates:
            if prev is not None and d == prev + timedelta(days=1):
                run += 1
            else:
                run = 1
            best = max(best, run)
            prev = d
        return best

    @staticmethod
    def _streak_ending(keys: set[str], end: date_cls) -> int:
        run = 0
        cur = end
        while cur.isoformat() in keys:
            run += 1
            cur -= timedelta(days=1)
        return run

    def current_streak(self, sub: dict, now: datetime | None = None) -> int:
        now = now or datetime.now()
        days = self._study_days(sub, self._live_map(now).get(sub["id"], {}))
        return self._current_run(days, now.date())

    @classmethod
    def _current_run(cls, days: set[str], today: date_cls) -> int:
        end = today if today.isoformat() in days else today - timedelta(days=1)
        return cls._streak_ending(days, end)

    def _sessions_by_subject(self, key: str) -> dict[str, list[dict]]:
        sessions: dict[str, list[dict]] = defaultdict(list)
        for entry in self.data.get("sessions", []):
            if entry.get("date") == key:
                sessions[entry.get("subject_id")].append(entry)
        return sessions

    def subject_info(self, sub: dict, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        sessions = self._sessions_by_subject(_today_key(now))
        return self._subject_info(sub, now, self._live_map(now).get(sub["id"], {}), sessions[sub["id"]])

    def _subject_info(self, sub: dict, now: datetime, live: dict[str, int], sessions: list[dict]) -> dict:
        days = self._study_days(sub, live)
        key = _today_key(now)
        today = int(sub.get("days", {}).get(key, 0)) + live.get(key, 0)
        total = sum(int(v) for v in sub.get("days", {}).values()) + sum(live.values())
        best = self._longest_run(days)
        level = level_info(total, best)
        goal_seconds = self.goal_for(sub, key) * 60
        is_active = self.is_active(sub["id"])
        try:
            color = str(sub.get("color", "#d9bc7d"))
        except Exception:
            color = "#d9bc7d"
        return {
            "id": sub["id"],
            "name": sub.get("name", "未命名"),
            "element": sub.get("element", "anemo"),
            "color": color,
            "goal_min": goal_seconds // 60,
            "note": sub.get("note", ""),
            "today_seconds": today,
            "total_seconds": total,
            "streak": self._current_run(days, now.date()),
            "best_streak": best,
            "level": level,
            "goal_seconds": goal_seconds,
            "goal_progress": min(1.0, today / goal_seconds if goal_seconds else 0),
            "active": is_active,
            "live_seconds": self.active_elapsed(now, subject_id=sub["id"]) if is_active else 0,
            "today_sessions": sessions,
        }

    def subjects(self, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now()
        live = self._live_map(now)
        sessions = self._sessions_by_subject(_today_key(now))
        return [
            self._subject_info(sub, now, live.get(sub["id"], {}), sessions[sub["id"]])
            for sub in self.data.get("subjects", [])
        ]

    def add_subject(self, name: str, *, element: str = "dendro", color: str = "#96cc8e", goal_min: int = 60, note: str = "") -> dict:
        name = name.strip()
        if not name:
            raise ValueError("名称不能为空")
        if len(name) > 16:
            name = name[:16]
        sid = _safe_slug(name)
        existing = {s["id"] for s in self.data["subjects"]}
        while sid in existing:
            sid = f"{sid}-{uuid.uuid4().hex[:4]}"
        sub = {
            "id": sid,
            "name": name,
            "element": element,
            "color": color,
            "goal_min": max(5, min(720, int(goal_min))),
            "note": note.strip()[:80],
            "created": datetime.now().isoformat(timespec="seconds"),
            "days": {},
            "seen_level": 1,
        }
        self.data["subjects"].append(sub)
        self.save()
        return sub

    def update_subject(self, subject_id: str, **values) -> bool:
        sub = self.subject(subject_id)
        if not sub:
            return False
        if "name" in values:
            name = str(values["name"]).strip()
            if not name:
                raise ValueError("名称不能为空")
            sub["name"] = name[:16]
        if "goal_min" in values:
            sub["goal_min"] = max(5, min(720, int(values["goal_min"])))
        for key in ("element", "color", "note"):
            if key in values:
                sub[key] = values[key]
        self.save()
        return True

    def delete_subject(self, subject_id: str) -> bool:
        sub = self.subject(subject_id)
        if not sub:
            return False
        if self.is_active(subject_id):
            self.pause(subject_id=subject_id)
        self.data["subjects"] = [s for s in self.data["subjects"] if s.get("id") != subject_id]
        self.save()
        return True

    def total_today(self, now: datetime | None = None) -> int:
        now = now or datetime.now()
        key = _today_key(now)
        recorded = sum(int(s.get("days", {}).get(key, 0)) for s in self.data["subjects"])
        return recorded + sum(days.get(key, 0) for days in self._live_map(now).values())

    @staticmethod
    def goal_for(sub: dict, key: str) -> int:
        return int(sub.get("day_goals", {}).get(key, sub.get("goal_min", 60)))

    def set_day_goal(self, subject_id: str, key: str, minutes: int | None) -> None:
        sub = self.subject(subject_id)
        if sub is None or not _parse_date(key):
            raise ValueError("修习方向或日期无效")
        goals = sub.setdefault("day_goals", {})
        if minutes is None:
            goals.pop(key, None)
        else:
            goals[key] = max(5, min(720, int(minutes)))
        self.save()

    def total_goal_today(self, now: datetime | None = None) -> int:
        key = _today_key(now or datetime.now())
        return sum(self.goal_for(s, key) * 60 for s in self.data["subjects"])

    def total_all(self, now: datetime | None = None) -> int:
        now = now or datetime.now()
        recorded = sum(int(v) for s in self.data["subjects"] for v in s.get("days", {}).values())
        return recorded + sum(sum(days.values()) for days in self._live_map(now).values())

    def overall(self, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        subjects = self.subjects(now)
        today = sum(s["today_seconds"] for s in subjects)
        goal = max(1, self.total_goal_today(now))
        running = [s for s in subjects if s["active"]]
        return {
            "today_seconds": today,
            "today_text": format_duration(today),
            "goal_seconds": goal,
            "goal_progress": min(1.0, today / goal),
            "total_seconds": sum(s["total_seconds"] for s in subjects),
            "active_name": "、".join(sub["name"] for sub in running) if running else None,
            "active_names": [sub["name"] for sub in running],
            "active_elapsed": max(
                (sub["live_seconds"] for sub in running),
                default=0,
            ),
            "study_count": sum(s["today_seconds"] > 0 for s in subjects),
            "subject_count": len(self.data["subjects"]),
        }

    # ------------------------------------------------------------------ exams
    def exam_info(self, exam: dict, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        out = dict(exam)
        d = _parse_date(exam.get("date", ""))
        if not d:
            out.update({"days": None, "label": "待设定", "date_label": "尚未设定日期", "target": None, "passed": False, "same_day": False})
            return out
        try:
            hh, mm = [int(x) for x in str(exam.get("time", "09:00")).split(":")[:2]]
        except Exception:
            hh, mm = 9, 0
        target = datetime.combine(d, time(hh, mm))
        delta = target - now
        days = (d - now.date()).days
        if delta.total_seconds() <= 0:
            label = "已结束"
        elif days == 0:
            label = "今天"
        else:
            label = f"D-{days}"
        weekday = WEEKDAYS[d.weekday()]
        date_label = f"{d.year}.{d.month:02d}.{d.day:02d} 周{weekday} {hh:02d}:{mm:02d}"
        remaining = max(0, int(delta.total_seconds()))
        hours_left = int((remaining % 86400) // 3600)
        minutes_left = int((remaining % 3600) // 60)
        out.update(
            {
                "days": days if delta.total_seconds() > 0 else None,
                "label": label,
                "date_label": date_label,
                "target": target.isoformat(timespec="seconds"),
                "passed": delta.total_seconds() <= 0,
                "same_day": days == 0 and delta.total_seconds() > 0,
                "hours_left": hours_left,
                "minutes_left": minutes_left,
            }
        )
        return out

    def exams(self, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now()
        items = [self.exam_info(e, now) for e in self.data.get("exams", [])]
        items.sort(key=lambda x: (_parse_date(x.get("date", "")) or date_cls.max, x.get("time", "00:00")))
        return items

    def exam(self, exam_id: str) -> dict | None:
        for e in self.data.get("exams", []):
            if e.get("id") == exam_id:
                return e
        return None

    def save_exam(self, exam: dict) -> dict:
        name = str(exam.get("name", "")).strip()
        if not name:
            raise ValueError("考试名称不能为空")
        date_value = str(exam.get("date", "")).strip()
        if not _parse_date(date_value):
            raise ValueError("请选择有效的考试日期")
        payload = dict(exam)
        payload["name"] = name[:24]
        payload["date"] = date_value
        try:
            payload["time"] = time.fromisoformat(str(exam.get("time", "09:00"))[:5]).strftime("%H:%M")
        except Exception:
            payload["time"] = "09:00"
        payload["short"] = str(exam.get("short") or payload.get("id") or name).upper()[:16]
        payload["note"] = str(exam.get("note", ""))[:100]
        payload["element"] = exam.get("element", "hydro")
        payload["color"] = exam.get("color", "#72cfd9")
        existing = self.exam(str(payload.get("id", "")))
        if existing:
            existing.update(payload)
            result = existing
        else:
            payload["id"] = str(payload.get("id") or _safe_slug(name))
            while self.exam(payload["id"]):
                payload["id"] = f"{_safe_slug(name)}-{uuid.uuid4().hex[:4]}"
            self.data.setdefault("exams", []).append(payload)
            result = payload
        self.data["exams"].sort(key=lambda x: (x.get("date") or "9999", x.get("time") or ""))
        self.save()
        return result

    def delete_exam(self, exam_id: str) -> bool:
        before = len(self.data.get("exams", []))
        self.data["exams"] = [e for e in self.data.get("exams", []) if e.get("id") != exam_id]
        changed = len(self.data["exams"]) != before
        if changed:
            self.save()
        return changed

    def context(self, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        overall = self.overall(now)
        exams = [
            {"name": e["name"], "days": e.get("days"), "label": e.get("label"), "date_label": e.get("date_label")}
            for e in self.exams(now)
        ]
        running = self.active_subjects()
        names = [sub["name"] for sub in running]
        return {
            "name": self.settings.get("user_name", styles.current["user"]),
            "local_time": now.astimezone().strftime("%Y-%m-%d %H:%M:%S UTC%z") + " 周" + "一二三四五六日"[now.weekday()],
            "exams": exams,
            "today_seconds": overall["today_seconds"],
            "today_text": overall["today_text"],
            "active": bool(names),
            "active_name": "、".join(names) if names else None,
            "active_names": names,
            "late": now.hour >= 23 or now.hour < 5,
            "overall": overall,
        }

    # ------------------------------------------------------------------ levels
    def collect_level_ups(self, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now()
        ups = []
        changed = False
        for sub, info in zip(self.data["subjects"], self.subjects(now)):
            seen = int(sub.get("seen_level", info["level"].level))
            if info["level"].level > seen:
                ups.append(
                    {
                        "id": sub["id"],
                        "name": sub["name"],
                        "level": info["level"].level,
                        "title": info["level"].title,
                        "old_level": seen,
                        "color": info["color"],
                        "element": info["element"],
                    }
                )
                sub["seen_level"] = info["level"].level
                changed = True
        if changed:
            self.save()
        return ups

    # ------------------------------------------------------------------ journal
    def journal_path(self, date_key: str) -> Path:
        return self.journal_dir / f"{date_key}.md"

    def set_manual_minutes(self, sid, key, minutes):
        sub = self.subject(sid)
        day = _parse_date(key)
        if not sub or not day or day > date_cls.today() or not 0 <= minutes <= 1440:
            raise ValueError("请选择今天或过去的日期，并填写有效分钟数")
        if day.isoformat() != key:
            raise ValueError("日期格式无效")
        manual = sub.setdefault("manual", {})
        recorded = sub["days"].get(key, 0) - manual.get(key, 0) * 60
        if minutes and recorded + minutes * 60 + self._live_map(datetime.now()).get(sid, {}).get(key, 0) > 86400:
            raise ValueError("当天总时长不能超过 24 小时")
        manual[key] = minutes
        sub["days"][key] = max(0, recorded) + minutes * 60
        self.save()
        self.write_daily_note(key)

    def diary_path(self, key):
        return self.journal_dir / "diary" / f"{date_cls.fromisoformat(key)}.md"

    @staticmethod
    def _write_text(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".md.tmp")
        tmp.write_text(text, encoding="utf8")
        os.replace(tmp, path)

    def _migrate_note(self, key):
        path = self.journal_path(key)
        if not path.exists():
            return
        old = path.read_text("utf8")
        if USER_NOTES_MARKER not in old:
            return
        archive = self.journal_dir / "legacy" / path.name
        if not archive.exists():
            self._write_text(archive, old)
        personal = old.split(USER_NOTES_MARKER, 1)[1].lstrip("\n")
        if personal.strip() and not self.diary_path(key).exists():
            self._write_text(self.diary_path(key), personal)

    def diary_text(self, key):
        path = self.diary_path(key)
        self._migrate_note(key)
        return path.read_text("utf8") if path.exists() else ""

    def save_diary(self, key, text):
        self._write_text(self.diary_path(key), text)

    def daily_markdown(self, date_key, quote=None, *, now=None):
        day = date_cls.fromisoformat(date_key)
        live = self._live_map(now or datetime.now())
        rows = []
        total = 0
        for sub in self.data["subjects"]:
            seconds = sub["days"].get(date_key, 0) + live.get(sub["id"], {}).get(date_key, 0)
            total += seconds
            if seconds or day == date_cls.today():
                goal = self.goal_for(sub, date_key)
                rows.append(f"- **{sub['name']}**　{format_duration(seconds)}　·　目标 {goal} 分钟")
        return "\n".join([f"# {day} · 周{WEEKDAYS[day.weekday()]}", "",
                          f"合计 **{format_duration(total)}**", "", *rows, ""])

    def write_daily_note(self, date_key=None, quote=None, *, now=None):
        key = date_key or _today_key(now or datetime.now())
        text = self.daily_markdown(key, now=now)
        self._migrate_note(key)
        path = self.journal_path(key)
        if not path.exists() or path.read_text("utf8") != text:
            self._write_text(path, text)
        return path

    def plans(self, key):
        return sorted(self.data.get("agenda", {}).get(key, []), key=lambda p: p["time"])

    def save_plan(self, key, title, at, lead=0, previous=None):
        datetime.strptime(f"{key} {at}", "%Y-%m-%d %H:%M")
        if not title.strip() or not -1 <= lead <= 1440:
            raise ValueError("日程内容或提醒时间无效")
        plan = dict(title=title.strip(), time=at, lead=lead, done=False)
        agenda = self.data.setdefault("agenda", {})
        if previous:
            old_key, old = previous
            agenda[old_key].remove(old)
            plan["done"] = old["done"]
            if (old_key, old["time"], old["lead"]) == (key, at, lead):
                plan["notified"] = old.get("notified", False)
        agenda.setdefault(key, []).append(plan)
        self.save()

    def delete_plan(self, key, plan):
        self.data["agenda"][key].remove(plan)
        self.save()

    def due_plans(self, now):
        due = []
        for offset in (0, 1):
            key = (now.date() + timedelta(days=offset)).isoformat()
            for plan in self.plans(key):
                if plan["done"] or plan.get("notified") or plan["lead"] < 0:
                    continue
                at = datetime.fromisoformat(key + "T" + plan["time"])
                if at - timedelta(minutes=plan["lead"]) <= now < at + timedelta(minutes=30):
                    due.append(f"{key[5:]} {plan['time']}  {plan['title']}")
                    plan["notified"] = True
        if due:
            self.save()
        return due

    def journal_dates(self):
        dates = {_today_key()}
        for folder in (self.journal_dir, self.journal_dir / "diary"):
            dates.update(p.stem for p in folder.glob("*.md") if _parse_date(p.stem))
        dates.update(k for k, v in self.data.get("agenda", {}).items() if v)
        return sorted(dates, reverse=True)

    def journal_text(self, date_key):
        path = self.journal_path(date_key)
        if path.exists():
            old = path.read_text("utf8")
            if USER_NOTES_MARKER not in old:
                return old
        return self.daily_markdown(date_key)

    # ------------------------------------------------------------------ chat
    def _style_defaults(self, pack):
        return dict(character=pack["default"], look="", art="", character_order=[], whisper_avatar="@stage")

    def _prefs(self) -> dict:
        if not isinstance(self.settings.get("style_preferences"), dict):
            self.settings["style_preferences"] = {}
        return self.settings["style_preferences"]

    def cleanup_v20_reef(self) -> bool:
        """Drop the v2.0 大肥鱼 chat once; its old speakers no longer exist."""
        if self.settings.get("reef_v20_cleanup") == "done":
            return False
        removed = False
        for name in ("chat-reef.json", "chat-reef.json.tmp"):
            path = self.config_path.parent / name
            if not path.exists():
                continue
            try:
                path.unlink()
                removed = True
            except OSError as exc:
                log.warning("v2.0 大肥鱼对话清理失败，下次启动重试：%s", exc)
                return False
        if removed:
            log.info("已清理 v2.0 大肥鱼主题的旧对话")
        self._prefs().pop("reef", None)
        self.settings["reef_v20_cleanup"] = "done"
        self.save()
        return removed

    def load_style(self, key):
        """Apply ``key``: its saved preferences (or the pack defaults), chat file."""
        prefs = self._prefs()
        if not isinstance(key, str) or key not in styles.packs:
            log.info("风格包 %s 不可用，已回到原神", key)
            key = styles.DEFAULT
        target = styles.packs[key]
        saved = prefs.get(key)
        if isinstance(saved, dict) and saved:
            self.settings.update(saved)
        elif key != styles.DEFAULT:
            self.settings.update(self._style_defaults(target))
        if self.settings.get("user_name") in (styles.current["user"], styles.base["user"]):
            self.settings["user_name"] = target["user"]
        self.settings["style_pack"] = key
        styles.activate(key)
        filename = "chat.json" if key == styles.DEFAULT else f"chat-{key}.json"
        self.chat_path = self.config_path.parent / filename
        self._load_chat()

    _load_style = load_style

    def save_style_preferences(self) -> None:
        """Keep the look/character choices of the pack we are leaving."""
        self._save_chat()
        old = self.settings.get("style_pack", styles.DEFAULT)
        self._prefs()[old] = {k: self.settings.get(k) for k in STYLE_FIELDS}

    def switch_style(self, key):
        old = self.settings.get("style_pack")
        if old == key or key not in styles.packs:
            return
        self.save_style_preferences()
        self.load_style(key)
        self.save()

    def mark_visited(self, key) -> bool:
        """Record a first visit; ``True`` when the pack's welcome should show."""
        visited = self.settings.setdefault("visited_packs", [styles.DEFAULT])
        if not isinstance(visited, list):
            visited = [styles.DEFAULT]
            self.settings["visited_packs"] = visited
        if key in visited:
            return False
        visited.append(key)
        self.save()
        return True

    def _load_chat(self) -> None:
        self.sessions = []
        self.session_index = 0
        if self.chat_path.exists():
            try:
                raw = json.loads(self.chat_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "sessions" in raw:
                    for session in raw["sessions"]:
                        if isinstance(session, dict) and session.get("speaker") and isinstance(session.get("messages"), list):
                            self.sessions.append(session)
                    self.session_index = max(0, min(int(raw.get("active", 0)), len(self.sessions) - 1))
                else:
                    old = raw.get("messages", []) if isinstance(raw, dict) else raw
                    if old:
                        self.sessions.append({"speaker": "Black", "messages": old})
                        self.session_index = 1
            except (OSError, TypeError, ValueError) as exc:
                log.warning("对话文件 %s 无法读取，已开始一段新的对话：%s", self.chat_path.name, exc)
        if self.session_index >= len(self.sessions):
            from .characters import get_character
            self.sessions.append({"speaker": get_character(self.settings["character"])["name"], "messages": []})
        for session in self.sessions:
            session["messages"] = [m for m in session["messages"] if isinstance(m, dict)
                                   and m.get("role") in ("user", "assistant")][-MAX_CHAT:]

    @property
    def chat(self):
        return self.sessions[self.session_index]["messages"]

    @property
    def chat_speaker(self):
        return self.sessions[self.session_index]["speaker"]

    def select_chat(self, index):
        if 0 <= index < len(self.sessions):
            self.session_index = index
            self._save_chat()

    def new_chat(self, speaker):
        self.sessions.append({"speaker": speaker, "messages": []})
        self.select_chat(len(self.sessions) - 1)

    def chat_context(self):
        now = datetime.now()
        context = self.context(now)
        context["speaker"] = self.chat_speaker
        context["progress"] = [
            f"{x['name']} {format_duration(x['today_seconds'])} / 目标 {x['goal_min']} 分钟"
            + ("（计时中）" if x["active"] else "") for x in self.subjects(now)
        ]
        return context

    def append_chat(self, role: str, content: str) -> None:
        self.chat.append({"role": role, "content": str(content)[:8000],
                          "time": datetime.now().isoformat(timespec="seconds")})
        del self.chat[:-MAX_CHAT]
        self._save_chat()

    def _save_chat(self):
        self.chat_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.chat_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"sessions": self.sessions, "active": self.session_index}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.chat_path)

    def chat_label(self, index):
        session = self.sessions[index]
        messages = session["messages"]
        title = session.get("title") or (" ".join(messages[0]["content"].split())[:18] if messages else "新对话")
        return f"{session['speaker']} · {title}"

    def rename_chat(self, title):
        session = self.sessions[self.session_index]
        title = " ".join(title.split())[:40]
        if title:
            session["title"] = title
        else:
            session.pop("title", None)
        self._save_chat()

    def delete_chat(self):
        self.sessions.pop(self.session_index)
        if not self.sessions:
            from .characters import get_character
            self.sessions.append({"speaker": get_character(self.settings["character"])["name"], "messages": []})
        self.session_index = min(self.session_index, len(self.sessions) - 1)
        self._save_chat()

    def clear_chat(self) -> None:
        self.chat.clear()
        self._save_chat()

    # ------------------------------------------------------------------ export
    def export_backup(self) -> Path:
        backup_dir = self.config_path.parent / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        target = backup_dir / f"black-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        shutil.copyfile(self.config_path, target)
        return target


def data_dir() -> Path:
    return DATA_DIR
