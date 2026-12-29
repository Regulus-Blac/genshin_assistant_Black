"""Journal, manual time and agenda regression checks with isolated app data."""
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt5.QtCore import QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test(base):
    for key in ("data", "cache", "journal"):
        os.environ[f"BLACK_{key.upper()}_DIR"] = str(base / key)
    from black import theme
    from black.store import Store
    from black.mainwindow import MainWindow

    theme.apply_theme(app)
    store = Store()
    store.update_settings(sound_volume=0, music_folder=str(base))
    win = MainWindow(store)
    win.show()
    QTest.qWait(250)
    key = date.today().isoformat()
    def submit(kind, text, button):
        def fill():
            dlg = app.activeModalWidget()
            field = dlg.findChild(kind)
            if kind == QSpinBox:
                field.setValue(text)
            elif kind == QPlainTextEdit:
                field.setPlainText(text)
            else:
                field.setText(text)
            next(b for b in dlg.findChildren(QPushButton) if b.text() == button).click()
        QTimer.singleShot(80, fill)
    submit(QSpinBox, 42, "保存")
    win.study_page.cards["algo"].timer_label.click()
    assert store.total_today() == 42 * 60
    store.set_manual_minutes("algo", key, 50)
    assert store.total_today() == 3000
    old = (date.today() - timedelta(days=1)).isoformat()
    store.subject("algo")["days"][old] = 120
    store.set_manual_minutes("algo", old, 20)
    assert store.total_all() == 4320
    store.set_manual_minutes("algo", old, 0)
    assert store.total_all() == 3120
    win._goto_page(1)
    page = win.journal_page
    page.tabs.setCurrentIndex(2)
    submit(QPlainTextEdit, "只写给自己", "保存日记")
    page._write_diary()
    assert store.diary_text(key) == "只写给自己"
    assert "只写给自己" not in store.write_daily_note(key).read_text("utf8")
    page.tabs.setCurrentIndex(1)
    submit(QLineEdit, "晨读", "保存")
    page._plan(False)
    submit(QLineEdit, "阅读", "保存")
    page._plan(True)
    assert store.plans(key)[0]["title"] == "阅读"
    page._toggle()
    assert store.plans(key)[0]["done"]
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    store.save_plan(tomorrow, "跨日", "00:05", 10)
    when = datetime.fromisoformat(key+"T23:55")
    assert len(store.due_plans(when)) == 1
    assert not Store().due_plans(when)
    store.delete_plan(tomorrow, store.plans(tomorrow)[0])
    assert not store.plans(tomorrow)
    win._shutdown()
    win.close()
    win.deleteLater()
    QTest.qWait(120)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as tmp:
        test(Path(tmp))
    print("OK")
