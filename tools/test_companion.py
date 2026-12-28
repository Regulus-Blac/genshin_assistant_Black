"""Offline interaction checks. No private account, audio or study data is used."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PyQt5.QtCore import Qt, QPoint, QPointF, QTimer
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QVBoxLayout, QSpinBox, QWidget, QComboBox, QTextEdit, QLabel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def wheel(widget):
    event = QWheelEvent(QPointF(5, 5), QPointF(widget.mapToGlobal(QPoint(5, 5))), QPoint(),
                        QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


def test(base):
    for key in ("data", "cache", "journal"):
        os.environ[f"BLACK_{key.upper()}_DIR"] = str(base / key)
    from black import ai, theme
    from black.store import Store
    from black.mainwindow import MainWindow
    from black.characters import get_character
    from black.pages.settings import SettingsDialog
    from black.resource_dialog import ResourceDialog

    from black.media_import import track_name
    assert track_name("原神最好听的 55 首纯音乐（完整版）").startswith("原神最好听")
    assert track_name("已截断 [BV1xtYC6UEJz_p82]") == "奥黛塔，快陪我去堆个雪人吧 · 至冬 · 082"
    assert track_name("精选合集 [BV1yowRzSEFv_p2]") == "Numb · Linkin Park"
    theme.apply_theme(app)
    store = Store()
    store.chat_path.write_text('{"messages":[{"role":"user","content":"旧记录"}]}', "utf8")
    store._load_chat()
    assert store.sessions[0]["speaker"] == "Black" and store.session_index == 1
    store.update_settings(web_token="FAKE", ai_mode="web", sound_volume=0, music_folder=str(base))
    win = MainWindow(store)
    win.resize(1190, 800)
    win.show()
    win._goto_page(3)
    QTest.qWait(250)
    page = win.chat_page
    preview = []

    def inspect_card():
        dialog = app.activeModalWidget()
        combo = dialog.findChild(QComboBox)
        for name in ("沃雅妮莎", "钟离"):
            combo.setCurrentText(name)
            preview.append(" ".join(label.text() for label in dialog.findChildren(QLabel)))
        dialog.reject()

    QTimer.singleShot(50, inspect_card)
    page._new()
    assert "3月29日" in preview[0] and "12月31日" in preview[1]
    assert win._whisper_persona()["speaker"] == store.chat_speaker
    page._switch_mode(0)
    assert ai.active_mode(store.settings) == ai.OFFLINE_MODE
    store.new_chat("钟离")
    page._render_history()
    page._switch_mode(1)
    assert ai.active_mode(store.settings) == ai.WEB_MODE
    store.settings["character"] = "hutao"
    win._character_meta = get_character("hutao")
    assert win._whisper_persona()["speaker"] == "胡桃" and store.chat_speaker == "钟离"
    with patch("black.ai.deepseek_web.web_chat", return_value="可以，先看今日的安排。") as mock:
        page.input.setPlainText("现在几点？")
        page.send()
        QTest.qWait(300)
        assert not page._busy
        prompt = mock.call_args.args[1]
        assert all(x in prompt for x in ["你是 钟离", "本地时间", "目标", "计时", store.subjects()[0]["name"]])
        assert store.exams()[0]["name"] in prompt and "FAKE" not in prompt
        assert store.chat[-1]["content"].startswith("可以")
    gate = Event()

    def delayed(*args, **kwargs):
        assert gate.wait(10)
        return "稍后再聊。"

    with patch("black.ai.deepseek_web.web_chat", side_effect=delayed):
        page.input.setPlainText("换个主题")
        page.send()
        win._toggle_appearance()
        gate.set()
        QTest.qWait(500)
        assert page is win.chat_page and store.chat[-1]["content"] == "稍后再聊。"
    store._load_chat()
    assert store.chat_speaker == "钟离"
    win.grab().save(str(ROOT / "build/chat194.png"))
    from black.dialogs import ConfirmDialog
    from black.character_picker import CharacterPickerDialog
    from PyQt5.QtWidgets import QLineEdit

    def rename():
        dialog = app.activeModalWidget()
        dialog.findChild(QLineEdit).setText("  计网复习  ")
        dialog.accept()

    QTimer.singleShot(50, rename)
    page.manage_btn.menu().actions()[0].trigger()
    assert "计网复习" in page.sessions.currentText()
    store.append_chat("user", "继续")
    store._load_chat()
    assert store.sessions[-1]["title"] == "计网复习"
    with patch.object(ConfirmDialog, "ask", return_value=False):
        page._delete()
    assert store.chat[-1]["content"] == "继续"
    with patch.object(ConfirmDialog, "ask", return_value=True):
        page.clear_chat()
        assert not store.chat and "计网复习" in page.sessions.currentText()
        page._delete()
        assert len(store.sessions) == 2
        page._select(0)
        assert store.chat[0]["content"] == "旧记录"
        page._delete()
        page._delete()
    store._load_chat()
    assert len(store.sessions) == 1 and not store.chat and store.chat_speaker == "胡桃"
    picker = CharacterPickerDialog(win, "zhongli")
    for alias, role in [("岩王爷", "钟离"), ("芙芙", "芙宁娜"), ("沃尔沃", "沃雅妮莎")]:
        picker._query = alias
        assert any(picker._matches(m) and m["name"] == role for m in picker._metas.values())
    picker.deleteLater()
    dlg = SettingsDialog(win, store)
    dlg.show()
    QTest.qWait(100)
    assert dlg.web_eye_btn.width() >= dlg.web_eye_btn.sizeHint().width()
    dlg.close()
    res = ResourceDialog(win, "胡桃")
    res.show()
    with patch("black.auto_resources.catalog", return_value={"钟离": {"name": "钟离"}}), \
         patch("black.auto_resources.collect", return_value=(7, [])):
        res._catalog()
        QTest.qWait(180)
        res.auto_choice.hidePopup()
        res._automatic(1)
        QTest.qWait(180)
        assert res.changed and "新增 7" in res.status.text()
    res.close()
    win._shutdown()
    win.close()
    win.deleteLater()
    QTest.qWait(150)
    host = QWidget()
    layout = QVBoxLayout(host)
    spin, combo, text = QSpinBox(), QComboBox(), QTextEdit()
    combo.addItems(["a", "b"])
    spin.setValue(50)
    text.setPlainText("hi\n" * 80)
    for w in (spin, combo, text):
        layout.addWidget(w)
    host.show()
    host.activateWindow()
    QTest.qWait(100)
    text.setFocus()
    wheel(spin)
    wheel(combo)
    wheel(text.viewport())
    assert spin.value() == 50 and combo.currentIndex() == 0 and text.verticalScrollBar().value() == 0
    QTest.mouseClick(spin.lineEdit(), Qt.LeftButton)
    wheel(spin)
    assert spin.value() == 49
    QTest.mouseClick(text.viewport(), Qt.LeftButton)
    wheel(text.viewport())
    assert text.verticalScrollBar().value() > 0
    host.close()
    host.deleteLater()
    QTest.qWait(100)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as tmp:
        test(Path(tmp))
    print("OK")
