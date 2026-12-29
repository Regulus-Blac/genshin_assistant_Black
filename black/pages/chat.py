from __future__ import annotations

from datetime import datetime

from PyQt5.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtWidgets import (
    QFrame, QComboBox, QMenu,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import ai, styles, theme
from ..dialogs import ConfirmDialog, GenshinDialog, InputDialog
from ..characters import all_characters, get_character, companion
from ..widgets import Avatar

_ORPHAN_WORKERS: list[ai.ChatWorker | ai.WebChatWorker] = []


class ChatInput(QPlainTextEdit):
    send_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText("和同行者说点什么…   Enter 发送，Shift+Enter 换行")
        self.setFixedHeight(62)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setStyleSheet(
            "QPlainTextEdit { background: rgba(8,14,21,185); border: 1px solid rgba(217,188,125,38); "
            "border-radius: 10px; padding: 9px 10px; font-size: 12px; color: #eee7da; } "
            "QPlainTextEdit:focus { border-color: rgba(217,188,125,120); }"
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            self.send_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ChatBubble(QWidget):
    def __init__(
        self,
        role: str,
        text: str,
        *,
        time_text: str = "",
        persona: dict,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        assistant = role == "assistant"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(8)
        if not assistant:
            lay.addStretch(1)
        else:
            avatar = Avatar(str(persona["path"]), 32)
            lay.addWidget(avatar, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        who = QLabel(persona["speaker"] if assistant else "你")
        who.setStyleSheet(
            f"font-family: '{theme.SERIF}'; font-size: 9px; color: {theme.GOLD_SOFT if assistant else theme.FAINT};"
        )
        who.setAlignment(Qt.AlignLeft if assistant else Qt.AlignRight)
        col.addWidget(who)
        bubble = QLabel(text)
        bubble.setTextFormat(Qt.PlainText)
        bubble.setWordWrap(True)
        bubble.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bubble.setMaximumWidth(520)
        bubble.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        if assistant:
            bg = "rgba(24, 38, 53, 230)"
            border = "rgba(217, 188, 125, 36)"
            color = theme.TEXT
            radius = "4px 12px 12px 12px"
        else:
            bg = "rgba(33, 60, 64, 215)"
            border = "rgba(114, 207, 212, 45)"
            color = "#e9f2ee"
            radius = "12px 4px 12px 12px"
        bubble.setStyleSheet(
            f"QLabel {{ background: {bg}; border: 1px solid {border}; border-radius: {radius}; "
            f"padding: 8px 11px; color: {color}; font-size: 12px; line-height: 150%; }}"
        )
        bubble.setMinimumWidth(min(320, bubble.fontMetrics().horizontalAdvance(text[:80]) + 28))
        col.addWidget(bubble, 0, Qt.AlignLeft if assistant else Qt.AlignRight)
        if time_text:
            stamp = QLabel(time_text)
            stamp.setStyleSheet(f"font-size: 8px; color: {theme.FAINT};")
            stamp.setAlignment(Qt.AlignLeft if assistant else Qt.AlignRight)
            col.addWidget(stamp)
        lay.addLayout(col, 0)
        if assistant:
            lay.addStretch(1)


class TypingBubble(QWidget):
    def __init__(self, persona, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(8)
        lay.addWidget(Avatar(str(persona["path"]), 32), 0, Qt.AlignTop)
        self.caption = persona["speaker"] + " 正在想"
        self.label = QLabel(self.caption)
        self.label.setStyleSheet(
            "background: rgba(24,38,53,220); border: 1px solid rgba(217,188,125,32); "
            "border-radius: 4px 12px 12px 12px; padding: 8px 12px; color: #a89d8b; font-size: 11px;"
        )
        lay.addWidget(self.label, 0, Qt.AlignTop)
        lay.addStretch(1)
        self._dots = 0
        self._timer = QTimer(self)
        self._timer.setInterval(420)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._dots = (self._dots + 1) % 4
        self.label.setText(self.caption + "·" * self._dots)


class ChatPage(QWidget):
    open_settings_requested = pyqtSignal()

    def __init__(self, store, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self._worker: ai.ChatWorker | ai.WebChatWorker | None = None
        self._typing: TypingBubble | None = None
        self._busy = False
        self._build()
        self._render_history()
        self.refresh_status()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 2, 0)
        root.setSpacing(0)
        header = QHBoxLayout()
        header.setSpacing(10)
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title = QLabel("交谈")
        title.setStyleSheet(
            f"font-family: '{theme.SERIF}'; font-size: 26px; font-weight: 600; color: {theme.TEXT}; letter-spacing: 2px;"
        )
        sub = QLabel(styles.current["chat"])
        sub.setStyleSheet(f"font-size: 10px; color: {theme.MUTED};")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box)
        header.addStretch(1)
        self.status = QLabel("离线陪伴")
        self.status.setStyleSheet(
            f"font-size: 9px; color: {theme.GOLD_SOFT}; background: rgba(217,188,125,12); "
            "border: 1px solid rgba(217,188,125,35); border-radius: 8px; padding: 3px 8px;"
        )
        self.search_policy = QComboBox()
        for label, key in (("自动搜索", "auto"), ("总是搜索", "always"), ("关闭搜索", "off")):
            self.search_policy.addItem(label, key)
        self.search_policy.setCurrentIndex(max(0, self.search_policy.findData(self.store.settings.get("chat_search", "auto"))))
        self.search_policy.setToolTip("网页版可按需请求联网。问今晚英超时还会向 ESPN 查询公开赛程，仅发送日期。")
        self.search_policy.activated.connect(
            lambda i: self.store.update_settings(chat_search=self.search_policy.itemData(i)))
        header.addWidget(self.search_policy, 0, Qt.AlignBottom)
        header.addWidget(self.status, 0, Qt.AlignBottom)
        config_btn = QPushButton("接口设置")
        config_btn.setObjectName("TextButton")
        config_btn.setCursor(Qt.PointingHandCursor)
        config_btn.setStyleSheet(f"font-size: 10px; color: {theme.GOLD_SOFT};")
        config_btn.clicked.connect(self.open_settings_requested)
        header.addWidget(config_btn, 0, Qt.AlignBottom)
        self.manage_btn = QPushButton("管理对话")
        self.manage_btn.setObjectName("TextButton")
        self.manage_btn.setCursor(Qt.PointingHandCursor)
        menu = QMenu(self.manage_btn)
        menu.addAction("重命名对话", self._rename)
        menu.addAction("清空消息", self.clear_chat)
        menu.addSeparator()
        menu.addAction("删除对话", self._delete)
        self.manage_btn.setMenu(menu)
        header.addWidget(self.manage_btn, 0, Qt.AlignBottom)
        root.addLayout(header)
        root.addSpacing(6)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.sessions = QComboBox()
        self.sessions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sessions.setMinimumContentsLength(6)
        self.sessions.activated.connect(self._select)
        controls.addWidget(self.sessions, 1)
        self.create = QPushButton("新对话")
        self.create.setObjectName("Ghost")
        self.create.setMinimumWidth(78)
        self.create.clicked.connect(self._new)
        controls.addWidget(self.create)
        self.mode = QComboBox()
        for label, value in [("离线陪伴", ai.OFFLINE_MODE), ("在线 · 网页版", ai.WEB_MODE), ("在线 · API", ai.API_MODE)]:
            self.mode.addItem(label, value)
        self.mode.activated.connect(self._switch_mode)
        controls.addWidget(self.mode)
        root.addLayout(controls)
        root.addSpacing(6)

        self.banner = QFrame()
        self.banner.setStyleSheet(
            "QFrame { background: rgba(217,188,125,10); border: 1px solid rgba(217,188,125,26); border-radius: 9px; }"
        )
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(10, 6, 8, 6)
        bl.setSpacing(7)
        icon = QLabel()
        icon.setPixmap(theme.icon("info", theme.GOLD_SOFT, 14).pixmap(14, 14))
        bl.addWidget(icon)
        self.banner_text = QLabel("当前为离线陪伴模式。到「接口设置」配置后即可在线交谈。")
        self.banner_text.setStyleSheet(f"font-size: 10px; color: {theme.MUTED};")
        self.banner_text.setWordWrap(True)
        bl.addWidget(self.banner_text, 1)
        banner_btn = QPushButton("去配置")
        banner_btn.setObjectName("TextButton")
        banner_btn.setCursor(Qt.PointingHandCursor)
        banner_btn.setStyleSheet(f"font-size: 10px; color: {theme.GOLD};")
        banner_btn.clicked.connect(self.open_settings_requested)
        bl.addWidget(banner_btn, 0)
        root.addWidget(self.banner)
        root.addSpacing(8)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.chat_host = QWidget()
        self.chat_layout = QVBoxLayout(self.chat_host)
        self.chat_layout.setContentsMargins(4, 4, 8, 4)
        self.chat_layout.setSpacing(3)
        self.chat_layout.addStretch(1)
        self.scroll.setWidget(self.chat_host)
        root.addWidget(self.scroll, 1)

        self.suggest_box = QWidget()
        sug = QHBoxLayout(self.suggest_box)
        sug.setContentsMargins(0, 2, 0, 6)
        sug.setSpacing(6)
        for text in ("帮我拆一下今晚的计划", "我有点学不进去", "离考试还有多久？", "夸夸我"):
            btn = QPushButton(text)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,5); border: 1px solid rgba(217,188,125,30); "
                "border-radius: 10px; padding: 5px 10px; font-size: 9px; color: #a89d8b; } "
                "QPushButton:hover { background: rgba(217,188,125,18); color: #f3ddaa; border-color: rgba(217,188,125,60); }"
            )
            btn.clicked.connect(lambda _=False, t=text: self._send_preset(t))
            sug.addWidget(btn)
        sug.addStretch(1)
        root.addWidget(self.suggest_box)

        input_frame = QFrame()
        input_frame.setStyleSheet("QFrame { background: transparent; border: none; }")
        il = QHBoxLayout(input_frame)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(8)
        self.input = ChatInput()
        self.input.send_requested.connect(self.send)
        il.addWidget(self.input, 1)
        self.send_btn = QToolButton()
        self.send_btn.setObjectName("Play")
        self.send_btn.setFixedSize(46, 46)
        self.send_btn.setIcon(theme.icon("send", "#1c1810", 17))
        self.send_btn.setIconSize(QSize(17, 17))
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setToolTip("发送")
        self.send_btn.clicked.connect(self.send)
        il.addWidget(self.send_btn, 0, Qt.AlignBottom)
        root.addWidget(input_frame)
        hint = QLabel("在线发送近期对话、角色设定、本地时间、修习进度和考试安排")
        hint.setStyleSheet(f"font-size: 8px; color: {theme.FAINT};")
        hint.setAlignment(Qt.AlignRight)
        root.addWidget(hint)

    # ------------------------------------------------------------------
    def _new(self):
        dialog = GenshinDialog(self, "邀请同行者", "选好后，这段对话会一直由这位角色陪伴。", width=410)
        choices = QComboBox()
        from ..personas import PROFILES
        names = [m["name"] for m in all_characters()]
        if "Black" in PROFILES and "Black" not in names:
            names.append("Black")
        choices.addItems(names)
        choices.setCurrentText(get_character(self.store.settings["character"])["name"])
        dialog.body.addWidget(choices)
        card = dialog.add_note("")
        card.setTextFormat(Qt.PlainText)

        def preview(name):
            profile = PROFILES.get(name)
            if not profile:
                card.setText("自定义同行者 · 尚无内置角色档案")
                return
            basic = "  ·  ".join(x for x in (f"生日 {profile.birthday}" if profile.birthday else "",
                                               f"{profile.element}元素" if profile.element else "") if x)
            card.setText("\n".join(x for x in (profile.identity, basic, profile.voice) if x))

        choices.currentTextChanged.connect(preview)
        preview(choices.currentText())
        dialog.add_button("取消").clicked.connect(dialog.reject)
        dialog.add_button("开始交谈", primary=True).clicked.connect(dialog.accept)
        if dialog.exec_():
            self.store.new_chat(choices.currentText())
            self._render_history()
        dialog.deleteLater()

    def _select(self, index):
        self.store.select_chat(index)
        self._render_history()

    def _switch_mode(self, index):
        mode = self.mode.itemData(index)
        if mode == ai.OFFLINE_MODE:
            self.store.update_settings(ai_online=False)
        else:
            self.store.update_settings(ai_online=True, ai_mode=mode)
        self.refresh_status()
        if mode != ai.OFFLINE_MODE and ai.active_mode(self.store.settings) == ai.OFFLINE_MODE:
            self.open_settings_requested.emit()

    def refresh_status(self) -> None:
        settings = self.store.settings
        mode = ai.configured_mode(settings)
        active = ai.active_mode(settings)
        self.search_policy.setVisible(active == ai.WEB_MODE)
        self.mode.setCurrentIndex(self.mode.findData(active))
        if not settings.get("ai_online", True):
            self.status.setText("离线陪伴")
            self.status.setStyleSheet(f"font-size: 9px; color: {theme.GOLD_SOFT};")
            self.banner.hide()
            return
        if mode == ai.WEB_MODE:
            label = "DeepSeek 网页版"
            configured = bool(ai.web_token_of(settings))
        else:
            model = str(settings.get("api_model", "deepseek-flash") or "deepseek-flash")
            label = f"AI 已配置 · {model}"
            configured = bool(str(settings.get("api_key", "") or "").strip())
        if configured:
            self.status.setText(label)
            self.status.setStyleSheet(
                f"font-size: 9px; color: {theme.GREEN}; background: rgba(154,202,132,12); "
                "border: 1px solid rgba(154,202,132,38); border-radius: 8px; padding: 3px 8px;"
            )
            self.banner.setVisible(False)
            return
        self.status.setText("离线陪伴")
        self.status.setStyleSheet(
            f"font-size: 9px; color: {theme.GOLD_SOFT}; background: rgba(217,188,125,12); "
            "border: 1px solid rgba(217,188,125,35); border-radius: 8px; padding: 3px 8px;"
        )
        self.banner.setVisible(True)
        if mode == ai.WEB_MODE:
            self.banner_text.setText(
                "当前为离线陪伴模式。到「接口设置」粘贴 DeepSeek 网页版登录凭证后并保存即可在线交谈。"
            )
        elif str(settings.get("api_base", "") or "").strip():
            self.banner_text.setText(
                f"还没有填写 API Key。到「接口设置」填入后，就可以使用 {model} 自由对话。"
            )
        else:
            self.banner_text.setText("当前为离线陪伴模式。到「接口设置」配置后即可在线交谈。")

    def _render_history(self) -> None:
        self.persona = companion(self.store.chat_speaker)
        self.sessions.clear()
        for i in range(len(self.store.sessions)):
            self.sessions.addItem(self.store.chat_label(i))
        self.sessions.setCurrentIndex(self.store.session_index)
        self.input.setPlaceholderText(f"和{self.store.chat_speaker}说点什么…   Enter 发送，Shift+Enter 换行")
        self.input.clear()
        self.suggest_box.setVisible(not self.store.chat)
        while self.chat_layout.count() > 1:
            item = self.chat_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        messages = self.store.chat[-40:]
        if not messages:
            welcome = ChatBubble(
                "assistant",
                f"我是{self.store.chat_speaker}。今天想先聊聊修习计划，还是坐下来歇一会儿？",
                persona=self.persona,
            )
            self.chat_layout.insertWidget(0, welcome)
        else:
            for i, m in enumerate(messages):
                text = str(m.get("content", ""))
                t = str(m.get("time", ""))
                try:
                    t = datetime.fromisoformat(t).strftime("%H:%M")
                except Exception:
                    t = ""
                bubble = ChatBubble(str(m.get("role", "assistant")), text, persona=self.persona, time_text=t)
                self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        self._scroll_bottom()

    def _add_bubble(self, role: str, text: str) -> None:
        now = datetime.now().strftime("%H:%M")
        bubble = ChatBubble(role, text, persona=self.persona, time_text=now)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        self._scroll_bottom()

    def _scroll_bottom(self) -> None:
        QTimer.singleShot(30, self._scroll_ready)

    def _scroll_ready(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _set_typing(self, value: bool) -> None:
        if value and not self._typing:
            self._typing = TypingBubble(self.persona)
            self.chat_layout.insertWidget(self.chat_layout.count() - 1, self._typing)
            self._scroll_bottom()
        elif not value and self._typing:
            self._typing.setParent(None)
            self._typing.deleteLater()
            self._typing = None

    def _send_preset(self, text: str) -> None:
        self.input.setPlainText(text)
        self.send()

    def send(self) -> None:
        if self._busy:
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        self.input.clear()
        self.suggest_box.setVisible(False)
        self.store.append_chat("user", text)
        self._add_bubble("user", text)
        self._busy = True
        for widget in (self.send_btn, self.sessions, self.create, self.manage_btn, self.mode, self.search_policy):
            widget.setEnabled(False)
        self.sessions.setItemText(self.store.session_index, self.store.chat_label(self.store.session_index))
        settings = self.store.settings
        mode = ai.active_mode(settings)
        if mode == ai.OFFLINE_MODE:
            self._set_typing(True)
            QTimer.singleShot(160, lambda: self._offline_reply(text))
            return
        context = self.store.chat_context()
        if mode == ai.WEB_MODE:
            search = ai.wants_search(text, self.search_policy.currentData())
            self.status.setText("正在请求联网搜索" if search else "DeepSeek 网页版")
            history = self.store.chat[:-1][-10:]
            worker: ai.ChatWorker | ai.WebChatWorker = ai.WebChatWorker(
                ai.web_token_of(settings),
                ai.build_web_prompt(context, history, text, search=search),
                str(settings.get("web_base", "") or ""),
                self, search=search, question=text, auto_search=self.search_policy.currentData() == "auto",
            )
        else:
            messages = [{"role": "system", "content": ai.build_system_prompt(context, text)}]
            for m in self.store.chat[-14:]:
                messages.append({"role": m.get("role", "user"), "content": m.get("content", "")})
            worker = ai.ChatWorker(
                str(settings.get("api_base", "")),
                str(settings.get("api_key", "") or "").strip(),
                str(settings.get("api_model", "deepseek-flash")),
                messages,
                self,
            )
        worker.ok.connect(self._on_ai_ok)
        worker.failed.connect(self._on_ai_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        self._set_typing(True)
        worker.start()

    def _offline_reply(self, text: str) -> None:
        try:
            reply = ai.offline_reply_for(text, self.store.chat_context())
        except Exception:
            reply = "我在。虽然还没接上 AI，但这一会儿我会安静陪着你。"
        self._set_typing(False)
        self.store.append_chat("assistant", reply)
        self._add_bubble("assistant", reply)
        self._finish_busy()

    def _on_ai_ok(self, reply: str) -> None:
        self._set_typing(False)
        schedule = getattr(self._worker, "schedule", "")
        if schedule and "espn.com" not in reply.lower():
            reply += "\n\n" + schedule.strip().splitlines()[-1]
        self.store.append_chat("assistant", reply)
        self._add_bubble("assistant", reply)

    def _on_ai_failed(self, message: str) -> None:
        self._set_typing(False)
        context = self.store.chat_context()
        context["schedule"] = getattr(self._worker, "schedule", "")
        fallback = ai.offline_reply_for(self.store.chat[-1]["content"], context)
        text = f"（{message}以下为本地回复。）\n{fallback}"
        self.store.append_chat("assistant", text)
        self._add_bubble("assistant", text)

    def _on_worker_finished(self) -> None:
        self._finish_busy()

    def _finish_busy(self) -> None:
        self._busy = False
        self.refresh_status()
        for widget in (self.send_btn, self.sessions, self.create, self.manage_btn, self.mode, self.search_policy):
            widget.setEnabled(True)
        if self._worker:
            self._worker.deleteLater()
            self._worker = None
        self.input.setFocus()

    def _rename(self):
        if self._busy:
            return
        index = self.store.session_index
        dialog = InputDialog(self, "重命名对话", "对话名称（最多 40 字，留空恢复自动命名）",
                             self.store.sessions[index].get("title", ""))
        dialog._edit.setMaxLength(40)
        if dialog.exec_():
            self.store.rename_chat(dialog.value())
            self.sessions.setItemText(index, self.store.chat_label(index))
        dialog.deleteLater()

    def _delete(self):
        if self._busy:
            return
        label = self.store.chat_label(self.store.session_index)
        if ConfirmDialog.ask(self.window(), "删除对话",
                             f"删除「{label}」及全部消息？删除后无法恢复，其他对话不受影响。",
                             "删除对话", danger=True):
            self.store.delete_chat()
            self._render_history()

    def clear_chat(self) -> None:
        if self._busy or not self.store.chat:
            return
        if not ConfirmDialog.ask(
            self.window(),
            "清空对话",
            f"要清空和{self.store.chat_speaker}的本地对话记录吗？过去的文字会从这个窗口消失，但学习计时与手札不受影响。",
            "清空",
            danger=True,
        ):
            return
        self.store.clear_chat()
        self._render_history()
        self.suggest_box.setVisible(True)

    def shutdown(self) -> None:
        """Give a running API request a moment to finish before app exit."""
        if self._worker and self._worker.isRunning():
            try:
                self._worker.wait(1400)
            except Exception:
                pass
            if self._worker.isRunning():
                self._worker.setParent(None)
                _ORPHAN_WORKERS.append(self._worker)
                self._worker = None
