"""Offline checks for the collection, study overrides and music controls."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QPushButton, QSpinBox

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def wait(dialog):
    for _ in range(150):
        QTest.qWait(30)
        if dialog.worker is None:
            return
    raise AssertionError("worker timeout")


def test(base):
    for key in ("data", "cache", "journal"):
        os.environ[f"BLACK_{key.upper()}_DIR"] = str(base / key)
    from black import theme, resources, characters, whispers
    from black.character_picker import CharacterPickerDialog
    from black.dialogs import ConfirmDialog
    from black.mainwindow import MainWindow
    from black.media_import import track_name
    from black.resource_dialog import ResourceDialog
    from black.store import Store
    from black.voices import VoiceBank

    theme.apply_theme(app)
    store = Store()
    store.update_settings(music_folder=str(base), sound_volume=0, music_volume=0)
    win = MainWindow(store)
    win.setAttribute(Qt.WA_DontShowOnScreen)
    win.resize(1210, 820)
    win.show()
    QTest.qWait(600)
    picker = CharacterPickerDialog(win, "zhongli")
    for name, pronoun in [("钟离", "他"), ("胡桃", "她")]:
        picker._select_character(next(k for k, m in picker._metas.items() if m["name"] == name))
        assert pronoun in picker.apply_btn.text()

    def change_goal():
        dialog = app.activeModalWidget()
        dialog.findChild(QSpinBox).setValue(35)
        dialog.accept()

    QTimer.singleShot(50, change_goal)
    win.study_page.cards["algo"].today_label.click()
    now = datetime.now()
    sub = store.subject("algo")
    assert store.subject_info(sub)["goal_min"] == 35
    assert store.subject_info(sub, now + timedelta(days=1))["goal_min"] == sub["goal_min"]
    assert "目标 35 分钟" in store.daily_markdown(now.date().isoformat())
    exam = store.exams()[0]

    def click_delete():
        buttons = app.activeModalWidget().findChildren(QPushButton)
        next(b for b in buttons if b.text() == "删除考试").click()

    for confirm in (False, True):
        QTimer.singleShot(50, click_delete)
        with patch.object(ConfirmDialog, "ask", return_value=confirm):
            win.study_page._open_exam(exam)
        assert (store.exam(exam["id"]) is None) == confirm

    name = "新伙伴"
    d = ResourceDialog(picker, name)
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()
    d.source.setCurrentText("本地文件")
    d.pronoun.setCurrentText("他")
    QTest.qWait(200)
    d._list(resources.local_files([ROOT / "assets/avatars/black.png"], "立绘"))
    d._preview()
    wait(d)
    assert d.preview.pixmap() and not d.preview.pixmap().isNull()
    d.grab().save(str(ROOT / "build/collection.png"))
    d._check(Qt.Checked)
    d._save()
    wait(d)
    assert d.changed, d.status.text()
    assert resources.save_batch("default", name, "他", "立绘", d.rows) == (0, [])
    d.close()
    text = base / "quotes.txt"
    text.write_text("出发吧！\n再读一页。\n", "utf8")
    assert resources.save_batch("default", name, "", "文本", resources.local_files([text], "文本")) == (2, [])
    voice = next((ROOT / "assets/audio/voices").rglob("*.mp3"))
    assert resources.save_batch("default", name, "", "语音", resources.local_files([voice], "语音")) == (1, [])
    assert VoiceBank().line_for(name, voice.stem, loose=False)
    characters.refresh_gallery()
    whispers.refresh_collection()
    assert whispers.get_whisper_avatar(name)["speaker"] == name
    meta = next(m for m in characters.all_characters() if m["name"] == name)
    assert Path(meta["looks"][0]["art"]).is_file()
    win._apply_stage_look(meta, meta["looks"][0])
    assert track_name("【无损】《原神》至冬篇 OST p02 002. 银昼寒光 Dawn [BV123]") == "银昼寒光 · 至冬 · 002"
    assert track_name("【原神4.2 枫丹 无损】01. 雨后") == "雨后 · 枫丹 · 4.2 · 01"
    assert track_name("【原神】璃月篇 OST P12 晨风") == "晨风 · 璃月 · 12"
    assert track_name("雨后 · 枫丹 · 4.2 · 01") == "雨后 · 枫丹 · 4.2 · 01"
    assert track_name("【完整版】沿途风景 - Live") == "沿途风景 - Live"
    win._goto_page(2)
    page = win.music_page
    page.tabs.setCurrentIndex(2)
    QTest.qWait(250)
    assert page.import_panel.isVisible()
    win.grab().save(str(ROOT / "build/import192.png"))
    page.online_quick.click()
    QTest.qWait(100)
    assert page.online_list.isVisible()
    page.online_dialog.close()
    gate = Event()

    def fake_import(url, output_dir, *, progress):
        assert gate.wait(10)
        path = Path(output_dir) / "done.mp3"
        path.write_bytes(b"test")
        return path

    with patch("black.media_import.download_audio", side_effect=fake_import):
        panel = page.import_panel
        panel._start_import(["https://example.invalid"])
        win._toggle_appearance()
        gate.set()
        QTest.qWait(700)
        assert panel is win.music_page.import_panel
        assert not panel.busy() and (base / "done.mp3").exists()
    win._shutdown()
    win.deleteLater()
    QTest.qWait(100)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as tmp:
        test(Path(tmp))
    print("OK")
