"""Browse character assets without blocking the desktop timer.

The dialog is bound to one theme (``key``): every search, download and save
goes to the sources and the storage that theme declares.  Material collected
here never leaks into another theme.
"""
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from PyQt5.QtCore import Qt, QThread, QUrl
from PyQt5.QtGui import QDesktopServices, QImage, QPixmap
from PyQt5.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from . import resources as res
from . import styles
from .dialogs import GenshinDialog
from .theme_library import extra_dir
from .voices import VoicePlayer

log = logging.getLogger(__name__)
NOT_CONFIGURED = "该主题暂未配置自动收录来源，可改用手动收录或把文件放入素材文件夹。"
SOURCE_DOWN = "来源暂时不可用，请稍后重试"
DISK_FULL = "无法保存到本机，请检查磁盘空间或权限"


def explain(exc: Exception) -> str:
    """One readable sentence for whatever a worker thread raised."""
    if isinstance(exc, requests.RequestException):
        return SOURCE_DOWN
    if isinstance(exc, OSError):
        return DISK_FULL
    text = str(exc).strip()
    return text[:200] if text else "读取失败，请检查来源"


class Task(QThread):
    def __init__(self, parent, work):
        super().__init__(parent)
        self.work = work
        self.error = ""
        self.exception = None

    def run(self):
        try:
            self.result = self.work()
        except Exception as exc:
            self.exception = exc
            self.error = explain(exc)


class ResourceDialog(GenshinDialog):
    def __init__(self, parent, name, key=None):
        self._key = key or styles.current["key"]
        pack = styles.packs.get(self._key, styles.current)
        default_pack = self._key == styles.DEFAULT
        super().__init__(parent, "旅行见闻 · 角色资源" if default_pack else f"{pack['name']} · 角色资源",
                         "选择来源和类型，预览后勾选要留在书桌上的资料。", width=780)
        self.worker = None
        self.changed = False
        self.rows = []
        self.player = VoicePlayer(self)
        self.temp = TemporaryDirectory(ignore_cleanup_errors=True)
        self._auto = res.auto_sources(self._key)
        self._catalog_spec = next((s for s in self._auto if s.catalog is not None), None)
        automatic = QHBoxLayout()
        self.load_catalog = QPushButton("自动收录 · 载入角色" if self._catalog_spec else "自动收录 · 选择角色")
        self.load_catalog.setObjectName("Primary")
        self.load_catalog.clicked.connect(self._catalog)
        automatic.addWidget(self.load_catalog)
        self.auto_choice = QComboBox()
        self.auto_choice.addItem("选角色后自动获取立绘、语音和台词")
        self.auto_choice.setEnabled(False)
        self.auto_choice.activated.connect(self._automatic)
        automatic.addWidget(self.auto_choice, 1)
        self.body.addLayout(automatic)
        if not self._auto:
            self.load_catalog.setEnabled(False)
            self.load_catalog.setText("自动收录 · 暂未配置")
            self.add_note(NOT_CONFIGURED)
        elif self._catalog_spec:
            self.add_note("自动优先匹配图鉴祈愿立绘与中文问候、闲聊。也可以在下方手动查找和预览。")
        else:
            self.add_note("选择当前主题的角色，会按本主题声明的来源自动查找立绘与台词。也可以在下方手动查找和预览。")
        self.name = QLineEdit(name)
        self.name.setPlaceholderText("目标角色名，可填写新角色")
        if self._auto and not self._catalog_spec:
            # Theme-specific sources pick from the pack's own characters.
            self._fill_pack_characters()
        self.pronoun = QComboBox()
        self.pronoun.addItems(["新角色称呼", "他", "她"])
        self.source = QComboBox()
        for spec in res.manual_sources(self._key):
            self.source.addItem(spec.label, spec.id)
        self.kind = QComboBox()
        top = QHBoxLayout()
        for widget in (QLabel("收录到"), self.name, self.pronoun, self.source, self.kind):
            top.addWidget(widget)
        self.body.addLayout(top)
        bar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        bar.addWidget(self.query, 1)
        self.find = QPushButton("查找")
        self.find.setObjectName("Primary")
        self.find.clicked.connect(self._find)
        self.query.returnPressed.connect(self._find)
        bar.addWidget(self.find)
        self.body.addLayout(bar)
        main = QHBoxLayout()
        self.items = QListWidget()
        self.items.setMinimumHeight(260)
        self.items.setStyleSheet("""
            QListWidget::indicator {width: 14px; height: 14px; border-radius: 4px;
                border: 1px solid #af9361; background: transparent;}
            QListWidget::indicator:checked {background: #38948d; border: 2px solid #e1c38b;}
        """)
        self.items.currentRowChanged.connect(self._describe)
        main.addWidget(self.items, 3)
        right = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setFixedSize(265, 220)
        self.preview.setObjectName("InnerCard")
        right.addWidget(self.preview)
        self.view = QPushButton("预览选中项")
        self.view.setObjectName("Ghost")
        self.view.clicked.connect(self._preview)
        right.addWidget(self.view)
        main.addLayout(right)
        self.body.addLayout(main)
        self.status = self.add_note("")
        self.status.setTextFormat(Qt.PlainText)
        self.add_note("仅收录有权使用的资料。新角色先导入立绘。语音随附台词会一并加入悄悄话，本地语音以文件名作为台词。"
                      f"收录的内容只属于「{pack['name']}」主题。")
        self.add_button("全选").clicked.connect(lambda: self._check(Qt.Checked))
        self.add_button("清空勾选").clicked.connect(lambda: self._check(Qt.Unchecked))
        self.add_button("打开素材文件夹").clicked.connect(self._open_folder)
        self.footer.addStretch()
        self.add_button("完成").clicked.connect(self.accept)
        self.save_btn = self.add_button("收录勾选项", primary=True)
        self.save_btn.clicked.connect(self._save)
        self.source.currentTextChanged.connect(self._source)
        self.kind.currentTextChanged.connect(self._clear)
        self._source(self.source.currentText())

    # ------------------------------------------------------------ automatic
    def _fill_pack_characters(self):
        """Themes without a catalog pick from their own character list."""
        from .characters import all_characters

        self.auto_choice.clear()
        self.auto_choice.addItem("请选择角色，选中后开始收录")
        for meta in all_characters():
            self.auto_choice.addItem(meta["name"], {"name": meta["name"], "pronoun": meta.get("pronoun", "")})
        self.auto_choice.setEnabled(self.auto_choice.count() > 1)
        self.auto_choice.setCurrentText(self.name.text().strip())

    def _catalog(self):
        if not self._auto:
            self.status.setText(NOT_CONFIGURED)
            return
        if not self._catalog_spec:
            self._fill_pack_characters()
            self.auto_choice.showPopup()
            return

        def ready(entries):
            self.auto_choice.clear()
            self.auto_choice.addItem("请选择角色，选中后开始收录")
            for name in sorted(entries):
                self.auto_choice.addItem(name, entries[name])
            self.auto_choice.setEnabled(True)
            self.auto_choice.setCurrentText(self.name.text().strip())
            self.status.setText(f"已载入 {len(entries)} 位角色。选择角色即可收录，已有资源会跳过。")
            self.auto_choice.showPopup()

        self._run(lambda: self._catalog_spec.catalog(self._key), ready)

    def _automatic(self, index):
        entry = self.auto_choice.itemData(index)
        if not isinstance(entry, dict) or self.worker:
            return
        self._clear()
        self.name.setText(entry["name"])
        self.pronoun.setCurrentIndex(0)

        def collect_all():
            added, errors = 0, []
            for spec in self._auto:
                count, failed = spec.collect(entry, self._key)
                added += count
                errors.extend(failed)
            return added, errors

        def saved(result):
            added, errors = result
            self.changed |= bool(added)
            summary = f"{entry['name']} · 新增 {added} 项，已跳过相同内容。"
            self.status.setText(summary + (errors[0][:100] if errors else ""))
            self.status.setToolTip("\n".join(errors))

        self._run(collect_all, saved)

    # ------------------------------------------------------------ manual
    def _spec(self) -> res.SourceSpec | None:
        return res.registered_sources().get(self.source.currentData())

    def _source(self, _label):
        spec = self._spec()
        self.kind.clear()
        self.kind.addItems(spec.kinds if spec else ())
        self.query.clear()
        self.query.setPlaceholderText(spec.placeholder if spec else "")
        self.query.setReadOnly(self.source.currentData() == "local")
        self.find.setText("选取文件" if self.source.currentData() == "local" else "查找")

    def _clear(self):
        self.player.stop()
        self.rows = []
        self.items.clear()
        self.preview.clear()
        self.preview.setText("选择一项查看详情")
        self.status.setText("可多选，已收录的相同内容会自动跳过。")

    def _run(self, work, callback):
        if self.worker:
            return
        self.status.setText("正在处理，请稍候…")
        self.body_scroll.setEnabled(False)
        self.save_btn.setEnabled(False)
        self.worker = Task(self, work)
        self.callback = callback
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _finished(self):
        worker, self.worker = self.worker, None
        self.body_scroll.setEnabled(True)
        self.save_btn.setEnabled(True)
        worker.deleteLater()
        if worker.error:
            if worker.exception is not None:
                log.warning("角色资源窗口：%s", worker.exception)
            self.status.setText(worker.error)
        else:
            self.callback(worker.result)
        self.callback = None

    def _find(self):
        spec = self._spec()
        kind = self.kind.currentText()
        query = self.query.text().strip() or self.name.text().strip()
        self._clear()
        if spec is None:
            return
        if spec.id == "local":
            filters = {"立绘": "*.png *.jpg *.jpeg *.webp", "文本": "*.txt", "语音": "*.mp3 *.wav *.ogg *.flac *.m4a *.opus"}
            paths, _ = QFileDialog.getOpenFileNames(self, "选择资源", "", f"{kind} ({filters[kind]})")
            if paths:
                self._run(lambda: res.local_files(paths, kind), self._list)
        elif query:
            self._run(lambda: res.search(spec.id, kind, query, self._key), self._list)

    def _list(self, rows):
        self.rows = rows
        for row in rows:
            item = QListWidgetItem(row.title or row.text[:30])
            item.setToolTip(row.source)
            item.setCheckState(Qt.Unchecked)
            self.items.addItem(item)
        self.items.setCurrentRow(0)
        self.status.setText(f"找到 {len(rows)} 项" if rows else "没有找到公开资源，请检查链接或尝试本地文件。")

    def _describe(self, index):
        self.player.stop()
        if 0 <= index < len(self.rows):
            row = self.rows[index]
            self.preview.setText(row.text or row.title)
            self.view.setText({"立绘":"预览立绘", "语音":"试听语音", "文本":"查看全文"}[self.kind.currentText()])
            self.preview.setToolTip(row.text or row.source)

    def _preview(self):
        index = self.items.currentRow()
        if index < 0:
            return
        row = self.rows[index]
        kind = self.kind.currentText()
        if kind == "文本":
            detail = GenshinDialog(self, "台词全文", width=520)
            text = QLabel()
            text.setTextFormat(Qt.PlainText)
            text.setText(row.text)
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            detail.body.addWidget(text)
            detail.add_button("关闭").clicked.connect(detail.accept)
            detail.exec_()
            detail.deleteLater()
            return

        self.player.shutdown()

        def read():
            raw = res.media_bytes(row, preview=True)
            if kind == "立绘":
                img = res.picture(raw, 260)
                return QImage(img.tobytes(), img.width, img.height, QImage.Format_RGBA8888).copy()
            suffix = Path(str(row.media).split("?")[0]).suffix
            path = Path(self.temp.name) / (str(id(row)) + suffix)
            path.write_bytes(raw)
            return path

        def show(value):
            if kind == "立绘":
                self.preview.setPixmap(QPixmap.fromImage(value).scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.player.play(value)
            self.status.setText(row.title)

        self._run(read, show)

    def _check(self, state):
        for i in range(self.items.count()):
            self.items.item(i).setCheckState(state)

    def _save(self):
        chosen = [r for i, r in enumerate(self.rows) if self.items.item(i).checkState() == Qt.Checked]
        if not chosen:
            self.status.setText("请先勾选列表左侧的方框。")
            return
        name = self.name.text().strip()
        pronoun = self.pronoun.currentText() if self.pronoun.currentIndex() else ""
        kind = self.kind.currentText()

        def saved(result):
            added, errors = result
            self.changed |= bool(added)
            self.status.setText(f"新增 {added} 项 · 重复 {len(chosen)-added-len(errors)} 项 · 失败 {len(errors)} 项 " +
                                (errors[0][:100] if errors else ""))
            self.status.setToolTip("\n".join(errors))

        self._run(lambda: res.save_batch(self._key, name, pronoun, kind, chosen), saved)

    def _open_folder(self):
        folder = extra_dir(self._key)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("无法创建素材文件夹：%s", exc)
            self.status.setText(DISK_FULL)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.status.setText("无法打开素材文件夹，请检查权限或磁盘空间。")

    def done(self, result):
        if self.worker:
            self.status.setText("正在处理资源，完成后即可关闭。")
            return
        self.player.shutdown()
        self.temp.cleanup()
        super().done(result)
