"""Playback identity and background work, using only bundled audio and temporary data."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check_window(base: Path) -> None:
    for key in ("DATA", "JOURNAL", "CACHE"):
        os.environ[f"BLACK_{key}_DIR"] = str(base / key)
    from black import theme
    from black.mainwindow import MainWindow
    from black.music_service import Track, cache_path_for
    from black.pages.music import TrackDelegate
    from black.store import Store

    app = QApplication.instance()
    theme.apply_theme(app)
    folder = base / "library"
    folder.mkdir()
    source = ROOT / "assets" / "music" / "星落之庭.wav"
    for name in ("a.wav", "b.wav", "c.wav"):
        shutil.copyfile(source, folder / name)
    store = Store()
    store.update_settings(music_folder=str(folder), music_volume=0, auto_play_bgm=False)
    store.save_exam({"name": "历史考试", "date": "2001-01-01"})
    win = MainWindow(store)
    win.sounds.enabled = False
    win.setAttribute(Qt.WA_DontShowOnScreen)
    win.resize(1280, 840)
    win.show()
    QTest.qWait(650)

    def check_row(view, row, playing=True):
        QTest.qWait(200)
        delegate = view.itemDelegate()
        item = view.item(row)
        assert view.itemWidget(item) is None
        assert delegate.current_key == item.data(TrackDelegate.KeyRole) == win.music_engine.current_playable().key
        assert delegate.playing == playing

    try:
        assert win.music_engine.volume == 0
        win._goto_page(2)
        page = win.music_page
        page.tabs.setCurrentIndex(1)
        page._play_local_item(page.local_list.item(1))
        check_row(page.local_list, 1)
        page.local_list.setCurrentRow(0)
        page.next_track()
        check_row(page.local_list, 2)
        assert page.local_list.currentRow() == 0
        page.local_search.setText("c.wav")
        check_row(page.local_list, 0)
        page.local_search.clear()
        page.toggle_playback()
        check_row(page.local_list, 2, False)
        assert not page.album._timer.isActive()

        playlist = store.create_playlist("测试")
        for name in ("missing.wav", "a.wav", "b.wav"):
            store.add_to_playlist(playlist["id"], page._entry_from_local(folder / name))
        page._refresh_playlists(playlist["id"])
        page.tabs.setCurrentIndex(0)
        page._play_playlist_item(page.playlist_list.item(2))
        check_row(page.playlist_list, 2)
        win._toggle_appearance()
        QTest.qWait(400)
        page = win.music_page
        check_row(page.playlist_list, 2)
        assert page._queue_matches_tab()
        if win.tray:
            assert win.tray_player._palette_mode == theme.MODE
        page.playlist_search.setText("b.wav")
        assert page.playlist_list.count() == 1
        page.playlist_list.setCurrentRow(0)
        page._remove_playlist_item()
        assert [entry["title"] for entry in playlist["tracks"]] == ["missing", "a"]

        page.tabs.setCurrentIndex(2)
        tracks = [Track("netease", str(i), "同名曲目", "测试") for i in range(2)]
        shutil.copyfile(source, cache_path_for(tracks[1]))
        page._on_search_ok(tracks)
        page._play_online_item(page.online_list.item(1))
        check_row(page.online_list, 1)
        win._toggle_appearance()
        QTest.qWait(400)
        page = win.music_page
        check_row(page.online_list, 1)
        assert page.album._timer.isActive()
        win._goto_page(0)
        assert not page.album._timer.isActive()
        assert win.stage.eq._timer.isActive()
        with patch.object(store, "subjects", wraps=store.subjects) as subjects:
            win.timer._tick()
            subjects.assert_not_called()
            win.timer.start("algo")
            assert subjects.call_count == 1
            win.hide()
            subjects.reset_mock()
            QTest.qWait(1150)
            assert store.active_elapsed(subject_id="algo") >= 1
            subjects.assert_not_called()
            assert not any(t.isActive() for t in (win.stage._timer, win.stage.eq._timer, page.album._timer))
        win.show()
        assert win.study_page.cards["algo"].info["live_seconds"] >= 1
        assert win.stage._timer.isActive() and win.stage.eq._timer.isActive()
        win.timer.pause_all()
        page.engine.stop()
        assert not page.online_list.itemDelegate().current_key
    finally:
        win._shutdown()
        win.deleteLater()
        QTest.qWait(150)


if __name__ == "__main__":
    os.environ.setdefault("QT_MULTIMEDIA_PREFERRED_PLUGINS", "windowsmediafoundation")
    application = QApplication(sys.argv)
    application.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as tmp:
        check_window(Path(tmp))
    print("OK")
