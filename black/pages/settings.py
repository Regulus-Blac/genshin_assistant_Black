from __future__ import annotations

import os

from PyQt5.QtCore import QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import ai, styles, theme
from ..dialogs import GenshinDialog
from ..paths import MUSIC
from ..voices import VoiceBank, voice_root
from ..whispers import RANDOM_CHOICE, WHISPER_AVATARS, get_whisper_avatar
from ..widgets import ToggleSwitch


class SettingsDialog(GenshinDialog):
    def __init__(self, parent, store) -> None:
        super().__init__(
            parent,
            "设置",
            "所有偏好、计时与对话都只保存在这台电脑上。",
            width=560,
        )
        self.store = store
        self.result_data: dict | None = None
        self.quit_requested = False
        self._test_worker: ai.ChatWorker | ai.WebChatWorker | None = None
        self._build_body()
        self.quit_btn = self.add_button("退出 Black", danger=True)
        self.quit_btn.clicked.connect(self._request_quit)
        self.footer.addStretch(1)
        cancel = self.add_button("取消")
        cancel.clicked.connect(self.reject)
        save = self.add_button("保存设置", primary=True)
        save.clicked.connect(self._save)

    # ------------------------------------------------------------------ ui
    def _build_body(self) -> None:
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMaximumHeight(510)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 6, 2)
        lay.setSpacing(13)
        scroll.setWidget(host)
        self.body.addWidget(scroll)

        # -- appearance --
        lay.addWidget(self._section("外观", "APPEARANCE"))
        ap = self._grid()
        self.appearance_group = QButtonGroup(self)
        self.appearance_group.setExclusive(True)
        appearance_row = QHBoxLayout()
        appearance_row.setContentsMargins(0, 0, 0, 0)
        appearance_row.setSpacing(7)
        current_appearance = theme.normalize_mode(self.store.settings.get("appearance", "dark"))
        for mode, label, icon_name in (("dark", "夜晚模式", "moon"), ("light", "白天模式", "sun")):
            btn = QToolButton()
            btn.setCheckable(True)
            btn.setChecked(mode == current_appearance)
            btn.setText(label)
            btn.setIcon(theme.icon(icon_name, theme.GOLD_SOFT, 14))
            btn.setIconSize(QSize(14, 14))
            btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setProperty("mode", mode)
            btn.setStyleSheet(
                f"QToolButton {{ background: rgba(255,255,255,5); border: 1px solid rgba(217,188,125,35); "
                "border-radius: 8px; padding: 3px 11px; color: #d7cdbb; font-size: 10px; } "
                f"QToolButton:hover {{ border-color: rgba(217,188,125,90); color: {theme.GOLD_BRIGHT}; }} "
                f"QToolButton:checked {{ border-color: {theme.GOLD}; background: rgba(217,188,125,16); "
                f"color: {theme.GOLD_BRIGHT}; }}"
            )
            self.appearance_group.addButton(btn)
            appearance_row.addWidget(btn)
        appearance_row.addStretch(1)
        ap.addWidget(self._label("主题"), 0, 0)
        ap.addLayout(appearance_row, 0, 1)
        theme_note = QLabel("点击主窗口顶部的风格按钮即可切换资源包。新资源包放入 data/styles/ 后，重启应用即可识别。日夜模式和风格可分别设置。")
        theme_note.setWordWrap(True)
        theme_note.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        ap.addWidget(theme_note, 1, 0, 1, 2)
        lay.addWidget(self._wrap(ap))

        # -- sound --
        lay.addWidget(self._section("音效", "SOUND"))
        snd = self._grid()
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setSingleStep(5)
        self.volume_slider.setPageStep(10)
        self.volume_slider.setValue(int(self.store.settings.get("sound_volume", 80) or 0))
        self.volume_slider.setFixedHeight(22)
        self.volume_slider.setCursor(Qt.PointingHandCursor)
        self.volume_slider.setToolTip("调整提示音、点击音与升级音的音量；拖到最左为静音。")
        self.volume_value = QLabel(f"{self.volume_slider.value()}%")
        self.volume_value.setFixedWidth(40)
        self.volume_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.volume_value.setStyleSheet(f"font-size: 10px; color: {theme.GOLD_SOFT};")
        vol_row = QHBoxLayout()
        vol_row.setContentsMargins(0, 0, 0, 0)
        vol_row.setSpacing(8)
        vol_row.addWidget(self.volume_slider, 1)
        vol_row.addWidget(self.volume_value)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        self.volume_slider.sliderReleased.connect(self._preview_volume)
        snd.addWidget(self._label("音效音量"), 0, 0)
        snd.addLayout(vol_row, 0, 1)
        volume_note = QLabel("松手后会试听一声；调到 0% 就是静音。乐音页的音乐音量在那边单独调节。")
        volume_note.setWordWrap(True)
        volume_note.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        snd.addWidget(volume_note, 1, 0, 1, 2)
        lay.addWidget(self._wrap(snd))

        # -- companion --
        lay.addWidget(self._section("陪伴与低语", "COMPANION"))
        s = self._grid()
        self.name_edit = QLineEdit(str(self.store.settings.get("user_name", styles.current["user"])))
        self.name_edit.setMaxLength(18)
        s.addWidget(self._label("你怎么称呼"), 0, 0)
        s.addWidget(self.name_edit, 0, 1)

        self.whisper_avatar_combo = QComboBox()
        self.whisper_avatar_combo.setIconSize(QSize(22, 22))
        current_persona = get_whisper_avatar(str(self.store.settings.get("whisper_avatar", "@stage")))
        current_choice = str(self.store.settings.get("whisper_avatar", "@stage") or "@stage")
        # "随机" is a mode rather than a face: every popup picks another one.
        self.whisper_avatar_combo.addItem(
            theme.icon("sparkle", theme.GOLD, 20), "随机（每次换一位）", RANDOM_CHOICE
        )
        self.whisper_avatar_combo.addItem("跟随看板角色", "@stage")
        for item in WHISPER_AVATARS:
            self.whisper_avatar_combo.addItem(QIcon(str(item["path"])), item["name"], item["speaker"])
        if current_choice == "@stage":
            avatar_idx = self.whisper_avatar_combo.findData("@stage")
        elif current_choice == RANDOM_CHOICE:
            avatar_idx = 0
        else:
            avatar_idx = self.whisper_avatar_combo.findData(current_persona["speaker"])
        self.whisper_avatar_combo.setCurrentIndex(max(0, avatar_idx))
        self.whisper_avatar_combo.setToolTip("头像会决定右下角悄悄话的配图、名字和台词；选「随机」则每次换一位。")
        s.addWidget(self._label("悄悄话头像"), 1, 0)
        s.addWidget(self.whisper_avatar_combo, 1, 1)

        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 180)
        self.interval_spin.setSingleStep(5)
        self.interval_spin.setSuffix(" 分钟")
        self.interval_spin.setValue(int(self.store.settings.get("quote_interval_min", 20) or 20))
        s.addWidget(self._label("弹出间隔"), 2, 0)
        s.addWidget(self.interval_spin, 2, 1)

        self.whisper_toggle = ToggleSwitch(bool(self.store.settings.get("desktop_whisper", True)))
        s.addWidget(self._label("自动弹出"), 3, 0)
        s.addWidget(self._with_desc(self.whisper_toggle, "关闭后不再自动弹出，但仍可以用顶部的星星按钮手动邀请角色说话。"), 3, 1)

        self.tts_toggle = ToggleSwitch(bool(self.store.settings.get("tts_enabled", False)))
        s.addWidget(self._label("朗读台词"), 4, 0)
        s.addWidget(self._with_desc(self.tts_toggle, "调用 Windows 自带中文语音。无需联网，声音取决于系统语音包。"), 4, 1)

        self.tts_rate = QComboBox()
        self.tts_rate.addItem("慢一些", -2)
        self.tts_rate.addItem("正常", 0)
        self.tts_rate.addItem("稍快", 2)
        cur_rate = int(self.store.settings.get("tts_rate", -1) or 0)
        idx = 0
        for i in range(self.tts_rate.count()):
            if self.tts_rate.itemData(i) == cur_rate:
                idx = i
        if idx == 0 and cur_rate == -1:
            idx = 1
        self.tts_rate.setCurrentIndex(idx)
        s.addWidget(self._label("朗读语速"), 5, 0)
        s.addWidget(self.tts_rate, 5, 1)

        # -- user-imported voices (data/voice) --
        voice_count = VoiceBank().count()
        voice_row = QHBoxLayout()
        voice_row.setContentsMargins(0, 0, 0, 0)
        voice_row.setSpacing(6)
        self.voice_status = QLabel(
            f"已就绪 {voice_count} 条（内置 + 你自己的）" if voice_count else "还没有语音"
        )
        self.voice_status.setStyleSheet(f"font-size: 10px; color: {theme.MUTED};")
        voice_row.addWidget(self.voice_status, 1)
        voice_open = QPushButton("打开自定义语音目录")
        voice_open.setObjectName("Ghost")
        voice_open.setCursor(Qt.PointingHandCursor)
        voice_open.setFixedHeight(30)
        voice_open.clicked.connect(self._open_voice_folder)
        voice_row.addWidget(voice_open)
        self.voice_toggle = ToggleSwitch(bool(self.store.settings.get("voice_enabled", True)))
        s.addWidget(self._label("角色语音"), 6, 0)
        voice_hint = "data/voice/" if styles.current is styles.base else f"data/library/{styles.current['key']}/voice/"
        s.addWidget(self._with_desc(self.voice_toggle, f"把录音放进 {voice_hint}角色名/ 可以为当前主题的角色补充语音。"), 6, 1)
        s.addLayout(voice_row, 7, 1)
        self.voice_loose = ToggleSwitch(bool(self.store.settings.get("voice_loose", True)))
        s.addWidget(self._label("宽松匹配"), 8, 0)
        s.addWidget(
            self._with_desc(self.voice_loose, "打开时，即使没有逐句对应的录音，也会从该角色的语音里随机播一条。"),
            8,
            1,
        )
        lay.addWidget(self._wrap(s))

        # -- behavior --
        lay.addWidget(self._section("界面与行为", "BEHAVIOUR"))
        b = self._grid()
        self.top_toggle = ToggleSwitch(bool(self.store.settings.get("always_on_top", False)))
        b.addWidget(self._label("窗口置顶"), 0, 0)
        b.addWidget(self._with_desc(self.top_toggle, "让 Black 留在其他窗口上方。"), 0, 1)
        self.tray_toggle = ToggleSwitch(bool(self.store.settings.get("close_to_tray", True)))
        b.addWidget(self._label("关闭到托盘"), 1, 0)
        b.addWidget(self._with_desc(self.tray_toggle, "点右上角关闭时隐藏到系统托盘，计时不会中断；从托盘菜单可以真正退出。"), 1, 1)
        self.extra_art_toggle = ToggleSwitch(bool(self.store.settings.get("show_extra_art", True)))
        b.addWidget(self._label("显示收集的立绘"), 2, 0)
        b.addWidget(
            self._with_desc(
                self.extra_art_toggle,
                "把 data/art_extra/ 里的同人图一起显示在角色选择中；关掉就只显示内置立绘。",
            ),
            2,
            1,
        )
        lay.addWidget(self._wrap(b))

        # -- music --
        lay.addWidget(self._section("乐音", "MUSIC"))
        m = self._grid()
        self.music_edit = QLineEdit(str(self.store.settings.get("music_folder", MUSIC)))
        self.music_edit.setReadOnly(True)
        choose = QPushButton("选择文件夹")
        choose.setObjectName("Ghost")
        choose.setCursor(Qt.PointingHandCursor)
        choose.setFixedHeight(31)
        choose.clicked.connect(self._choose_music)
        music_row = QHBoxLayout()
        music_row.setContentsMargins(0, 0, 0, 0)
        music_row.setSpacing(6)
        music_row.addWidget(self.music_edit, 1)
        music_row.addWidget(choose)
        m.addWidget(self._label("本地曲库"), 0, 0)
        m.addLayout(music_row, 0, 1)
        self.autoplay_toggle = ToggleSwitch(bool(self.store.settings.get("auto_play_bgm", False)))
        m.addWidget(self._label("启动时播放"), 1, 0)
        m.addWidget(self._with_desc(self.autoplay_toggle, "启动后自动播放曲库第一首。适合把 Black 当作桌面 BGM。"), 1, 1)
        lay.addWidget(self._wrap(m))

        # -- AI --
        lay.addWidget(self._section("AI 对话", "DEEPSEEK WEB · OPENAI COMPATIBLE"))
        self.ai_frame = ai_frame = QFrame()
        ai_frame.setStyleSheet(
            "QFrame { background: rgba(8,14,21,75); border: 1px solid rgba(217,188,125,20); border-radius: 9px; }"
        )
        ai_lay = QVBoxLayout(ai_frame)
        ai_lay.setContentsMargins(10, 8, 10, 8)
        ai_lay.setSpacing(9)

        mode_grid = QGridLayout()
        mode_grid.setContentsMargins(0, 0, 0, 0)
        mode_grid.setHorizontalSpacing(14)
        mode_grid.setVerticalSpacing(9)
        mode_grid.setColumnStretch(1, 1)
        self.ai_mode_group = QButtonGroup(self)
        self.ai_mode_group.setExclusive(True)
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(7)
        current_ai_mode = ai.configured_mode(self.store.settings)
        for mode, label, icon_name in ((ai.WEB_MODE, "网页版（免费）", "sparkle"), (ai.API_MODE, "API（自带 Key）", "lock")):
            btn = QToolButton()
            btn.setCheckable(True)
            btn.setChecked(mode == current_ai_mode)
            btn.setText(label)
            btn.setIcon(theme.icon(icon_name, theme.GOLD_SOFT, 14))
            btn.setIconSize(QSize(14, 14))
            btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setProperty("ai_mode", mode)
            btn.setStyleSheet(
                f"QToolButton {{ background: rgba(255,255,255,5); border: 1px solid rgba(217,188,125,35); "
                "border-radius: 8px; padding: 3px 11px; color: #d7cdbb; font-size: 10px; } "
                f"QToolButton:hover {{ border-color: rgba(217,188,125,90); color: {theme.GOLD_BRIGHT}; }} "
                f"QToolButton:checked {{ border-color: {theme.GOLD}; background: rgba(217,188,125,16); "
                f"color: {theme.GOLD_BRIGHT}; }}"
            )
            self.ai_mode_group.addButton(btn)
            mode_row.addWidget(btn)
        mode_row.addStretch(1)
        mode_grid.addWidget(self._label("对话方式"), 0, 0)
        mode_grid.addLayout(mode_row, 0, 1)
        ai_lay.addLayout(mode_grid)

        # 网页版（免费）
        self.web_box = QWidget()
        wg = QGridLayout(self.web_box)
        wg.setContentsMargins(0, 0, 0, 0)
        wg.setHorizontalSpacing(14)
        wg.setVerticalSpacing(9)
        wg.setColumnStretch(1, 1)
        self.web_token_edit = QLineEdit(str(self.store.settings.get("web_token", "")))
        self.web_token_edit.setPlaceholderText("粘贴 chat.deepseek.com 的 userToken，只保存在本机配置里")
        self.web_token_edit.setEchoMode(QLineEdit.Password)
        token_row = QHBoxLayout()
        token_row.setContentsMargins(0, 0, 0, 0)
        token_row.setSpacing(6)
        token_row.addWidget(self.web_token_edit, 1)
        self.web_eye_btn = QPushButton("显示")
        self.web_eye_btn.setObjectName("Ghost")
        self.web_eye_btn.setCursor(Qt.PointingHandCursor)
        self.web_eye_btn.setFixedSize(76, 34)
        self.web_eye_btn.clicked.connect(self._toggle_web_token_eye)
        token_row.addWidget(self.web_eye_btn)
        wg.addWidget(self._label("登录凭证"), 0, 0)
        wg.addLayout(token_row, 0, 1)
        web_links = QHBoxLayout()
        web_links.setContentsMargins(0, 0, 0, 0)
        web_links.setSpacing(10)
        open_web = QPushButton("打开 DeepSeek 网页版")
        open_web.setObjectName("TextButton")
        open_web.setCursor(Qt.PointingHandCursor)
        open_web.setStyleSheet(f"font-size: 10px; color: {theme.GOLD_SOFT};")
        open_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://chat.deepseek.com")))
        self.copy_cmd_btn = QPushButton("复制提取命令")
        self.copy_cmd_btn.setObjectName("TextButton")
        self.copy_cmd_btn.setCursor(Qt.PointingHandCursor)
        self.copy_cmd_btn.setStyleSheet(f"font-size: 10px; color: {theme.GOLD_SOFT};")
        self.copy_cmd_btn.clicked.connect(self._copy_web_token_command)
        web_links.addWidget(open_web)
        web_links.addWidget(self.copy_cmd_btn)
        web_links.addStretch(1)
        wg.addWidget(self._label("获取凭证"), 1, 0)
        wg.addLayout(web_links, 1, 1)
        web_note = QLabel(
            "步骤：点「打开 DeepSeek 网页版」登录后按 F12 打开开发者工具，切到 Console（控制台），"
            "粘贴「复制提取命令」拿到的命令并回车，凭证就已经在剪贴板里了，回来粘贴到上面的输入框即可。"
            "也可以在开发者工具的 Application → Local Storage → chat.deepseek.com 里复制 userToken 的 value。"
            "凭证约一天有效，过期或提示无效时重新复制一次。"
        )
        web_note.setWordWrap(True)
        web_note.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        wg.addWidget(web_note, 2, 0, 1, 2)
        ai_lay.addWidget(self.web_box)

        # API（自带 Key）
        self.api_box = QWidget()
        ag = QGridLayout(self.api_box)
        ag.setContentsMargins(0, 0, 0, 0)
        ag.setHorizontalSpacing(14)
        ag.setVerticalSpacing(9)
        ag.setColumnStretch(1, 1)
        self.base_edit = QLineEdit(str(self.store.settings.get("api_base", "https://api.deepseek.com")))
        self.base_edit.setPlaceholderText("https://api.deepseek.com")
        ag.addWidget(self._label("接口地址"), 0, 0)
        ag.addWidget(self.base_edit, 0, 1)
        self.model_edit = QLineEdit(str(self.store.settings.get("api_model", "deepseek-flash")))
        self.model_edit.setPlaceholderText("deepseek-flash")
        ag.addWidget(self._label("模型"), 1, 0)
        ag.addWidget(self.model_edit, 1, 1)
        self.key_edit = QLineEdit(str(self.store.settings.get("api_key", "")))
        self.key_edit.setPlaceholderText("sk-… 只保存在本机配置里")
        self.key_edit.setEchoMode(QLineEdit.Password)
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(6)
        key_row.addWidget(self.key_edit, 1)
        self.eye_btn = QPushButton("显示")
        self.eye_btn.setObjectName("Ghost")
        self.eye_btn.setCursor(Qt.PointingHandCursor)
        self.eye_btn.setFixedSize(76, 34)
        self.eye_btn.clicked.connect(self._toggle_key_eye)
        key_row.addWidget(self.eye_btn)
        ag.addWidget(self._label("API Key"), 2, 0)
        ag.addLayout(key_row, 2, 1)
        links = QHBoxLayout()
        links.setContentsMargins(0, 0, 0, 0)
        links.setSpacing(10)
        apply_key = QPushButton("申请 DeepSeek API Key")
        apply_key.setObjectName("TextButton")
        apply_key.setCursor(Qt.PointingHandCursor)
        apply_key.setStyleSheet(f"font-size: 10px; color: {theme.GOLD_SOFT};")
        apply_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://platform.deepseek.com/api_keys")))
        docs = QPushButton("查看 DeepSeek 官方文档")
        docs.setObjectName("TextButton")
        docs.setCursor(Qt.PointingHandCursor)
        docs.setStyleSheet(f"font-size: 10px; color: {theme.GOLD_SOFT};")
        docs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://api-docs.deepseek.com/zh-cn/")))
        links.addWidget(apply_key)
        links.addWidget(docs)
        links.addStretch(1)
        ag.addWidget(self._label("官方入口"), 3, 0)
        ag.addLayout(links, 3, 1)
        ai_lay.addWidget(self.api_box)

        test_row = QHBoxLayout()
        test_row.setContentsMargins(0, 0, 0, 0)
        test_row.setSpacing(8)
        self.test_btn = QPushButton("测试连接")
        self.test_btn.setObjectName("Ghost")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_btn.setFixedHeight(31)
        self.test_btn.clicked.connect(self._test_ai)
        test_row.addWidget(self.test_btn)
        self.test_status = QLabel("填写后可以在这里测试；不填也不影响计时与离线陪伴。")
        self.test_status.setWordWrap(True)
        self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        test_row.addWidget(self.test_status, 1)
        ai_lay.addLayout(test_row)

        note = QLabel(
            "网页版（免费）使用你自己的 DeepSeek 网页账号：每次提问会新建一个临时对话，回答完成后尽量删除，"
            "只取回正式回答正文，不含思维链；这是按网页版现有页面接口实现的非官方用法，官方改版后可能失效。"
            "API 方式需要你自己的 API Key。凭证与 Key 都以明文保存在本地 data/black.json，建议只在个人电脑上使用；"
            "两样都不填时，聊天使用本地离线陪伴。"
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        ai_lay.addWidget(note)
        lay.addWidget(ai_frame)
        self.ai_mode_group.buttonClicked.connect(lambda *_: self._sync_ai_mode())
        self._sync_ai_mode()

        # -- data --
        lay.addWidget(self._section("本地数据", "YOUR OWN ARCHIVE"))
        d = self._grid()
        path_label = QLabel(str(self.store.config_path.parent))
        path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path_label.setWordWrap(True)
        path_label.setStyleSheet(f"font-size: 9px; color: {theme.MUTED};")
        d.addWidget(self._label("数据目录"), 0, 0)
        d.addWidget(path_label, 0, 1)
        data_row = QHBoxLayout()
        data_row.setContentsMargins(0, 0, 0, 0)
        data_row.setSpacing(8)
        open_data = QPushButton("打开数据文件夹")
        open_data.setObjectName("Ghost")
        open_data.setCursor(Qt.PointingHandCursor)
        open_data.setFixedHeight(31)
        open_data.clicked.connect(lambda: os.startfile(str(self.store.config_path.parent)))  # noqa: S606
        backup = QPushButton("导出备份")
        backup.setObjectName("Ghost")
        backup.setCursor(Qt.PointingHandCursor)
        backup.setFixedHeight(31)
        backup.clicked.connect(self._backup)
        data_row.addWidget(open_data)
        data_row.addWidget(backup)
        data_row.addStretch(1)
        d.addWidget(self._label("备份"), 1, 0)
        d.addLayout(data_row, 1, 1)
        lay.addWidget(self._wrap(d))

        tip = QLabel("提示：所有计时与手札都是纯本地文件。把整个文件夹拷走，就带走了 Black 的全部记忆。")
        tip.setWordWrap(True)
        tip.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        lay.addWidget(tip)
        lay.addStretch(1)

    def _section(self, title: str, en: str) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)
        t = QLabel(title)
        t.setStyleSheet(
            f"font-family: '{theme.SERIF}'; font-size: 14px; font-weight: 600; color: {theme.GOLD};"
        )
        e = QLabel(en)
        e.setStyleSheet(
            f"font-family: '{theme.DISPLAY}'; font-size: 8px; color: {theme.FAINT}; letter-spacing: 1px;"
        )
        lay.addWidget(t)
        lay.addWidget(e)
        lay.addStretch(1)
        return row

    def _grid(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(1, 1)
        return grid

    def _label(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(f"font-size: 10px; color: {theme.MUTED};")
        lab.setMinimumWidth(92)
        return lab

    def _with_desc(self, widget: QWidget, desc: str) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(widget, 0, Qt.AlignTop)
        lab = QLabel(desc)
        lab.setWordWrap(True)
        lab.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")
        lay.addWidget(lab, 1)
        return box

    def _wrap(self, grid: QGridLayout) -> QWidget:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background: rgba(8,14,21,75); border: 1px solid rgba(217,188,125,20); border-radius: 9px; }"
        )
        frame.setLayout(grid)
        return frame

    # ------------------------------------------------------------------ actions
    def _choose_music(self) -> None:
        current = self.music_edit.text() or str(MUSIC)
        folder = QFileDialog.getExistingDirectory(self, "选择本地音乐文件夹", current)
        if folder:
            self.music_edit.setText(folder)

    def _toggle_key_eye(self) -> None:
        if self.key_edit.echoMode() == QLineEdit.Password:
            self.key_edit.setEchoMode(QLineEdit.Normal)
            self.eye_btn.setText("隐藏")
        else:
            self.key_edit.setEchoMode(QLineEdit.Password)
            self.eye_btn.setText("显示")

    def _toggle_web_token_eye(self) -> None:
        if self.web_token_edit.echoMode() == QLineEdit.Password:
            self.web_token_edit.setEchoMode(QLineEdit.Normal)
            self.web_eye_btn.setText("隐藏")
        else:
            self.web_token_edit.setEchoMode(QLineEdit.Password)
            self.web_eye_btn.setText("显示")

    def _copy_web_token_command(self) -> None:
        QApplication.clipboard().setText("copy(JSON.parse(localStorage.userToken).value)")
        self.copy_cmd_btn.setText("已复制命令")
        QTimer.singleShot(1600, lambda: self.copy_cmd_btn.setText("复制提取命令"))

    def _selected_ai_mode(self) -> str:
        checked = self.ai_mode_group.checkedButton()
        return str(checked.property("ai_mode")) if checked is not None else ai.WEB_MODE

    def _sync_ai_mode(self) -> None:
        mode = self._selected_ai_mode()
        self.web_box.setVisible(mode == ai.WEB_MODE)
        self.api_box.setVisible(mode == ai.API_MODE)
        self.test_status.setText(
            "填入登录凭证后可以点「测试连接」；不填也不影响计时与离线陪伴。"
            if mode == ai.WEB_MODE
            else "填写 API Key 后可以点「测试连接」；不填也不影响计时与离线陪伴。"
        )
        self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.FAINT};")

    def _test_ai(self) -> None:
        if self._test_worker and self._test_worker.isRunning():
            return
        mode = self._selected_ai_mode()
        worker: ai.ChatWorker | ai.WebChatWorker
        if mode == ai.WEB_MODE:
            token = ai.normalize_web_token(self.web_token_edit.text())
            if not token:
                self.test_status.setText("先填写 DeepSeek 网页版登录凭证。")
                self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.ROSE};")
                return
            self.test_btn.setEnabled(False)
            self.test_status.setText("正在访问 DeepSeek 网页版打个招呼…")
            self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.GOLD_SOFT};")
            worker = ai.WebChatWorker(
                token,
                "这是一次连接测试。请只回复四个字：连接成功。",
                str(self.store.settings.get("web_base", "") or ""),
                self,
            )
        else:
            key = self.key_edit.text().strip()
            if not key:
                self.test_status.setText("先填写 API Key。")
                self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.ROSE};")
                return
            self.test_btn.setEnabled(False)
            self.test_status.setText("正在向接口打个招呼…")
            self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.GOLD_SOFT};")
            worker = ai.ChatWorker(
                self.base_edit.text().strip(),
                key,
                self.model_edit.text().strip() or "deepseek-flash",
                [
                    {"role": "system", "content": "你是一个连接测试助手。只回复：连接成功。"},
                    {"role": "user", "content": "ping"},
                ],
                self,
            )
        worker.ok.connect(self._test_ok)
        worker.failed.connect(self._test_failed)
        worker.finished.connect(lambda: self.test_btn.setEnabled(True))
        self._test_worker = worker
        worker.start()

    def _test_ok(self, reply: str) -> None:
        self.test_status.setText(f"连接成功：{reply[:60]}")
        self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.GREEN};")

    def _test_failed(self, message: str) -> None:
        self.test_status.setText(message)
        self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.ROSE};")

    def _backup(self) -> None:
        try:
            path = self.store.export_backup()
            self.test_status.setText(f"备份已写入：{path.name}")
            self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.GREEN};")
        except Exception as e:
            self.test_status.setText(f"备份失败：{e}")
            self.test_status.setStyleSheet(f"font-size: 9px; color: {theme.ROSE};")

    def _open_voice_folder(self) -> None:
        folder = voice_root()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _on_volume_changed(self, value: int) -> None:
        self.volume_value.setText(f"{value}%")
        if not self.volume_slider.isSliderDown():
            self._preview_volume()

    def _preview_volume(self) -> None:
        sounds = getattr(self.parent(), "sounds", None)
        if sounds is None:
            return
        sounds.volume = max(0, min(100, int(self.volume_slider.value()))) / 100.0
        sounds.click()

    def _save(self) -> None:
        name = self.name_edit.text().strip() or styles.current["user"]
        checked = self.appearance_group.checkedButton()
        appearance = str(checked.property("mode")) if checked is not None else "dark"
        self.result_data = {
            "user_name": name[:18],
            "appearance": appearance,
            "sound_volume": int(self.volume_slider.value()),
            "whisper_avatar": self.whisper_avatar_combo.currentData() or "@stage",
            "quote_interval_min": int(self.interval_spin.value()),
            "desktop_whisper": bool(self.whisper_toggle.isChecked()),
            "tts_enabled": bool(self.tts_toggle.isChecked()),
            "tts_rate": int(self.tts_rate.currentData() or 0),
            "show_extra_art": bool(self.extra_art_toggle.isChecked()),
            "voice_enabled": bool(self.voice_toggle.isChecked()),
            "voice_loose": bool(self.voice_loose.isChecked()),
            "always_on_top": bool(self.top_toggle.isChecked()),
            "close_to_tray": bool(self.tray_toggle.isChecked()),
            "music_folder": self.music_edit.text().strip() or str(MUSIC),
            "auto_play_bgm": bool(self.autoplay_toggle.isChecked()),
            "api_base": self.base_edit.text().strip() or "https://api.deepseek.com",
            "api_model": self.model_edit.text().strip() or "deepseek-flash",
            "api_key": self.key_edit.text().strip(),
            "ai_mode": self._selected_ai_mode(),
            "web_token": ai.normalize_web_token(self.web_token_edit.text()),
        }
        self.accept()

    def _request_quit(self) -> None:
        from ..dialogs import ConfirmDialog

        if not ConfirmDialog.ask(
            self,
            "退出 Black",
            "要退出 Black 吗？正在进行的计时会先收尾并写进今天的手札，之后可以从桌面快捷方式重新打开。",
            "退出",
            danger=True,
        ):
            return
        if self._test_worker and self._test_worker.isRunning():
            self._test_worker.wait(1600)
        self.quit_requested = True
        self.accept()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._test_worker and self._test_worker.isRunning():
            self._test_worker.wait(1600)
        super().closeEvent(event)

    def done(self, result: int) -> None:  # noqa: D401
        if self._test_worker and self._test_worker.isRunning():
            self._test_worker.wait(1800)
        super().done(result)
