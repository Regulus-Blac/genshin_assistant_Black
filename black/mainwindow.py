from __future__ import annotations

import ctypes
import logging
import random
import time
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    QUrl,
)
from PyQt5.QtGui import QCursor, QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QLayout,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
    QAction,
)

from . import content, render_mode, theme
from .character_picker import CharacterPickerDialog
from .dialogs import NoticeDialog
from .characters import (
    set_show_extras,
    DEFAULT_CHARACTER_ID,
    get_character,
    get_look,
    legacy_look_id,
)
from .landscape_stage import LandscapeStage
from .levels import format_duration
from .media_import import track_name
from .music_service import MusicEngine
from .overlay import LevelUpOverlay
from .pages.chat import ChatPage
from .pages.journal import JournalPage
from .pages.music import MusicPage
from .pages.settings import SettingsDialog
from .pages.study import StudyPage
from .paimon_popup import PaimonWhisperPopup
from . import styles
from .sounds import Sounds
from .stage import CharacterStage
from .store import Store
from .timer import TimerEngine
from .tts import TTSService
from .whispers import choose_whisper_avatar
from .voices import VoiceBank, VoicePlayer
from .widgets import IconButton, NavTab, TitleBar, TrayPlayer
from .paths import USER_PACKS

log = logging.getLogger(__name__)
SCAN_BUDGET = 0.3
SWITCH_BUDGET = 1.5

WEEKDAYS = "一二三四五六日"


class _ResizeHandle(QWidget):
    """Invisible edge/corner grip for the frameless main window."""

    def __init__(self, parent: "MainWindow", edges: tuple[str, ...]) -> None:
        super().__init__(parent)
        self.edges = set(edges)
        self._start = None
        self._start_geo = None
        self._raised = False
        self.setMouseTracking(True)
        self.setStyleSheet("background: transparent;")
        self.setCursor(self._cursor_for_edges())
        self.setToolTip("拖动边缘调整窗口大小")

    def _cursor_for_edges(self):
        if {"left", "right"} & self.edges and {"top", "bottom"} & self.edges:
            return Qt.SizeFDiagCursor if ("left" in self.edges) == ("top" in self.edges) else Qt.SizeBDiagCursor
        if {"left", "right"} & self.edges:
            return Qt.SizeHorCursor
        return Qt.SizeVerCursor

    def update_zone(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        w, h = parent.width(), parent.height()
        # The visible rounded card starts 18px inside the translucent top-level
        # window.  Put the fallback grip on that visible border, not in the
        # invisible shadow area.
        b, inset, c = 16, 12, 28
        x, y, ww, hh = 0, 0, w, h
        if self.edges == {"left"}:
            x, y, ww, hh = inset, c, b, max(1, h - 2 * c)
        elif self.edges == {"right"}:
            x, y, ww, hh = w - inset - b, c, b, max(1, h - 2 * c)
        elif self.edges == {"top"}:
            x, y, ww, hh = c, inset, max(1, w - 2 * c), b
        elif self.edges == {"bottom"}:
            x, y, ww, hh = c, h - inset - b, max(1, w - 2 * c), b
        else:
            x = inset if "left" in self.edges else w - inset - b
            y = inset if "top" in self.edges else h - inset - b
            ww = hh = b
        changed = self.geometry() != QRect(x, y, ww, hh)
        if changed:
            self.setGeometry(x, y, ww, hh)
        if not self._raised:
            # Raising a widget forces a repaint of its area; doing that for all
            # eight grips on every resize event is a large part of the visible
            # flicker while the window is being dragged smaller.
            self.raise_()
            self._raised = True

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._start = event.globalPos()
            self._start_geo = self.parentWidget().geometry()
            begin = getattr(self.parentWidget(), "_begin_interactive_resize", None)
            if begin is not None:
                begin()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._start is None or self._start_geo is None or not (event.buttons() & Qt.LeftButton):
            return super().mouseMoveEvent(event)
        parent = self.parentWidget()
        dx = event.globalPos().x() - self._start.x()
        dy = event.globalPos().y() - self._start.y()
        geo = QRect(self._start_geo)
        min_w = max(560, parent.minimumWidth())
        min_h = max(260, parent.minimumHeight())
        if "left" in self.edges:
            new_left = min(self._start_geo.left() + dx, self._start_geo.right() - min_w + 1)
            geo.setLeft(new_left)
        if "right" in self.edges:
            geo.setRight(max(self._start_geo.right() + dx, self._start_geo.left() + min_w - 1))
        if "top" in self.edges:
            new_top = min(self._start_geo.top() + dy, self._start_geo.bottom() - min_h + 1)
            geo.setTop(new_top)
        if "bottom" in self.edges:
            geo.setBottom(max(self._start_geo.bottom() + dy, self._start_geo.top() + min_h - 1))
        parent.setGeometry(geo)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._start = None
        self._start_geo = None
        end = getattr(self.parentWidget(), "_end_interactive_resize", None)
        if end is not None:
            end()
        super().mouseReleaseEvent(event)
class MainWindow(QMainWindow):
    def __init__(self, store: Store) -> None:
        super().__init__(None)
        self.store = store
        self._shutting_down = False
        self._maximized = False
        self._compact = False
        self._narrow = False
        self._in_size_move = False
        self._normal_geometry: QRect | None = None
        self._recent_quotes: list[str] = []
        self._had_active = False
        self._last_greeting_key = None
        self._portrait_memory: dict[str, str] = {}
        self._character_meta = get_character(DEFAULT_CHARACTER_ID)
        self._recreate_whisper_popup()
        self._rng = random.Random()

        flags = Qt.Window | Qt.FramelessWindowHint
        if self.store.settings.get("always_on_top", False):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._apply_brand()
        self._chat_drafts = {}
        self.setMinimumSize(560, 260)

        self.timer = TimerEngine(self.store, self)
        self.sounds = Sounds(self)
        self.sounds.volume = float(self.store.settings.get("sound_volume", 80) or 0) / 100.0
        set_show_extras(bool(self.store.settings.get("show_extra_art", True)))
        self.voices = VoiceBank()
        self.voice_player = VoicePlayer(self)
        self.tts = TTSService(self)
        self.music_engine = MusicEngine(
            self, volume=int(self.store.settings.get("music_volume", 42))
        )

        self._build_ui()
        self._resize_handles: list[_ResizeHandle] = []
        self._build_resize_handles()
        self._setup_tray()
        self._wire_signals()
        self._apply_window_size()
        self._restore_character()
        self._refresh_global()
        self._set_initial_quote()
        self._schedule_whisper(first=True)
        self.overlay = LevelUpOverlay(self)
        self.overlay.dismissed.connect(self.overlay.hide)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._about_to_quit)
            app.installEventFilter(self)
        QTimer.singleShot(400, self._startup)

    # ------------------------------------------------------------------ UI
    def _build_ui(self, import_panel=None, pending_chat=None) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        self.outer = QVBoxLayout(central)
        # The layout must not advertise its content minimum as the window
        # minimum: otherwise Windows clamps a shrinking window at the wide
        # pre-compact layout size and the window visibly jumps when the
        # compact layout finally kicks in.  Content reflows and scrolls
        # instead, and setMinimumSize() below stays authoritative.
        self.outer.setSizeConstraint(QLayout.SetNoConstraint)
        self.outer.setContentsMargins(18, 18, 18, 18)
        self.outer.setSpacing(0)
        self.root = QWidget()
        self.root.setObjectName("RootCard")
        self.root.setAttribute(Qt.WA_StyledBackground, True)
        self.outer.addWidget(self.root)
        root_lay = QVBoxLayout(self.root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)
        self.root_lay = root_lay

        self.titlebar = TitleBar()
        self.titlebar.style_btn.clicked.connect(self._choose_style)
        root_lay.addWidget(self.titlebar)

        _meta, _look = self._stored_character_look()
        self.stage = self._make_stage(str(_look.get("art") or "art_snow.jpg"), _look)

        content_host = QWidget()
        self.content_host = content_host
        content_lay = QVBoxLayout(content_host)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)

        nav_row = QWidget()
        nav_lay = QHBoxLayout(nav_row)
        nav_lay.setContentsMargins(2, 0, 2, 0)
        nav_lay.setSpacing(3)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_tabs: list[NavTab] = []
        for i, label in enumerate(("修习", "手札", "乐音", "交谈")):
            tab = NavTab(label)
            self.nav_group.addButton(tab, i)
            nav_lay.addWidget(tab)
            self.nav_tabs.append(tab)
        nav_lay.addStretch(1)
        self.whisper_btn = IconButton("sparkle", "让同行者说一句", size=16, button_size=30, color=theme.GOLD_SOFT)
        self.whisper_btn.clicked.connect(lambda: self._show_whisper(manual=True))
        nav_lay.addWidget(self.whisper_btn)
        self.theme_btn = IconButton(
            "moon" if theme.is_light() else "sun",
            "切换到夜晚模式" if theme.is_light() else "切换到白天模式",
            size=16,
            button_size=30,
            color=theme.GOLD_SOFT,
        )
        self.theme_btn.clicked.connect(self._toggle_appearance)
        nav_lay.addWidget(self.theme_btn)
        self.settings_btn = IconButton("settings", "设置", size=16, button_size=30, color=theme.MUTED)
        self.settings_btn.clicked.connect(self._open_settings)
        nav_lay.addWidget(self.settings_btn)
        content_lay.addWidget(nav_row)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background: rgba(217,188,125,26); border: none;")
        content_lay.addWidget(line)
        content_lay.addSpacing(13)

        self.study_page = StudyPage(self.store, self.timer)
        self.journal_page = JournalPage(self.store)
        self.music_page = MusicPage(self.store, self.music_engine, import_panel=import_panel)
        self.chat_page = pending_chat or ChatPage(self.store)
        self.stack = QStackedWidget()
        for page in (self.study_page, self.journal_page, self.music_page, self.chat_page):
            self.stack.addWidget(page)
        self.stack_scroll = QScrollArea()
        self.stack_scroll.setFrameShape(QFrame.NoFrame)
        self.stack_scroll.setWidgetResizable(True)
        self.stack_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack_scroll.setMinimumWidth(0)
        self.stack_scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.stack_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.stack_scroll.setWidget(self.stack)
        self.stack.setMinimumWidth(0)
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        content_lay.addWidget(self.stack_scroll, 1)
        self.nav_tabs[0].setChecked(True)
        self.nav_group.idClicked.connect(self._goto_page)
        self.stack.currentChanged.connect(lambda _idx: self._sync_stack_min_height())
        self._sync_stack_min_height()

        self._layout_body(str(_look.get("orientation", "portrait")))
        self.stage.set_orientation(str(_look.get("orientation", "portrait")))

        self.size_grip = QSizeGrip(self)
        self.size_grip.setFixedSize(18, 18)
        self.size_grip.setStyleSheet("background: transparent;")
        self.size_grip.setToolTip("拖动调整窗口大小")
        self.size_grip.raise_()

        self.titlebar.minimize_clicked.connect(self.showMinimized)
        self.titlebar.close_clicked.connect(self.close)
        self.titlebar.maximize_toggled.connect(self._toggle_maximize)
        self.titlebar.pin_toggled.connect(self._on_pin_toggled)
        self.titlebar.set_pinned(bool(self.store.settings.get("always_on_top", False)))

        self._connect_stage_signals(self.stage)
        QTimer.singleShot(0, self._apply_compact_mode)

    # Hysteresis bands: enter compact below the first value, only leave it
    # above the second one.  Without the gap a window hovering on the border
    # flips between layouts and flickers.
    COMPACT_ENTER_W, COMPACT_EXIT_W = 980, 1012
    COMPACT_ENTER_H, COMPACT_EXIT_H = 620, 650
    NARROW_ENTER_W, NARROW_EXIT_W = 760, 790

    def _apply_compact_mode(self) -> None:
        if not hasattr(self, "stage") or not hasattr(self, "study_page"):
            return
        if self._in_size_move:
            # Never swap the layout while the user is still dragging an edge;
            # the structural change is applied once on WM_EXITSIZEMOVE.
            return
        width, height = self.width(), self.height()
        if self._compact:
            compact = not (width >= self.COMPACT_EXIT_W and height >= self.COMPACT_EXIT_H)
        else:
            compact = width < self.COMPACT_ENTER_W or height < self.COMPACT_ENTER_H
        if self._narrow:
            narrow = width < self.NARROW_EXIT_W
        else:
            narrow = width < self.NARROW_ENTER_W
        structural = compact != self._compact or narrow != self._narrow
        expanded = self.body_orientation == "landscape" and not compact

        if structural:
            # Bundle the widget-tree changes into one repaint so no half-built
            # frame is ever shown.
            self.setUpdatesEnabled(False)
        try:
            if narrow != self._narrow:
                self._narrow = narrow
                if hasattr(self, "titlebar"):
                    self.titlebar.set_compact(narrow)
                self.study_page.set_compact(narrow)
                self.music_page.set_compact(narrow)
            if compact != self._compact:
                self._compact = compact
                self.stage.setVisible(not compact)
            self.study_page.set_expanded(expanded)
        finally:
            if structural:
                self.setUpdatesEnabled(True)
                self.update()

        if self.stack_scroll.horizontalScrollBarPolicy() != Qt.ScrollBarAlwaysOff:
            self.stack_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._sync_stack_min_height()
        if expanded:
            QTimer.singleShot(0, self._sync_stack_min_height)

    def eventFilter(self, obj, event):  # noqa: N802
        if (
            event.type() == QEvent.Wheel
            and getattr(self, "body_orientation", "portrait") == "landscape"
            and not self._compact
            and isinstance(obj, QWidget)
        ):
            on_stage = obj is self.stage or (self.stage.isVisible() and self.stage.isAncestorOf(obj))
            on_study = obj is self.study_page or self.study_page.isAncestorOf(obj)
            if on_stage or on_study:
                bar = self.stack_scroll.verticalScrollBar()
                if bar.maximum() > 0:
                    bar.setValue(bar.value() - event.angleDelta().y())
                    event.accept()
                    return True
        return super().eventFilter(obj, event)

    def _layout_body(self, orientation: str) -> None:
        """Switch the main body between portrait (side-by-side) and landscape
        (stacked banner + full-width pages).  Widgets are reparented rather than
        rebuilt, so the timer, music queue and journal state survive the switch.
        """
        orientation = "landscape" if orientation == "landscape" else "portrait"
        stage = self.stage
        content = self.content_host
        old = getattr(self, "body", None)
        if old is not None:
            old_layout = old.layout()
            if old_layout is not None:
                old_layout.removeWidget(stage)
                old_layout.removeWidget(content)
            stage.setParent(None)
            content.setParent(None)
            self.root_lay.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self.body = QWidget()
        self.root_lay.addWidget(self.body, 1)
        if orientation == "landscape":
            self.body_lay = QVBoxLayout(self.body)
            self.body_lay.setContentsMargins(16, 0, 16, 15)
            self.body_lay.setSpacing(10)
        else:
            self.body_lay = QHBoxLayout(self.body)
            self.body_lay.setContentsMargins(16, 0, 16, 15)
            self.body_lay.setSpacing(18)
        self.body_lay.addWidget(stage)
        self.body_lay.addWidget(content, 1)
        self.body_orientation = orientation
        self.body_lay.activate()
        self._position_resize_handles()
        self._apply_compact_mode()

    def _sync_stack_min_height(self) -> None:
        if not hasattr(self, "stack"):
            return
        page = self.stack.currentWidget()
        if page is not None:
            needed = max(1, page.sizeHint().height(), page.minimumSizeHint().height())
            if self.stack.minimumHeight() != needed:
                self.stack.setMinimumHeight(needed)

    def _wire_signals(self) -> None:
        self.study_page.note_preview_requested.connect(self._open_journal)
        self.study_page.data_changed.connect(self._on_data_changed)
        self.chat_page.open_settings_requested.connect(self._open_ai_settings)
        # The timer and music engine outlive a theme rebuild.  Connect their
        # signals only once so a palette switch cannot duplicate callbacks.
        if getattr(self, "_engine_wired", False):
            return
        self._engine_wired = True
        self.timer.tick.connect(self._on_timer_tick)
        self.timer.active_changed.connect(self._update_tray_status)
        self.timer.session_finished.connect(self._on_session_finished)
        self.timer.level_ups.connect(self._on_level_ups)
        self.timer.day_changed.connect(self._on_day_changed)
        self.music_engine.track_changed.connect(self._on_track_changed)
        self.music_engine.loading_changed.connect(self._on_music_loading)
        self.music_engine.error_occurred.connect(self._on_music_error)
        self.music_engine.mode_changed.connect(self._update_tray_status)
        self.music_engine.queue_changed.connect(self._update_tray_status)

    def _apply_window_size(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            w = min(1380, max(560, avail.width() - 60))
            h = min(864, max(260, avail.height() - 60))
            self.resize(w, h)
            self.move(
                avail.left() + max(0, (avail.width() - w) // 2),
                avail.top() + max(0, (avail.height() - h) // 2),
            )
        else:
            self.resize(1380, 860)

    def _build_resize_handles(self) -> None:
        for edges in (
            ("left",),
            ("right",),
            ("top",),
            ("bottom",),
            ("left", "top"),
            ("right", "top"),
            ("left", "bottom"),
            ("right", "bottom"),
        ):
            handle = _ResizeHandle(self, edges)
            self._resize_handles.append(handle)
        self._position_resize_handles()

    def _position_resize_handles(self) -> None:
        if not hasattr(self, "_resize_handles"):
            return
        for handle in self._resize_handles:
            if self._maximized:
                if handle.isVisible():
                    handle.hide()
            else:
                if not handle.isVisible():
                    handle.show()
                handle.update_zone()

    def _stored_character_look(self) -> tuple[dict, dict]:
        meta = get_character(self.store.settings.get("character", DEFAULT_CHARACTER_ID))
        look_id = str(self.store.settings.get("look", "") or "")
        if not look_id:
            look_id = legacy_look_id(meta["id"], self.store.settings.get("art")) or ""
        return meta, get_look(meta, look_id)

    def _make_stage(self, art: str, look: dict):
        stage_cls = LandscapeStage if str(look.get("orientation", "portrait")) == "landscape" else CharacterStage
        return stage_cls(art)

    def _connect_stage_signals(self, stage) -> None:
        stage.petted.connect(self._on_stage_petted)
        stage.chat_requested.connect(lambda: self._goto_page(3))
        stage.character_requested.connect(self._open_character_picker)
        stage.orientation_requested.connect(self._toggle_stage_orientation)
        stage.music_toggle_requested.connect(self.music_page.toggle_playback)
        stage.music_next_requested.connect(self.music_page.next_track)

    def _apply_stage_look(self, meta: dict, look: dict) -> None:
        self._character_meta = meta
        orientation = str(look.get("orientation", "portrait"))
        desired = LandscapeStage if orientation == "landscape" else CharacterStage
        if getattr(self.stage, "ORIENTATION", "portrait") != orientation:
            new = desired(str(look.get("art") or "art_snow.jpg"))
            self.stage = new
            self._connect_stage_signals(new)
            self._layout_body(orientation)
            new.set_character(meta, look["id"])
            self.stage.set_orientation(orientation)
            self._refresh_global()
            self._set_initial_quote()
            if self.overlay.isVisible():
                self.overlay.setGeometry(self.rect())
                self.overlay.raise_()
        else:
            self.stage.set_character(meta, look["id"])
            self.stage.set_orientation(orientation)

    def _toggle_stage_orientation(self) -> None:
        meta = self._character_meta
        looks = list(meta.get("looks", []))
        landscape = getattr(self.stage, "ORIENTATION", "portrait") == "landscape"
        if landscape:
            wanted = str(self._portrait_memory.get(meta["id"], ""))
            candidates = [item for item in looks if item.get("orientation", "portrait") == "portrait"]
            look = next((item for item in candidates if item["id"] == wanted), None)
            if look is None and candidates:
                look = candidates[0]
        else:
            current_look = str(self.store.settings.get("look", "") or "")
            if current_look:
                self._portrait_memory[meta["id"]] = current_look
            candidates = [item for item in looks if item.get("orientation") == "landscape"]
            look = candidates[0] if candidates else None
        if not look:
            NoticeDialog.show_message(self, "切换立绘", "这个角色还没有对应方向的立绘。")
            return
        # If the character has several art pieces in the requested direction
        # (Vodyanitsa has eight), let the user pick one instead of silently
        # choosing the first.  Official characters usually have exactly one.
        if not landscape and len(candidates) > 1 and hasattr(self.stage, "orientation_btn"):
            menu = QMenu(self)
            for candidate in candidates:
                action = menu.addAction(str(candidate.get("label", "立绘")))
                action.setData(str(candidate.get("id", "")))
            chosen = menu.exec_(
                self.stage.orientation_btn.mapToGlobal(
                    QPoint(0, self.stage.orientation_btn.height() + 2)
                )
            )
            if not chosen:
                return
            chosen_look = get_look(meta, str(chosen.data() or ""))
            if chosen_look.get("orientation") != look.get("orientation"):
                return
            look = chosen_look
        self.store.settings["character"] = meta["id"]
        self.store.settings["look"] = look["id"]
        self.store.save()
        self._apply_stage_look(meta, look)
        self.sounds.interact()

    def _restore_character(self) -> None:
        meta, look = self._stored_character_look()
        self._character_meta = meta
        self.store.settings["character"] = meta["id"]
        self.store.settings["look"] = look["id"]
        self.stage.set_character(meta, look["id"])

    def _open_character_picker(self) -> None:
        dialog = CharacterPickerDialog(
            self,
            str(self._character_meta.get("id", DEFAULT_CHARACTER_ID)),
            str(self.store.settings.get("look", "") or ""),
            store=self.store,
        )
        self.sounds.open()
        if dialog.exec_() != dialog.Accepted or not dialog.result_data:
            self.sounds.cancel()
            return
        cid = str(dialog.result_data.get("character", DEFAULT_CHARACTER_ID))
        meta = get_character(cid)
        look = get_look(meta, str(dialog.result_data.get("look", "")))
        self._character_meta = meta
        if look.get("orientation", "portrait") == "portrait":
            self._portrait_memory[meta["id"]] = look["id"]
        self.store.settings["character"] = meta["id"]
        self.store.settings["look"] = look["id"]
        self.store.save()
        self._apply_stage_look(meta, look)
        self._last_greeting_key = None
        self._update_clock()
        self.stage.add_hearts(QPointF(self.stage.width() * 0.55, self.stage.height() * 0.48))
        self.sounds.interact()
        self._set_stage_quote(
            {
                "speaker": meta["name"],
                "text": f"我是{meta['name']}，{styles.current['joined']}",
            }
        )

    # ------------------------------------------------------------------ initial / global refresh
    def _startup(self) -> None:
        self._write_note()
        if int(self.store.data.get("launches", 0)) <= 2:
            self._set_stage_quote(
                {
                    "speaker": self._character_meta["name"],
                    "text": styles.current["welcome"],
                }
            )
        if self.store.settings.get("auto_play_bgm") and not self.music_engine.current_playable():
            self.music_page.start_default()

    def _refresh_global(self) -> None:
        self._last_greeting_key = None
        self._update_clock()
        self._refresh_stats()
        self._update_exam_label()
        self._update_tray_status()
        self._update_music_initial()

    def _refresh_stats(self) -> None:
        subjects = self.store.subjects()
        today = sum(s["today_seconds"] for s in subjects)
        streak = max((s["streak"] for s in subjects), default=0)
        self.stage.set_stats(format_duration(today), streak)
        if self.stack.currentWidget() is self.study_page:
            self.study_page.refresh_live(subjects)

    @staticmethod
    def _elapsed_clock(seconds: int) -> str:
        seconds = max(0, int(seconds))
        m, s = divmod(seconds, 60)
        return f"{m}:{s:02d}"

    def _update_clock(self) -> None:
        now = datetime.now()
        self._clock_minute = now.strftime("%H:%M")
        self.stage.set_time(self._clock_minute)
        running = self.store.active_subjects()
        if len(running) == 1:
            elapsed = self.store.active_elapsed(now, subject_id=running[0]["id"])
            text = f"专注中 · {running[0]['name']} {self._elapsed_clock(elapsed)}"
        else:
            text = f"专注中 · {len(running)} 项并行" if running else "待机中"
        self.titlebar.set_status(text, bool(running))
        names = "」「".join(sub["name"] for sub in running)
        user = str(self.store.settings.get("user_name", styles.current["user"]))
        key = (now.date(), now.hour, names, user)
        if key != self._last_greeting_key:
            self._last_greeting_key = key
            self.stage.set_greeting(
                content.greeting(now, user),
                f"「{names}」的计时正在继续。我会替你守好这一小段安静。" if running
                else content.greeting_sub(now, False),
            )
            self.stage.set_date(
                f"{now.month}月{now.day}日 · 周{WEEKDAYS[now.weekday()]}",
                f"{styles.current['location']} · {self._character_meta['name']}",
            )

    def _update_exam_label(self, now: datetime | None = None) -> None:
        now = now or datetime.now()
        all_exams = self.store.exams(now)
        exams = [e for e in all_exams if not e.get("passed")]
        if exams:
            nearest = exams[0]
            self.stage.set_exam(f"{nearest['name']} · {nearest['label']}")
        else:
            self.stage.set_exam("所有考试已结束" if all_exams else "考试日期待设定")

    def _update_music_initial(self) -> None:
        if self.music_engine.current_playable():
            item = self.music_engine.current_playable()
            self.stage.set_track(item.title, item.subtitle, self.music_engine.is_playing())
            return
        files = self.music_page._local_paths
        if files:
            self.stage.set_track(track_name(files[0].stem), "本地曲库 · 点击播放", False)
        else:
            self.stage.set_track("尚未选择乐曲", "去「乐音」选一首", False)

    # ------------------------------------------------------------------ timer signals
    def _on_timer_tick(self) -> None:
        if not self._shutting_down:
            now = datetime.now()
            minute = now.replace(second=0, microsecond=0)
            if getattr(self, "_agenda_minute", None) != minute:
                self._agenda_minute = minute
                due = self.store.due_plans(now)
                if due:
                    from PyQt5.QtWidgets import QMessageBox
                    reminder = QMessageBox(QMessageBox.Information, "日程提醒", "\n".join(due))
                    reminder.setTextFormat(Qt.PlainText)
                    reminder.setWindowFlag(Qt.WindowStaysOnTopHint)
                    reminder.setAttribute(Qt.WA_DeleteOnClose)
                    if not hasattr(self, "_reminders"):
                        self._reminders = []
                    self._reminders.append(reminder)
                    reminder.finished.connect(lambda: self._reminders.remove(reminder))
                    reminder.show()
                if self.stack.currentIndex() == 1 and self.store.actives():
                    self.journal_page.refresh(write_today=True)
        # TimerEngine keeps saving and checking day rollover in the tray.
        if self._shutting_down or not self.isVisible() or self.isMinimized():
            return
        active = bool(self.store.actives())
        if active or self._had_active or datetime.now().strftime("%H:%M") != self._clock_minute:
            self._update_clock()
        if active or self._had_active:
            self._refresh_stats()
        self._had_active = active

    def _on_data_changed(self) -> None:
        self._refresh_global()
        if self.stack.currentIndex() == 1:
            self.journal_page.refresh(select_today=False, write_today=True)
        self._sync_stack_min_height()

    def _on_session_finished(self, summary: dict) -> None:
        self.sounds.chime()
        self._write_note_for_summary(summary)
        seconds = int(summary.get("seconds", 0))
        if seconds >= 60:
            message = (
                f"「{summary.get('name', '修习')}」的 {format_duration(seconds)} 已经写进今天的手札。"
                "去倒杯水吧，我在这里。"
            )
            self._set_stage_quote({"speaker": "Black", "text": message})
        if self.stack.currentIndex() == 1:
            self.journal_page.refresh(select_today=False, write_today=False)

    def _on_level_ups(self, ups: list) -> None:
        self.sounds.levelup()
        self.overlay.setGeometry(self.rect())
        self.overlay.show_levels(ups)
        if self.store.settings.get("tts_enabled") and ups:
            first = ups[0]
            self.speak(f"{first['name']}，等级提升到 {first['level']}，{first['title']}。")

    def _on_day_changed(self, new_day: str) -> None:
        try:
            d = datetime.strptime(new_day, "%Y-%m-%d").date()
            prev = (d - timedelta(days=1)).isoformat()
            self._write_note(prev)
        except Exception:
            pass
        self._update_clock()
        self.stage.set_date(
            f"{datetime.now().month}月{datetime.now().day}日 · 周{WEEKDAYS[datetime.now().weekday()]}",
            f"{styles.current['location']} · {self._character_meta['name']} · 新的一天",
        )
        self._update_exam_label()
        self.study_page.rebuild()
        self.journal_page.refresh(select_today=False, write_today=True)

    # ------------------------------------------------------------------ quotes
    def _speaker_meta(self, speaker: str) -> dict:
        return content.SPEAKERS.get(speaker, {})

    def _set_stage_quote(self, quote: dict) -> None:
        if quote.get("speaker") == self._character_meta["name"]:
            from .characters import companion
            self.stage.set_quote(quote, str(companion(quote["speaker"])["path"]))
            return
        meta = self._speaker_meta(str(quote.get("speaker", "Black")))
        self.stage.set_quote(quote, meta.get("avatar", "black.png"))

    def _set_initial_quote(self) -> None:
        quote = self._choose_quote(speaker=self._character_meta["name"])
        self._set_stage_quote(quote)
        self._recent_quotes.append(str(quote.get("text", "")))

    def _choose_quote(
        self,
        tags: list[str] | None = None,
        context: dict | None = None,
        speaker: str | None = None,
    ) -> dict:
        context = context or self.store.context()
        exclude = set(self._recent_quotes[-10:])
        for _ in range(4):
            quote = content.pick_quote(
                context=context,
                tags=tags,
                exclude=exclude,
                rng=self._rng,
                speaker=speaker,
            )
            if str(quote.get("text", "")) not in exclude:
                break
        self._recent_quotes.append(str(quote.get("text", "")))
        self._recent_quotes = self._recent_quotes[-12:]
        return quote

    def _whisper_persona(self) -> dict:
        if self.store.settings.get("whisper_avatar") == "@stage":
            from .characters import companion
            return companion(self._character_meta["name"])
        return choose_whisper_avatar(str(self.store.settings.get("whisper_avatar", "@stage")))

    def _schedule_whisper(self, first: bool = False) -> None:
        try:
            minutes = max(1, min(180, int(self.store.settings.get("quote_interval_min", 20) or 20)))
        except Exception:
            minutes = 20
        delay = min(minutes * 60_000, 4 * 60_000) if first else minutes * 60_000
        if not hasattr(self, "_whisper_timer"):
            self._whisper_timer = QTimer(self)
            self._whisper_timer.setSingleShot(True)
            self._whisper_timer.timeout.connect(self._whisper_timeout)
        self._whisper_timer.start(max(60_000, delay))

    def _whisper_timeout(self) -> None:
        self._schedule_whisper(False)
        if not self.store.settings.get("desktop_whisper", True):
            return
        if QApplication.activeModalWidget() is not None:
            return
        self._show_whisper(manual=False)

    def _show_whisper(self, manual: bool = False) -> None:
        if not manual and not self.store.settings.get("desktop_whisper", True):
            return
        persona = self._whisper_persona()
        quote = self._choose_quote(context=self.store.context(), speaker=persona["speaker"])
        self._set_stage_quote(quote)
        self._whisper_popup.pop(
            quote,
            str(persona["path"]),
            str(persona.get("role", "同行伙伴")),
            str(persona.get("color", theme.GOLD)),
            duration_ms=18000,
            voice_available=self._voice_available(persona["speaker"]),
            voice_enabled=bool(self.store.settings.get("voice_enabled", True)),
        )
        self._last_whisper = (str(persona["speaker"]), str(quote.get("text", "")))
        played = self._play_voice(persona["speaker"], str(quote.get("text", "")))
        if not played and self.store.settings.get("tts_enabled", False):
            self.speak(str(quote.get("text", "")))
        if manual:
            self.sounds.interact()

    def _whisper_another(self) -> None:
        persona = self._whisper_persona()
        quote = self._choose_quote(context=self.store.context(), speaker=persona["speaker"])
        self._set_stage_quote(quote)
        self._whisper_popup.pop(
            quote,
            str(persona["path"]),
            str(persona.get("role", "同行伙伴")),
            str(persona.get("color", theme.GOLD)),
            duration_ms=18000,
            voice_available=self._voice_available(persona["speaker"]),
            voice_enabled=bool(self.store.settings.get("voice_enabled", True)),
        )
        self._last_whisper = (str(persona["speaker"]), str(quote.get("text", "")))
        played = self._play_voice(persona["speaker"], str(quote.get("text", "")))
        if not played and self.store.settings.get("tts_enabled", False):
            self.speak(str(quote.get("text", "")))

    def _voice_available(self, speaker: str) -> bool:
        try:
            return bool(self.voices.files_for(speaker))
        except Exception:
            return False

    def _on_voice_toggled(self, enabled: bool) -> None:
        self.store.settings["voice_enabled"] = bool(enabled)
        self.store.save()
        speaker, text = getattr(self, "_last_whisper", ("", ""))
        self._whisper_popup.set_voice_state(self._voice_available(speaker), bool(enabled))
        if enabled:
            self._play_voice(speaker, text)
        else:
            self.voice_player.stop()

    def _play_voice(self, speaker: str, text: str) -> bool:
        """Play a user-imported line from data/voice if there is one."""
        if not self.store.settings.get("voice_enabled", True):
            return False
        try:
            path = self.voices.line_for(
                speaker,
                text,
                loose=bool(self.store.settings.get("voice_loose", True)),
            )
        except Exception:
            return False
        if path is None:
            return False
        self.voice_player.volume = int(self.store.settings.get("sound_volume", 80) or 80)
        return self.voice_player.play(path)

    def _on_stage_petted(self) -> None:
        self.sounds.interact()
        quote = self._choose_quote(tags=["cute", "courage", "default"], speaker=self._character_meta["name"])
        self._set_stage_quote(quote)
        if self.store.settings.get("tts_enabled", False):
            self.speak(str(quote.get("text", "")))

    def speak(self, text: str) -> None:
        if not text:
            return
        try:
            rate = int(self.store.settings.get("tts_rate", 0) or 0)
        except Exception:
            rate = 0
        self.tts.speak(text, rate)

    # ------------------------------------------------------------------ navigation / settings
    def _goto_page(self, index: int) -> None:
        if index < 0 or index >= self.stack.count():
            return
        changed = self.stack.currentIndex() != index
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self.nav_tabs):
            self.nav_tabs[index].setChecked(True)
        if index == 0 and changed:
            self.study_page.refresh_live()
        elif index == 1:
            self.journal_page.refresh(select_today=False, write_today=True)
        elif index == 3:
            self.chat_page.refresh_status()
        self._sync_stack_min_height()
        if changed:
            self.sounds.click()

    def _open_journal(self) -> None:
        self._goto_page(1)
        self.journal_page.show_today()

    def _open_ai_settings(self):
        self._open_settings(ai_section=True)

    def _open_settings(self, checked=False, *, ai_section=False) -> None:
        dialog = SettingsDialog(self, self.store)
        if ai_section:
            QTimer.singleShot(0, lambda: dialog.scroll.ensureWidgetVisible(dialog.ai_frame, 0, 10))
        self.sounds.open()
        accepted = dialog.exec_() == dialog.Accepted
        if getattr(dialog, "quit_requested", False):
            self._shutdown()
            return
        if accepted and dialog.result_data:
            self.sounds.confirm()
            self._apply_settings(dialog.result_data)
        else:
            self.sounds.cancel()

    def _apply_settings(self, data: dict) -> None:
        self.store.settings.update(data)
        self.store.save()
        set_show_extras(bool(self.store.settings.get("show_extra_art", True)))
        self.sounds.volume = float(self.store.settings.get("sound_volume", 80) or 0) / 100.0
        top = bool(data.get("always_on_top", False))
        if top != bool(self.windowFlags() & Qt.WindowStaysOnTopHint):
            visible = self.isVisible()
            self.setWindowFlag(Qt.WindowStaysOnTopHint, top)
            if visible:
                self.show()
        wanted_appearance = data.get("appearance")
        if wanted_appearance and theme.normalize_mode(wanted_appearance) != theme.MODE:
            # Rebuild after all settings are saved.  The new widgets read the
            # updated store and the new palette.
            self._set_appearance(str(wanted_appearance), persist=False)
            return
        self.titlebar.set_pinned(top)
        self.chat_page.refresh_status()
        self.music_page.load_local(initial=False)
        self.music_engine.set_volume(int(self.store.settings.get("music_volume", 42)))
        self._schedule_whisper(False)
        self._refresh_global()
        if data.get("auto_play_bgm") and not self.music_engine.is_playing():
            self.music_page.start_default()

    def _apply_brand(self):
        self.setWindowTitle("Black · " + styles.current["title"])
        self.setWindowIcon(QIcon(styles.current["icon"]))
        app = QApplication.instance()
        app.setApplicationDisplayName(self.windowTitle())
        app.setWindowIcon(self.windowIcon())
        if getattr(self, "tray", None):
            self.tray.setToolTip(self.windowTitle())
            self.tray.setIcon(self.windowIcon())

    def _choose_style(self):
        """Rescan the user folder, then switch directly or offer a menu."""
        t0 = time.perf_counter()
        styles.discover_user()
        styles.rebind_current()
        self.titlebar.refresh_style_button()
        elapsed = time.perf_counter() - t0
        if elapsed > SCAN_BUDGET:
            log.warning("风格包扫描耗时 %.0f ms（预算 %d ms）", elapsed * 1000, SCAN_BUDGET * 1000)
        others = [key for key in styles.packs if key != styles.current["key"]]
        if not others:
            NoticeDialog.show_message(self, "切换风格", "未发现其他风格包。把风格包文件夹放进 data/styles 后，再点这里就能看到它。")
            return
        if len(others) == 1:
            self._switch_style(others[0])
            return
        menu = QMenu(self)
        for key, pack in styles.packs.items():
            action = menu.addAction(QIcon(pack["icon"]), pack["name"])
            action.setData(key)
            action.setEnabled(pack is not styles.current)
        menu.addSeparator()
        menu.addAction("打开风格包文件夹", self.open_packs_folder)
        btn = self.titlebar.style_btn
        selection = menu.exec_(btn.mapToGlobal(btn.rect().bottomLeft()))
        target = selection.data() if selection else None
        if isinstance(target, str):
            self._switch_style(target)
        menu.deleteLater()

    def open_packs_folder(self) -> None:
        """Open ``data/styles`` in the file manager, creating it when missing."""
        try:
            USER_PACKS.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("无法创建风格包文件夹：%s", exc)
            NoticeDialog.show_message(self, "风格包文件夹", "无法打开风格包文件夹，请检查权限或磁盘空间。")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(USER_PACKS))):
            NoticeDialog.show_message(self, "风格包文件夹", "无法打开风格包文件夹，请检查权限或磁盘空间。")

    def _snapshot_mask(self) -> QLabel:
        """Freeze the current look over the window while the UI is rebuilt."""
        mask = QLabel(self)
        mask.setPixmap(self.grab())
        mask.setGeometry(self.rect())
        mask.show()
        mask.raise_()
        return mask

    def _apply_style_to_ui(self) -> None:
        self.voice_player.stop()
        self.voices = VoiceBank()
        self._recent_quotes.clear()
        self._portrait_memory.clear()
        self._apply_brand()
        theme.set_mode(theme.MODE)
        theme.apply_theme(QApplication.instance())
        self._rebuild_for_theme()

    def _switch_style(self, key):
        if key not in styles.packs or styles.current["key"] == key:
            return
        if self.chat_page._busy:
            NoticeDialog.show_message(self, "切换风格", "请等这条回复完成后再切换，以免消息进入其他对话。")
            return
        origin = styles.current["key"]
        target_name = styles.packs[key]["name"]
        self._chat_drafts[origin] = self.chat_page.input.toPlainText()
        t0 = time.perf_counter()
        mask = self._snapshot_mask()
        try:
            self.store.save_style_preferences()
            self.store.load_style(key)
            try:
                self._apply_style_to_ui()
            except Exception:
                # Put the user back on the theme that was working a moment ago.
                log.exception("切换到风格包 %s 失败，已回到 %s", key, origin)
                self.store.load_style(origin)
                try:
                    self._apply_style_to_ui()
                except Exception:
                    log.exception("回到风格包 %s 时重建界面也失败了", origin)
                self.store.save()
                self.chat_page.input.setPlainText(self._chat_drafts.get(origin, ""))
                NoticeDialog.show_message(self, "切换风格", f"切换到「{target_name}」时出了点问题，已回到当前风格。")
                return
            self.store.save()
            self.chat_page.input.setPlainText(self._chat_drafts.get(key, ""))
            self._show_pack_welcome(key)
        finally:
            mask.deleteLater()
            elapsed = time.perf_counter() - t0
            if elapsed > SWITCH_BUDGET:
                log.warning("切换到风格包 %s 耗时 %.0f ms（预算 %.1f s）", key, elapsed * 1000, SWITCH_BUDGET)

    def _show_pack_welcome(self, key: str) -> None:
        """First visit to a theme: greet with the pack's own welcome line."""
        if not self.store.mark_visited(key):
            return
        name = self._character_meta["name"]
        from .characters import companion

        self.stage.set_quote({"speaker": name, "text": styles.current["welcome"], "tags": ["default"]},
                             str(companion(name)["path"]))

    def _toggle_appearance(self) -> None:
        self._set_appearance("light" if not theme.is_light() else "dark")

    def _set_appearance(self, mode: str, *, persist: bool = True) -> None:
        mode = theme.normalize_mode(mode)
        if mode == theme.MODE:
            return
        if persist:
            self.store.settings["appearance"] = mode
            self.store.save()
        theme.set_mode(mode)
        app = QApplication.instance()
        if app is not None:
            theme.apply_theme(app)
        self._rebuild_for_theme()
        if self.isVisible():
            anim = QPropertyAnimation(self, b"windowOpacity", self)
            anim.setDuration(220)
            anim.setStartValue(0.58)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.start(QPropertyAnimation.DeleteWhenStopped)

    def _rebuild_for_theme(self) -> None:
        """Rebuild the visible UI in place while keeping engines and state.

        The timer, music player, tray and current sessions stay alive; only the
        widget tree is recreated so every inline style and custom painter picks
        up the new palette.
        """
        page = self.stack.currentIndex() if hasattr(self, "stack") else 0
        journal_tab = self.journal_page.tabs.currentIndex()
        journal_date = self.journal_page.calendar.date()
        music_tab = self.music_page.tabs.currentIndex()
        playlist = self.music_page._current_playlist_id
        source = self.music_page._queue_source
        query = self.music_page.search_edit.text()
        results = self.music_page._online_tracks
        panel = self.music_page.import_panel
        keep_import = panel.busy()
        self.music_page.shutdown(keep_import=keep_import)
        pending_chat = self.chat_page if self.chat_page._busy else None
        if pending_chat:
            pending_chat.open_settings_requested.disconnect(self._open_ai_settings)
            self.stack.removeWidget(pending_chat)
            pending_chat.setParent(self)
        old_central = self.takeCentralWidget()
        if old_central is not None:
            old_central.hide()
            old_central.setParent(None)
            old_central.deleteLater()
        self._recreate_whisper_popup()
        self._compact = self._narrow = False
        self._build_ui(panel if keep_import else None, pending_chat)
        self.music_page._queue_source = source
        self.music_page._refresh_playlists(playlist)
        self.music_page.search_edit.setText(query)
        if results:
            self.music_page._on_search_ok(results)
        self.music_page.tabs.setCurrentIndex(music_tab)
        self.music_page._update_queue_label()
        self._position_resize_handles()
        self._wire_signals()
        self.titlebar.set_pinned(bool(self.store.settings.get("always_on_top", False)))
        if self._maximized:
            self.outer.setContentsMargins(0, 0, 0, 0)
            self.root.setProperty("maximized", "true")
            self.size_grip.hide()
        else:
            self.outer.setContentsMargins(18, 18, 18, 18)
            self.root.setProperty("maximized", "false")
        theme.set_prop(self.root, "maximized", "true" if self._maximized else "false")
        self.setProperty("customMaximized", self._maximized)
        self.titlebar.set_maximized_icon(self._maximized)
        self._restore_character()
        self._refresh_global()
        self._set_initial_quote()
        self._goto_page(page)
        self.journal_page.calendar.setDate(journal_date)
        self.journal_page.tabs.setCurrentIndex(journal_tab)
        if self.overlay.isVisible():
            self.overlay.setGeometry(self.rect())
            self.overlay.raise_()
        self._schedule_whisper(False)

    def _recreate_whisper_popup(self) -> None:
        old = getattr(self, "_whisper_popup", None)
        if old is not None:
            try:
                old.close()
                old.deleteLater()
            except Exception:
                pass
        self._whisper_popup = PaimonWhisperPopup()
        self._whisper_popup.another_requested.connect(self._whisper_another)
        self._whisper_popup.accepted.connect(lambda: self.sounds.interact())
        self._whisper_popup.voice_toggled.connect(self._on_voice_toggled)

    def _on_pin_toggled(self, checked: bool) -> None:
        self.store.settings["always_on_top"] = bool(checked)
        self.store.save()
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        if visible:
            self.show()

    def _toggle_maximize(self) -> None:
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        if not self._maximized:
            self._normal_geometry = self.geometry()
            if screen:
                self.setGeometry(screen.availableGeometry())
            self.outer.setContentsMargins(0, 0, 0, 0)
            self._maximized = True
            self.root.setProperty("maximized", "true")
            self.size_grip.hide()
        else:
            if self._normal_geometry:
                self.setGeometry(self._normal_geometry)
            self.outer.setContentsMargins(18, 18, 18, 18)
            self._maximized = False
            self.root.setProperty("maximized", "false")
            self.size_grip.show()
        theme.set_prop(self.root, "maximized", "true" if self._maximized else "false")
        self.setProperty("customMaximized", self._maximized)
        self.titlebar.set_maximized_icon(self._maximized)
        self._position_resize_handles()
        if self.overlay.isVisible():
            self.overlay.setGeometry(self.rect())

    # ------------------------------------------------------------------ music callbacks
    def _on_track_changed(self, title: str, subtitle: str, kind: str, playing: bool) -> None:
        self.stage.set_track(title, subtitle, playing)
        self._update_tray_status()

    def _on_music_loading(self, loading: bool, text: str) -> None:
        if loading:
            self.stage.set_track("正在获取乐曲…", text, False)

    def _on_music_error(self, message: str) -> None:
        self.sounds.error()
        self.stage.set_track("乐音暂时停下", "点开「乐音」看看发生了什么", False)

    # ------------------------------------------------------------------ journal
    def _write_note(self, date_key: str | None = None, quote: dict | None = None) -> Path | None:
        key = date_key or datetime.now().date().isoformat()
        try:
            quote = quote or content.daily_quote(key)
            return self.store.write_daily_note(key, quote=quote)
        except Exception:
            return None

    def _write_note_for_summary(self, summary: dict) -> None:
        for date_key in summary.get("dates", []) or [datetime.now().date().isoformat()]:
            self._write_note(date_key)

    # ------------------------------------------------------------------ tray / lifecycle
    def _setup_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        self.tray_menu: QMenu | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip(self.windowTitle())
        menu = QMenu()
        show_action = QAction("显示 Black", menu)
        show_action.triggered.connect(self._show_from_tray)
        menu.addAction(show_action)
        journal_action = QAction("预览今日手札", menu)
        journal_action.triggered.connect(self._tray_journal)
        menu.addAction(journal_action)
        self.tray_pause_action = QAction("暂停当前计时", menu)
        self.tray_pause_action.triggered.connect(self._tray_pause)
        menu.addAction(self.tray_pause_action)
        menu.addSeparator()
        # Music transport + play modes live in a small player widget instead of
        # a pile of menu rows, so the tray menu stays short.
        self.tray_player = TrayPlayer()
        self.tray_player.play_toggled.connect(self._tray_toggle_music)
        self.tray_player.previous_clicked.connect(self._tray_prev_music)
        self.tray_player.next_clicked.connect(self._tray_next_music)
        self.tray_player.mode_selected.connect(self._tray_set_music_mode)
        player_action = QWidgetAction(menu)
        player_action.setDefaultWidget(self.tray_player)
        menu.addAction(player_action)
        self.tray_music_open = QAction("打开乐音页", menu)
        self.tray_music_open.triggered.connect(self._tray_open_music)
        menu.addAction(self.tray_music_open)
        menu.addSeparator()
        quit_action = QAction("退出 Black", menu)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray_menu = menu
        menu.aboutToShow.connect(self._update_tray_status)
        self.tray.show()
        self._update_tray_status()

    def _tray_prev_music(self) -> None:
        self.music_page.previous_track()
        self._update_tray_status()

    def _tray_next_music(self) -> None:
        self.music_page.next_track()
        self._update_tray_status()

    def _tray_set_music_mode(self, mode: str) -> None:
        self.music_page.set_play_mode(mode)
        self._update_tray_status()

    def _tray_toggle_music(self) -> None:
        self.music_page.toggle_playback()
        self._update_tray_status()

    def _tray_open_music(self) -> None:
        self._show_from_tray()
        self._goto_page(2)

    def _update_tray_status(self) -> None:
        if not self.tray:
            return
        running = self.store.active_subjects()
        playing = self.music_engine.is_playing()
        current = self.music_engine.current_playable()
        title = current.title if current else ""
        tips = []
        if len(running) == 1:
            tips.append(f"正在修习「{running[0]['name']}」")
        elif running:
            tips.append("正在修习" + "」「".join(sub["name"] for sub in running[:2]) + (
                f"」等 {len(running)} 项" if len(running) > 2 else "」"
            ))
        if playing and title:
            tips.append(f"正在播放「{title}」")
        self.tray.setToolTip("Black · " + (" · ".join(tips) if tips else "在书桌边等你"))
        self.tray_pause_action.setEnabled(bool(running))
        if not running:
            self.tray_pause_action.setText("当前没有计时")
        elif len(running) == 1:
            self.tray_pause_action.setText("暂停当前计时")
        else:
            self.tray_pause_action.setText(f"暂停全部计时（{len(running)} 项）")
        if hasattr(self, "tray_player"):
            self.tray_player.refresh(title, playing, self.music_engine.play_mode)

    def _tray_pause(self) -> None:
        if self.store.actives():
            count = len(self.store.actives())
            self.timer.pause_all()
            if self.tray:
                text = "计时已暂停，今天的进度已经记下。" if count == 1 else f"{count} 项计时都已暂停，进度已经记下。"
                self.tray.showMessage("Black", text, QSystemTrayIcon.Information, 2600)

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self._position_resize_handles()

    def _tray_journal(self) -> None:
        self._show_from_tray()
        self._open_journal()

    def _quit(self) -> None:
        self._shutdown()

    def _about_to_quit(self) -> None:
        if self._shutting_down:
            return
        try:
            if self.store.actives():
                self.timer.shutdown()
            self._write_note()
            self.store.save()
        except Exception:
            pass

    def _shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        try:
            if hasattr(self, "_whisper_timer"):
                self._whisper_timer.stop()
            self.timer.shutdown()
            self._write_note()
            self.store.save()
        except Exception:
            pass
        try:
            self._whisper_popup.close()
        except Exception:
            pass
        try:
            self.voice_player.shutdown()
        except Exception:
            pass
        try:
            self.music_page.shutdown()
        except Exception:
            pass
        try:
            self.music_engine.shutdown()
        except Exception:
            pass
        try:
            self.chat_page.shutdown()
        except Exception:
            pass
        if self.tray:
            self.tray.hide()
        QApplication.instance().quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._shutting_down:
            event.accept()
            return
        close_to_tray = bool(self.store.settings.get("close_to_tray", True))
        if close_to_tray and self.tray and self.tray.isVisible():
            self.hide()
            event.ignore()
            if self.store.actives():
                running = len(self.store.actives())
                text = (
                    "我还在替你计时。双击托盘里的应用图标，就能把我叫回来。"
                    if running == 1
                    else f"我还在替你计时（{running} 项同时进行）。双击托盘里的应用图标，就能把我叫回来。"
                )
                self.tray.showMessage(
                    "Black",
                    text,
                    QSystemTrayIcon.Information,
                    3200,
                )
            else:
                self.tray.showMessage(
                    "Black",
                    "我先躲在托盘里。双击应用图标，随时回来。",
                    QSystemTrayIcon.Information,
                    2600,
                )
            return
        self._shutdown()
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # A single resize (maximise, restore, compact switch) is painted live;
        # only a burst of them means the user is dragging an edge, and then the
        # window content is replaced by a stretched snapshot for the gesture.
        now = time.monotonic()
        burst = [stamp for stamp in getattr(self, "_resize_burst", []) if now - stamp < 0.4]
        burst.append(now)
        self._resize_burst = burst
        # Ignore bursts right after a gesture: the responsive layout can resize
        # the window itself and must not start a freeze/unfreeze loop.
        quiet_since = now - getattr(self, "_gesture_ended", 0.0)
        if self._in_size_move or (len(burst) >= 3 and quiet_since > 0.4):
            self._begin_interactive_resize()
        self._schedule_resize_work()

    @staticmethod
    def _left_button_down() -> bool:
        """True while the user physically holds the left mouse button.

        WM_ENTERSIZEMOVE/WM_EXITSIZEMOVE is the documented signal for a native
        sizing loop, but it is not always delivered to a frameless Qt window.
        The button state lets us keep the snapshot up for the whole drag.
        """
        try:
            return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        except Exception:
            return False

    def _schedule_resize_work(self) -> None:
        if not hasattr(self, "_resize_timer"):
            self._resize_timer = QTimer(self)
            self._resize_timer.setSingleShot(True)
            self._resize_timer.timeout.connect(self._after_resize)
        self._resize_timer.start(150)

    def _after_resize(self) -> None:
        # Two consecutive quiet periods (~300ms without a resize event) mean the
        # gesture is over; a held button extends it further.
        if self._in_size_move and (self._left_button_down() or self._quiet_passes < 1):
            self._quiet_passes = getattr(self, "_quiet_passes", 0) + 1
            self._schedule_resize_work()
            return
        self._quiet_passes = 0
        self._resize_burst = []
        self._finish_interactive_resize_state()
        if hasattr(self, "size_grip") and not self._maximized:
            grip_pos = QPoint(self.width() - 22, self.height() - 22)
            if self.size_grip.pos() != grip_pos:
                self.size_grip.move(grip_pos)
            self.size_grip.raise_()
        self._position_resize_handles()
        if hasattr(self, "overlay") and self.overlay.isVisible():
            self.overlay.setGeometry(self.rect())
        self._apply_compact_mode()

    def _begin_interactive_resize(self) -> None:
        """Freeze the visible UI into a snapshot that just stretches while dragging.

        Repainting the whole window on every resize step costs ~20ms at full
        size, which tears while the user drags.  Swapping the real widgets for
        one scaled screenshot keeps the appearance identical (no white flash
        from a "cheap" style) and needs a single blit per frame.
        """
        if self._in_size_move:
            snap = getattr(self, "_resize_snapshot", None)
            if snap is not None:
                snap.setGeometry(self.root.rect())
            return
        if not hasattr(self, "root") or not self.root.isVisible():
            return
        self._in_size_move = True
        if hasattr(self, "_resize_timer"):
            self._resize_timer.stop()
        if hasattr(self, "stage"):
            self.stage.pause_animation()
        album = getattr(getattr(self, "music_page", None), "album", None)
        if album is not None:
            album.pause_animation()
        pix = self.root.grab()
        self._resize_fallback = pix.isNull()
        if self._resize_fallback:
            # Could not grab (e.g. not yet painted): fall back to the cheap
            # paint path instead of leaving the drag unprotected.
            render_mode.set_fast(True)
            self.study_page.set_fast_paint(True)
        else:
            self._frozen_children = [
                child
                for child in self.root.findChildren(QWidget, "", Qt.FindDirectChildrenOnly)
                if child.isVisible()
            ]
            for child in self._frozen_children:
                child.setUpdatesEnabled(False)
            self._resize_snapshot = QLabel(self.root)
            self._resize_snapshot.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self._resize_snapshot.setPixmap(pix)
            self._resize_snapshot.setScaledContents(True)
            self._resize_snapshot.setGeometry(self.root.rect())
            self._resize_snapshot.show()
            self._resize_snapshot.raise_()
        # Safety net: a lost release must not leave the UI frozen.
        if not hasattr(self, "_size_move_watchdog"):
            self._size_move_watchdog = QTimer(self)
            self._size_move_watchdog.setSingleShot(True)
            self._size_move_watchdog.timeout.connect(self._end_interactive_resize)
        self._size_move_watchdog.start(15000)

    def _finish_interactive_resize_state(self) -> None:
        if not self._in_size_move:
            return
        self._in_size_move = False
        self._gesture_ended = time.monotonic()
        self._resize_burst = []
        if hasattr(self, "_size_move_watchdog"):
            self._size_move_watchdog.stop()
        snap = getattr(self, "_resize_snapshot", None)
        self._resize_snapshot = None
        if snap is not None:
            snap.hide()
            snap.deleteLater()
        for child in getattr(self, "_frozen_children", []):
            try:
                child.setUpdatesEnabled(True)
            except RuntimeError:
                pass
        self._frozen_children = []
        if getattr(self, "_resize_fallback", False):
            render_mode.set_fast(False)
            if hasattr(self, "study_page"):
                self.study_page.set_fast_paint(False)
            self._resize_fallback = False
        if hasattr(self, "stage"):
            self.stage.resume_animation()
        album = getattr(getattr(self, "music_page", None), "album", None)
        if album is not None:
            album.resume_animation()
        self.root.update()

    def _end_interactive_resize(self) -> None:
        if not self._in_size_move:
            return
        self._finish_interactive_resize_state()
        self._schedule_resize_work()

    def _schedule_compact(self) -> None:
        # Kept as the public name for "recheck the responsive layout".
        self._schedule_resize_work()

    def nativeEvent(self, event_type, message):  # noqa: N802
        """Let Windows perform hit-testing on the frameless edges.

        Child ``_ResizeHandle`` widgets are a useful fallback, but on Windows
        they can sit outside the visible rounded card and never receive hover
        events.  Returning HTLEFT/HTTOP... from WM_NCHITTEST gives the native
        resize cursor and drag behaviour at the real window border.

        The hit point is taken from ``QCursor.pos()`` on purpose: Qt widget
        geometry is in logical pixels while WM_NCHITTEST carries physical
        pixels, so decoding lParam directly made every point look shifted
        towards the right/bottom edge on scaled displays (the whole window
        turned into a resize border).  QCursor already speaks Qt coordinates.
        """
        if event_type == b"windows_generic_MSG":
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == 0x0231:  # WM_ENTERSIZEMOVE
                    self._begin_interactive_resize()
                elif msg.message == 0x0232:  # WM_EXITSIZEMOVE
                    self._end_interactive_resize()
                elif msg.message == 0x0084 and not self._maximized:  # WM_NCHITTEST
                    local = self.mapFromGlobal(QCursor.pos())
                    w, h = self.width(), self.height()
                    if not (-2 <= local.x() <= w + 2 and -2 <= local.y() <= h + 2):
                        return super().nativeEvent(event_type, message)
                    # The visible card edge is inset 18px; a 30px native hit
                    # zone reaches it while still sparing the page content.
                    border = 30
                    left = local.x() <= border
                    right = local.x() >= w - border
                    top = local.y() <= border
                    bottom = local.y() >= h - border
                    if left and top:
                        return True, 13  # HTTOPLEFT
                    if right and top:
                        return True, 14  # HTTOPRIGHT
                    if left and bottom:
                        return True, 16  # HTBOTTOMLEFT
                    if right and bottom:
                        return True, 17  # HTBOTTOMRIGHT
                    if left:
                        return True, 10  # HTLEFT
                    if right:
                        return True, 11  # HTRIGHT
                    if top:
                        return True, 12  # HTTOP
                    if bottom:
                        return True, 15  # HTBOTTOM
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if hasattr(self, "stage"):
            self.stage.resume_animation()
            self._had_active = bool(self.store.actives())
            self._update_clock()
            self._refresh_stats()
        if hasattr(self, "overlay") and self.overlay.isVisible():
            self.overlay.setGeometry(self.rect())
        QTimer.singleShot(0, self._position_resize_handles)
        QTimer.singleShot(0, self._apply_compact_mode)

    def hideEvent(self, event) -> None:
        if hasattr(self, "stage"):
            self.stage.pause_animation()
        super().hideEvent(event)
