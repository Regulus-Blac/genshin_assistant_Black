"""Round-trip built-in and external resource packs without touching user files."""
from __future__ import annotations

import os
from datetime import date
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEST = ROOT / "build" / "style-test"
if TEST.exists():
    shutil.rmtree(TEST, ignore_errors=True)
(TEST / "data").mkdir(parents=True)
(TEST / "journal").mkdir()
(TEST / "cache").mkdir()
os.environ["BLACK_DATA_DIR"] = str(TEST / "data")
os.environ["BLACK_JOURNAL_DIR"] = str(TEST / "journal")
os.environ["BLACK_CACHE_DIR"] = str(TEST / "cache")
os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from black import ai, content, styles, theme  # noqa: E402
from black.characters import all_characters  # noqa: E402
from black.mainwindow import MainWindow  # noqa: E402
from black.pages.settings import SettingsDialog  # noqa: E402
from black.store import Store  # noqa: E402
from black.theme import apply_theme  # noqa: E402


def shot(widget, name):
    QTest.qWait(450)
    path = TEST / name
    print("shot", path.name, widget.grab().save(str(path)), widget.size())


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    store = Store()
    assert store.settings.get("appearance") == "dark"
    theme.set_mode("dark")
    apply_theme(app)
    window = MainWindow(store)
    window.sounds.enabled = False
    window.music_engine.player.setVolume(0)
    window.resize(1210, 820)
    window.show()
    QTest.qWait(800)
    today = date.today().isoformat()
    original = store.chat_speaker
    store.append_chat("user", "跨风格隔离")
    store.save_diary(today, "共享日记")
    store.save_plan(today, "早读", "06:00")
    window.timer.start("algo")
    window.chat_page.input.setPlainText("还没发出去")
    engine = window.music_engine
    window.titlebar.style_btn.click()
    shot(window, "reef.png")
    assert window.music_engine is engine and store.active_subject()
    assert "珊瑚礁" in window.windowTitle() and theme.GOLD == "#72e2d1"
    assert not window.stage._art.isNull() and window.stage._art.width() == 900
    assert store.chat_speaker == "大肥鱼" and not store.chat
    window._show_whisper(manual=True)
    shot(window._whisper_popup, "bubble.png")
    window._whisper_popup.close()
    assert not window.chat_page.input.toPlainText()
    assert [c["name"] for c in all_characters()] == ["大肥鱼"]
    assert window._whisper_persona()["speaker"] == "大肥鱼"
    assert "泡泡湾" in ai.build_system_prompt(store.chat_context())
    assert all(q["speaker"] == "大肥鱼" for q in content.QUOTES)
    assert store.diary_text(today).strip() == "共享日记" and store.plans(today)
    store.append_chat("assistant", "咕噜")
    dlg = SettingsDialog(window, store)
    assert dlg.whisper_avatar_combo.findData("大肥鱼") >= 0
    assert dlg.whisper_avatar_combo.findData("派蒙") == -1
    dlg.reject()
    window._toggle_appearance()
    shot(window, "reef-light.png")
    assert theme.GOLD == "#087472"
    window._goto_page(1)
    window.journal_page.tabs.setCurrentIndex(1)
    window.titlebar.style_btn.click()
    QTest.qWait(300)
    assert theme.is_light() and styles.current is styles.base
    assert window.journal_page.tabs.currentIndex() == 1
    assert store.chat_speaker == original and store.chat[-1]["content"] == "跨风格隔离"
    assert window.chat_page.input.toPlainText() == "还没发出去"
    assert store.active_subject() and len(all_characters()) > 10
    window.titlebar.style_btn.click()
    assert store.chat[-1]["content"] == "咕噜"
    window._shutdown()
    app.processEvents()
    reopened = Store()
    assert reopened.chat_speaker == "大肥鱼" and reopened.chat[-1]["content"] == "咕噜"
    custom = styles.USER_PACKS / "third"
    shutil.copytree(styles.current["root"], custom)
    for path in custom.glob("*.json"):
        path.write_text(path.read_text("utf8").replace("大肥鱼", "三号伙伴"), "utf8")
    bad = styles.USER_PACKS / "bad"
    bad.mkdir()
    (bad / "pack.json").write_text("{}", "utf8")
    styles.discover()
    assert "bad" in styles.invalid
    reopened.switch_style("third")
    assert reopened.chat_speaker == "三号伙伴"
    assert "三号伙伴" in content.persona("三号伙伴")
    (custom / "pack.json").unlink()
    styles.discover()
    fallback = Store()
    assert styles.current is styles.base and fallback.chat_speaker == original
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
