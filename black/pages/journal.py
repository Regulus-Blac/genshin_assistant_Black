from __future__ import annotations

from datetime import date, datetime

import markdown as md_lib
from PyQt5.QtCore import QUrl, Qt, pyqtSignal, QDate, QTime
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QFrame, QTabWidget, QDateEdit, QTimeEdit, QLineEdit, QPlainTextEdit, QComboBox, QMessageBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ..dialogs import GenshinDialog, ConfirmDialog


class JournalPage(QWidget):
    data_changed = pyqtSignal()

    def __init__(self, store, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.current_key: str = date.today().isoformat()
        self._build()
        self.refresh(select_today=True)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 2, 0)
        root.setSpacing(0)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title = QLabel("手札")
        title.setStyleSheet(
            f"font-family: '{theme.SERIF}'; font-size: 26px; font-weight: 600; color: {theme.TEXT}; letter-spacing: 2px;"
        )
        sub = QLabel("修习自动汇总，日记单独保存。选择日期安排一天。")
        sub.setStyleSheet(f"font-size: 10px; color: {theme.MUTED};")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box)
        header.addStretch(1)
        self.refresh_btn = QPushButton("回到今天")
        self.refresh_btn.setObjectName("Ghost")
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.setFixedHeight(30)
        self.refresh_btn.clicked.connect(lambda: self.refresh(select_today=True, write_today=True))
        header.addWidget(self.refresh_btn, 0, Qt.AlignBottom)
        self.folder_btn = QPushButton("打开文件夹")
        self.folder_btn.setObjectName("Ghost")
        self.folder_btn.setCursor(Qt.PointingHandCursor)
        self.folder_btn.setFixedHeight(30)
        self.folder_btn.clicked.connect(self._open_folder)
        header.addWidget(self.folder_btn, 0, Qt.AlignBottom)
        root.addLayout(header)
        root.addSpacing(13)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(12)

        left = QFrame()
        left.setObjectName("GlassCard")
        left.setStyleSheet(
            "QFrame#GlassCard { background: rgba(20,31,45,190); border: 1px solid rgba(217,188,125,30); border-radius: 13px; }"
        )
        ll = QVBoxLayout(left)
        ll.setContentsMargins(11, 12, 11, 11)
        ll.setSpacing(6)
        rail_title = QLabel("页 面")
        rail_title.setStyleSheet(f"font-size: 9px; color: {theme.FAINT}; letter-spacing: 2px;")
        ll.addWidget(rail_title)
        self.list = QListWidget()
        self.list.setSpacing(1)
        self.list.itemSelectionChanged.connect(self._on_select)
        ll.addWidget(self.list, 1)
        self.calendar = QDateEdit(QDate.currentDate())
        self.calendar.setDisplayFormat("yyyy-MM-dd")
        self.calendar.setCalendarPopup(True)
        self.calendar.dateChanged.connect(self._date_changed)
        ll.insertWidget(1, self.calendar)
        split.addWidget(left)

        right = QFrame()
        right.setObjectName("PreviewCard")
        right.setStyleSheet(
            "QFrame#PreviewCard { background: rgba(18,28,40,175); border: 1px solid rgba(217,188,125,30); border-radius: 13px; }"
        )
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 14, 10)
        rl.setSpacing(6)
        self.tabs = QTabWidget()
        rl.addWidget(self.tabs)
        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(True)
        self.preview.setFrameShape(QFrame.NoFrame)
        self.preview.setStyleSheet("QTextBrowser { background: transparent; border: none; }")
        self.preview.document().setDocumentMargin(16)
        self.tabs.addTab(self.preview, "修习概览")
        self.schedule = QListWidget()
        self.schedule.setWordWrap(True)
        self.schedule.itemDoubleClicked.connect(lambda _: self._plan(True))
        self.tabs.addTab(self.schedule, "每日计划")
        self.diary = QPlainTextEdit()
        self.diary.setReadOnly(True)
        self.diary.setPlaceholderText("这一天还没有日记。点击下方「写日记」，留下一点想记住的事。")
        self.tabs.addTab(self.diary, "日记")
        self.actions = QHBoxLayout()
        rl.addLayout(self.actions)
        self.buttons = []
        for label, fn, tab in [
            ("打开记录", self._open_current, 0), ("新增日程", lambda: self._plan(False), 1),
            ("编辑", lambda: self._plan(True), 1), ("完成 / 撤销", self._toggle, 1),
            ("删除", self._remove, 1), ("写日记", self._write_diary, 2)
        ]:
            button = QPushButton(label)
            button.setObjectName("Primary" if label in ("新增日程", "写日记") else "Ghost")
            button.clicked.connect(fn)
            self.actions.addWidget(button)
            self.buttons.append((button, tab))
        self.actions.addStretch()
        self.tabs.currentChanged.connect(self._actions)
        self._actions()
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([180, 650])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def refresh(self, *, select_today: bool = False, write_today: bool = True) -> None:
        today = date.today().isoformat()
        if write_today:
            try:
                self.store.write_daily_note(today)
            except Exception:
                pass
        self._reload_list(today)
        if select_today:
            self.current_key = today
        self._select_key(self.current_key)
        self._render(self.current_key)

    def _reload_list(self, today: str) -> None:
        self._dates = self.store.journal_dates()
        self.list.blockSignals(True)
        self.list.clear()
        for key in self._dates:
            d = datetime.strptime(key, "%Y-%m-%d")
            weekday = "一二三四五六日"[d.weekday()]
            label = f"{d.month:02d} 月 {d.day:02d} 日   ·   周{weekday}"
            if key == today:
                label = f"今 天   ·   {d.month:02d}.{d.day:02d}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, key)
            item.setToolTip(key)
            self.list.addItem(item)
        self.list.blockSignals(False)

    def _select_key(self, key: str) -> None:
        self.list.blockSignals(True)
        self.list.clearSelection()
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.data(Qt.UserRole) == key:
                self.list.setCurrentItem(item)
                break
        self.list.blockSignals(False)

    def _on_select(self) -> None:
        item = self.list.currentItem()
        if not item:
            return
        key = item.data(Qt.UserRole)
        if key:
            self.current_key = key
            self._render(key)

    def _date_changed(self, day):
        self.current_key = day.toString(Qt.ISODate)
        self._select_key(self.current_key)
        self._render(self.current_key)

    def _actions(self):
        for button, tab in self.buttons:
            button.setVisible(tab == self.tabs.currentIndex())

    def _write_diary(self):
        dlg = GenshinDialog(self, "写日记", self.current_key, width=540)
        edit = QPlainTextEdit(self.diary.toPlainText())
        edit.setMinimumHeight(190)
        dlg.body.addWidget(edit)
        dlg.add_button("取消").clicked.connect(dlg.reject)
        def save():
            try:
                self.store.save_diary(self.current_key, edit.toPlainText())
            except OSError as exc:
                QMessageBox.warning(dlg, "保存失败", str(exc))
                return
            dlg.accept()
        dlg.add_button("保存日记", primary=True).clicked.connect(save)
        if dlg.exec_():
            self.refresh(write_today=False)
        dlg.deleteLater()

    def _selected(self):
        idx = self.schedule.currentRow()
        return self.rows[idx] if 0 <= idx < len(self.rows) else None

    def _plan(self, editing):
        old = self._selected() if editing else None
        if editing and not old:
            return
        dlg = GenshinDialog(self, "编辑日程" if old else "新增日程", "运行期间可收到提醒，收起到托盘也有效。")
        text = QLineEdit(old["title"] if old else "")
        text.setMaxLength(120)
        day = QDateEdit(self.calendar.date())
        day.setCalendarPopup(True)
        day.setDisplayFormat("yyyy-MM-dd")
        at = QTimeEdit(QTime.fromString(old["time"], "HH:mm") if old else QTime(9, 0))
        at.setDisplayFormat("HH:mm")
        lead = QComboBox()
        for minutes in (0, 5, 10, 15, 30, 60, -1):
            lead.addItem({0: "准时提醒", -1: "不提醒"}.get(minutes, f"提前 {minutes} 分钟"), minutes)
        if old:
            lead.setCurrentIndex(lead.findData(old["lead"]))
        for label, widget in [("事项", text), ("日期", day), ("时间", at), ("提醒", lead)]:
            dlg.add_field(label, widget)
        dlg.add_button("取消").clicked.connect(dlg.reject)
        ok = dlg.add_button("保存", primary=True)
        ok.setEnabled(bool(text.text().strip()))
        text.textChanged.connect(lambda value: ok.setEnabled(bool(value.strip())))
        ok.clicked.connect(dlg.accept)
        if dlg.exec_():
            key = day.date().toString(Qt.ISODate)
            self.store.save_plan(key, text.text(), at.time().toString("HH:mm"), lead.currentData(),
                                 (self.current_key, old) if old else None)
            self.current_key = key
            self.refresh(write_today=False)
        dlg.deleteLater()

    def _toggle(self):
        plan = self._selected()
        if plan:
            plan["done"] = not plan["done"]
            self.store.save()
            self._render(self.current_key)

    def _remove(self):
        plan = self._selected()
        if plan and ConfirmDialog.ask(self, "删除日程", plan["title"], "删除", danger=True):
            self.store.delete_plan(self.current_key, plan)
            self.refresh(write_today=False)

    def _render(self, key: str) -> None:
        self.calendar.blockSignals(True)
        self.calendar.setDate(QDate.fromString(key, Qt.ISODate))
        self.calendar.blockSignals(False)
        self.diary.setPlainText(self.store.diary_text(key))
        self.rows = self.store.plans(key)
        old_index = self.schedule.currentRow()
        self.schedule.clear()
        for plan in self.rows:
            lead = plan["lead"]
            status = "已完成" if plan["done"] else {0: "准时提醒", -1: "不提醒"}.get(lead, f"提前 {lead} 分钟")
            self.schedule.addItem(f"{plan['time']}   ·   {status}\n{plan['title']}")
        if not self.rows:
            self.schedule.addItem("暂无计划，点击「新增日程」安排这一天。")
        self.schedule.setCurrentRow(max(0, min(old_index, len(self.rows)-1)))
        for button, _ in self.buttons[2:5]:
            button.setEnabled(bool(self.rows))
        self.buttons[0][0].setEnabled(self.store.journal_path(key).exists())
        self.current_key = key
        try:
            text = self.store.journal_text(key)
        except Exception as e:
            text = f"# 读取失败\n\n{e}"
        try:
            body = md_lib.markdown(
                text,
                extensions=["tables", "fenced_code", "nl2br", "sane_lists"],
                output_format="html5",
            )
        except Exception:
            body = f"<pre>{text}</pre>"
        if theme.is_light():
            body_css = f"""
            body {{ color: #2f261b; font-family: 'Noto Sans SC'; font-size: 12.5px; line-height: 1.75; }}
            h1 {{ font-family: 'Noto Serif SC'; color: #7f5d28; font-size: 22px; margin: 2px 0 12px 0; padding-bottom: 8px; border-bottom: 1px solid #d9cbb5; }}
            h2 {{ font-family: 'Noto Serif SC'; color: {theme.GOLD_SOFT}; font-size: 16px; margin: 20px 0 6px 0; }}
            h3 {{ font-family: 'Noto Serif SC'; color: #5f4b31; font-size: 13.5px; margin: 14px 0 4px 0; }}
            p {{ margin: 5px 0; }}
            blockquote {{ color: #6b583c; background: #f4ecde; border-left: 3px solid {theme.GOLD}; margin: 10px 0; padding: 8px 12px; }}
            strong {{ color: {theme.GOLD_SOFT}; }}
            em {{ color: {theme.MUTED}; }}
            table {{ border-collapse: collapse; width: 100%; margin: 8px 0 10px 0; }}
            th {{ background: #efe3d0; color: #4a3d2b; padding: 6px 7px; border: 1px solid #d9cbb5; font-weight: 600; text-align: left; }}
            td {{ padding: 5px 7px; border: 1px solid #e0d4c0; color: #5a4d3b; }}
            tr:nth-child(even) td {{ background: #f8f1e4; }}
            code {{ color: #8a5f24; background: #f0e5d3; }}
            hr {{ border: none; border-top: 1px solid #ddd0ba; margin: 18px 0; }}
            ul, ol {{ margin: 5px 0 5px 18px; }}
            li {{ margin: 2px 0; }}
            a {{ color: {theme.GOLD_SOFT}; }}
            """
        else:
            body_css = """
            body { color: #e9e1d2; font-family: 'Noto Sans SC'; font-size: 12.5px; line-height: 1.75; }
            h1 { font-family: 'Noto Serif SC'; color: #f3ddaa; font-size: 22px; margin: 2px 0 12px 0; padding-bottom: 8px; border-bottom: 1px solid #4b432f; }
            h2 { font-family: 'Noto Serif SC'; color: #d9bc7d; font-size: 16px; margin: 20px 0 6px 0; }
            h3 { font-family: 'Noto Serif SC'; color: #cbbd9d; font-size: 13.5px; margin: 14px 0 4px 0; }
            p { margin: 5px 0; }
            blockquote { color: #d5c5a3; background: #182331; border-left: 3px solid #a98e5c; margin: 10px 0; padding: 8px 12px; }
            strong { color: #f3ddaa; }
            em { color: #a89d8b; }
            table { border-collapse: collapse; width: 100%; margin: 8px 0 10px 0; }
            th { background: #1b2838; color: #e6d6b4; padding: 6px 7px; border: 1px solid #39404a; font-weight: 600; text-align: left; }
            td { padding: 5px 7px; border: 1px solid #303b47; color: #d9d1c2; }
            tr:nth-child(even) td { background: #141f2b; }
            code { color: #e5c98e; background: #17212c; }
            hr { border: none; border-top: 1px solid #3a403d; margin: 18px 0; }
            ul, ol { margin: 5px 0 5px 18px; }
            li { margin: 2px 0; }
            a { color: #d9bc7d; }
            """
        html = f"""
        <html><head><style>
        {body_css}
        </style></head><body>{body}</body></html>
        """
        self.preview.setHtml(html)
        self.preview.verticalScrollBar().setValue(0)

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.journal_dir)))

    def _open_current(self) -> None:
        path = self.store.journal_path(self.current_key)
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def show_today(self) -> None:
        self.tabs.setCurrentIndex(0)
        self.refresh(select_today=True, write_today=True)
