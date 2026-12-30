# Black · 桌面学习助手

<img src="docs/icon_512.png" width="88" align="right" alt="Black 的小王子图标">

Black 是一个本地优先的 Windows 桌面学习助手。点击顶部的「风格」按钮，可以在原神与大肥鱼之间切换。

- 修习计时、考试倒计时、60 级等级与连续修习（前期轻松，后期明显变慢）
- 多个修习方向可以**同时计时**：比如一边背单词一边等编译，两边各自累计，互不影响；暂停其中一个，另一个继续走
- 点击修习时长补记学习记录，在手札查看概览、编辑每日计划和单独保存日记
- 原神风格提供多位角色和看板立绘，支持竖屏与横屏立绘；沃雅妮莎的 15 张资源已全部收录
- 角色选择支持搜索（名字或昵称），右键可以把喜欢的角色置顶或上下移动，排序会记住；默认沃雅妮莎在最前
- 选角色时除了内置立绘，还会显示你自己收集到的同人图：原神放在 `data/art_extra/`，其他主题放在 `data/library/<包名>/art_extra/`（见 `tools/fetch_popular_art.py`）
- 悄悄话可以播放你自己导入到 `data/voice/` 的角色语音；程序不内置任何游戏音频
- 悄悄话头像可以选「随机（每次换一位）」，每次弹出都会换一位角色来说话
- 设置里可以单独调「音效音量」（0% 即静音），不影响音乐音量
- 夜晚 / 白天双主题：默认夜晚，左上角品牌头像会随主题切换为小王子 / 彩特琳德
- 乐音页分成「歌单 / 本地曲库 / 导入音乐」三页，右上角可打开「在线试听」。浏览其他列表时会保留播放队列。
- 歌单与本地曲库都支持搜索；在线曲目可一键「下载到本地曲库」
- 导入 B 站视频时，若链接是合集（多 P / UP 主合集），会先列出来让你勾选要下载哪几段或全选
- 窗口、以及所有弹出的功能弹窗都能用鼠标拖动边缘缩放
- AI 对话默认走 DeepSeek 网页版（免费）：在设置里粘贴一次网页版登录凭证，每次提问带上所选角色人设和项目说明去问，只取回正文回答，不含思维链；也可切回 API 或离线陪伴
- 白天模式会同时切换主界面、立绘舞台、横屏功能区、卡片和页面的底色；白天不再使用黑色立绘底板。
- UI 音效（提示、点击、确认、升级等）可替换：`assets/audio/custom/` 里的同名 WAV 会覆盖内置音效

## 系统要求

- Windows 10/11
- Python 3.10+（开发与测试环境为 3.13）
- 需要联网才能使用在线寻音、视频转 MP3 和 AI 对话
- 中文 TTS 可选，使用 Windows 自带语音

## 安装与启动

### 方式一：直接下载免安装版（推荐给不想装 Python 的人）

到 [Releases](https://github.com/Regulus-Blac/genshin_assistant_Black/releases/latest) 下载
`Black-<版本>-Windows-x64.zip`，解压后双击 `Black.exe` 即可。第一次运行会在同目录生成
`data/`、`journal/`、`cache/`，整个文件夹拷走就是搬家。

- 没有代码签名，Windows 可能提示“已保护你的电脑”，点「更多信息 → 仍要运行」即可；
- 如果所在网络打不开 GitHub，请看 [docs/releasing.md](docs/releasing.md) 的「打不开 GitHub 的人怎么用」。

### 方式二：从源码运行

```powershell
git clone https://github.com/Regulus-Blac/genshin_assistant_Black.git
cd genshin_assistant_Black
python -m pip install -r requirements.txt
```

安装完成后双击 `启动Black.bat`，或运行：

```powershell
python app.py
```

如果缺少依赖，也可以双击 `安装依赖.bat`。`launch_black.vbs` 是不弹出控制台的启动方式。

自己打包免安装版（发版用）：

```powershell
python -m pip install pyinstaller
python tools/build_release.py
```

产物在 `dist/`；完整的发版流程见 [docs/releasing.md](docs/releasing.md)。

### 双击没反应怎么办

启动器会先找 `run_black.pyw`，找不到就退回 `app.py`，仍找不到或没有 Python 时会弹窗/停在窗口里说明原因，不再静默退出。

如果双击仍然没有窗口出现：

1. 看 `data/launch_error.log`（启动阶段的异常会写在这里）；
2. 看 `data/black.log` 里有没有 `Starting Black` 一行——有的话说明程序已经启动，可能只是被收进了托盘（双击托盘里的小黑猫）；
3. 直接运行 `python app.py`，控制台会打印真正的报错；
4. 重新跑一次 `创建桌面快捷方式.bat`，让桌面快捷方式指向当前的启动文件。

> 1.7.1 曾出现 `run_black.pyw` 被外部工具（同步盘 / 杀毒软件 / 不完整解压）删掉、而两个启动器仍指向它的情况，表现为双击完全没反应。1.8 起启动器会自动回退并给出提示。

## v2.1 三主题

内置三个主题：**原神**（提瓦特）、**大肥鱼**（社区二创的鲸鱼娘 + 小鲸鱼欧鲸鲸）、**皮卡丘**（电气小屋）。点击标题栏「风格 · 当前主题」即可切换；装了两个以上其他主题时会出现带图标的选择列表，当前主题置灰，菜单底部有「打开风格包文件夹」。日夜模式独立切换。计时、考试、手札和音乐共用，角色选择、立绘、排序、悄悄话和对话历史按包保留。发送中的对话结束后再切换。原来的聊天仍保存在 `data/chat.json`，其他包写入 `data/chat-包名.json`。

用户包放在 `data/styles/<目录名>/`，**运行中放入或删除后，再点一次风格按钮就会刷新，无需重启**。无效包会被跳过，悬停风格按钮可查看未载入的目录名。卸掉当前包后下次启动会回到默认风格。

### 制作新风格

1. 复制 [大肥鱼示例目录](assets/styles/reef) 到 `data/styles/my_pack/`。Windows 压缩包中示例位于 `_internal/assets/styles/reef/`。目录名使用 1 至 48 位小写英文字母、数字、下划线或短横线，不能与内置的 `default`、`reef`、`pikachu` 重名。
2. 用 UTF-8 编辑 `pack.json`。保留字段，修改显示名、地点、用户默认称呼、标题、互动按钮文字、问候、明暗配色和图标路径。六条问候依次对应凌晨、清晨、中午、下午、晚上、深夜。颜色格式为 `#RRGGBB`。色标的键与已有修习数据关联，建议只改标签和颜色。
3. 在 `gallery.json` 添加角色和立绘。每位角色有唯一的 id 和名字，至少一幅立绘。竖图使用 `portrait`，横图使用 `landscape`。在 `pack.json` 的 `default` 填写默认角色 id。头像、立绘和缩略图使用包内的相对路径，可以用 PNG、JPG 或 SVG。
4. 在 `dialogues.json` 以角色名关联头像、身份、说话方式和悄悄话。每个角色至少提供一句台词，至少一条台词包含 `default` 标签。可在 `profiles` 下补充 `birthday`，或在顶层 `aliases` 用角色名对应搜索昵称列表。可把录音放入包的 `voices/角色名/`。
5. 可选：在 `pack.json` 声明素材来源与标题字体（见下）。每个主题的收藏素材各自独立存放：原神仍在 `data/collection`、`data/voice`、`data/art_extra`；其他主题在 `data/library/<包名>/` 下，互不混淆。

### 素材来源与字体声明

```json
"sources": {
  "auto": ["bilibili_tag", "pixiv_tag"],
  "manual": ["bilibili_tag", "pixiv_tag"],
  "tags": {
    "bilibili_tag": ["deepseek大肥鱼", "鲸鱼娘"],
    "pixiv_tag": ["DeepSeek", "鲸鱼娘"]
  }
},
"fonts": {
  "display": {"file": "fonts/Quicksand-Regular.ttf", "family": "Quicksand Light"}
}
```

`sources.auto` 是「自动收录」可用的来源，`sources.manual` 是会出现在手动下拉里的专属来源；通用来源（Pixiv、B 站、本地文件）始终可用。未声明时自动收录提示「暂未配置」，不影响手动收录。字体文件缺失或加载失败会自动回退 `Cinzel`，不影响启动。

内置主题的素材来源与许可见 [大肥鱼](assets/styles/reef/CREDITS.md) 与 [皮卡丘](assets/styles/pikachu/CREDITS.md) 的 `CREDITS.md`。角色资源窗口里的「打开素材文件夹」会直接定位到当前主题的素材目录；手工放进去的图片无需登记即可出现在角色列表。

只安装可信来源的资源包。**使用在线 AI 时，当前角色的人设会作为对话上下文发送给所配置的 AI 服务**。分享时只复制自己的风格包目录，避免分享含登录凭证和聊天记录的整个 data 目录。

## v1.9.6 使用提示

- 点击修习卡片的数字时钟，选择日期并填写当天手动补记的总分钟数。重新填写可更正，填零可撤销，不影响自动计时。下方目标仍可独立设置。
- 手札左侧的日期框可以选择过去或未来。概览只保留每日合计与分项记录。日记在单独的编辑窗口中保存到 journal/diary，旧版带标记的手记首次读取时自动分离，原件备份到 journal/legacy。
- 「每日计划」支持新增、改期、编辑、完成与删除。可提前 5 到 60 分钟或准时提醒。主程序须保持运行，最小化和托盘状态均可提醒，错过后半小时内启动也会补提醒。

## v1.9.5 使用提示

- **角色昵称**　卡片优先显示玩家常用的昵称或简称。搜索“芙芙”“老爷子”“岩王帝君”都能找到对应角色。别名参考 [原神 WIKI](https://wiki.biligame.com/ys/) 各角色的昵称与外号，由 black/aliases.py 统一维护。
- **管理对话**　先选中要管理的会话，再点「管理对话」。重命名最多 40 字，留空恢复自动命名。清空消息会保留角色和名称，删除对话会移除整段历史。两种操作均需确认。删掉最后一段对话后将按当前看板角色建立空白会话。


- **交谈**　已有凭证时，在交谈页右侧下拉框选「在线 · 网页版」即可使用。可随时切换 API 或离线陪伴，离线时保留凭证。接口设置会直接定位到 AI 配置区。
- **角色会话**　点「新对话」选择同行者，默认选中看板角色。每段会话分别保留角色、头像与历史。旧版 Black 记录可从左侧会话列表查看。「清空消息」只清空当前会话。
- **上下文**　联网提问会向所选服务发送近期对话、角色档案及说话风格、本地时间、各方向今日进度与目标、计时状态和考试安排。快照在发送时生成，不会自动执行计时或修改考试。
- **悄悄话**　默认跟随看板角色。设置中仍可改为固定角色或随机。角色没有专属台词时使用通用陪伴语。
- **滚轮**　先点击或用 Tab 选中输入框、数字框、下拉框、列表或滑块，再用滚轮调整。外层页面仍可直接滚动。
- **曲库**　按来源及分 P 恢复截断标题，显示名同步用于搜索、歌单和播放队列。保留本地文件名和原有歌单路径。


- **免费网页版对话**　「设置 → AI 对话」默认是「网页版（免费）」。点「打开 DeepSeek 网页版」登录后按 F12 打开控制台，粘贴「复制提取命令」拿到的命令并回车，登录凭证就到剪贴板了；把它粘贴回登录凭证输入框并「测试连接」。每次提问都会新建一个临时对话、带上当前角色的人设与项目说明，回答完成后再删掉该对话；只取回正式回答，不含思维链。之前填过 API Key 的用户会自动留在 API 方式，可随时切回网页版；两者都不填时仍是离线陪伴。

### 更新角色资源

打开「看板角色 → 角色资源」，点「自动收录 · 载入角色」后选择一位角色。程序按图鉴编号匹配祈愿立绘，优先选取简短的中文问候、闲聊和晚间语音，每次最多三组。主要来源为 Yatta 图鉴、B 站原神 Wiki 和米游社百科。已收录内容会去重，缺少声音时保留可用台词。仅收录有权使用的资料，第三方素材保存在本机。

手动模式下，填写已有或新角色名，选择来源和类型。查找后可预览图片、试听语音或查看全文，再勾选多项一起收录。为新角色选好称呼并收录首幅立绘，关闭资源窗口后就能在角色列表中找到。语音与台词可在设置里选择对应的悄悄话角色后使用。

| 来源 | 输入 | 可收录内容 |
| --- | --- | --- |
| 角色语音库 | 中文角色名 | 语音及配套台词，也可仅选文本 |
| Pixiv | 关键词、作品链接或编号 | 公开全年龄作品。搜索展示首页，输入作品编号可展开多图 |
| 米游社 | 文章链接或编号 | 帖子图片、正文段落 |
| B 站 | 关键词、BV 号或视频链接 | 搜索封面，按 BV 号或链接读取分 P 首帧和视频简介 |
| 本地文件 | 多选文件 | 图片、语音、UTF-8 文本。语音以文件名作为台词，文本每行一条，最多 500 字 |

在线来源依赖公开接口，需登录或受限的内容可改用已获授权的本地文件。备份时请保留 data/collection/ 和 data/voice/。

## 第一次使用

1. 启动后会看到「修习、手札、乐音、交谈」四个页面。
2. 点考试卡片可以改名称、日期和备注；默认的算法考试日期只是示例。
3. 点某个修习方向右侧的播放按钮开始计时，**再点别的方向可以同时开始另一段计时**：两段各自累计、互不影响，暂停其中一段另一段照常走；顶部会显示「同时修习 算法 12:34 · 英语 08:10」。关闭窗口默认收进托盘，计时继续，托盘菜单里的「暂停全部计时」可以一次全部收尾。
4. 左下角「角色」可以切换看板角色和立绘；「摸摸头」和「角色」之间的「横屏」按钮会切到横屏立绘，此时整个主界面从左右结构变为「上方横屏功能区 + 下方全宽页面」，横屏功能区左侧是完整宽幅立绘，右侧是播放器、三个快捷按钮和台词卡；再点「竖屏」可以切回。
5. 「乐音」页用金色侧边条和「播放中」标记当前曲目，暂停时标记会变为「已暂停」。单击其他曲目可以单独选中它，双击才会切歌。
   - **歌单**：上方才会出现歌单选择框（一次显示 5 个左右，多了可以滚动）和「+ 新建 / 重命名 / 删除」。歌单需要自己创建、再往里加歌；下方按钮是「排序 / 添加歌曲 / 移除歌曲」，还可以在歌单内搜索。
   - **添加歌曲**弹窗是批量的：每首歌左侧有勾选框，点一下勾选、再点一下取消，也可以用「全选 / 全不选」，点「加入选中歌曲（N）」一次加进去；已在歌单里的会自动跳过并提示。曲库很大时用上面的搜索框按名字 / 备注 / 路径过滤，此时「全选」只勾当前搜到的歌。
   - **本地曲库**：跟着音乐文件夹走，支持搜索、拖动排序；右键可以「加入歌单」或「重命名文件」。
   - 在 **导入音乐** 页搜索、粘贴链接或转换本地视频。右上角的 **在线试听** 支持搜索、试听和加入歌单。
6. 双击曲目可切换到所在队列。浏览其他标签或导入音乐不会打断播放。随机模式下按上一首可回到实际听过的曲目。焦点在乐音页时，按 Ctrl + 空格播放或暂停，按 Ctrl + ← / → 切歌，按 Alt + ← / → 前后跳转 5 秒。
7. 收起托盘后也能控制音乐：托盘右键菜单里嵌了一个迷你播放器——曲名、上一首/播放暂停/下一首，右侧三个按钮切换 **顺序 / 随机 / 单曲循环**；下面还有「打开乐音页」。鼠标悬停托盘能看到当前播放的曲名。收进托盘后，角色舞台、唱片和均衡器的动画会暂停，音乐和计时继续运行。
8. 拖动窗口边缘缩放时，界面会先冻结成一帧画面随窗口拉伸，松手后再恢复实时绘制：这样拖动的每一帧只需要贴一张图（约 2ms），不会再出现大面积重绘来不及画完导致的闪烁；最大化、恢复这类一次性缩放不受影响。
9. 导航栏右侧的太阳/月亮按钮可以在夜晚和白天之间切换；也可以在「设置 → 外观」里选择。选择会保存到本地 `data/black.json`。
10. 窗口四边和四角都可以拖动调整大小，最小可缩到 **560×260**；窗口变窄时立绘舞台自动收起、修习页变单列、音乐页进入紧凑模式，内容仍可滚动。所有弹出的功能弹窗（修习方向、考试、角色资源、选歌、合集选择等）同样可以拖动边缘或右下角缩放。
11. 「设置 → 陪伴与低语」可以选择悄悄话头像、弹出间隔，或关闭自动弹出；长台词会自动换行并增高卡片，不再截断；无论点多少次「说一句」或摸头，气泡的尺寸都只由文字长度决定，不会一次比一次高；再听一句时卡片保持原位，不会向上跳。

## AI 对话（网页版 / API / 离线）

「交谈」页可切换三种对话方式，在「设置 → AI 对话」里填写和测试凭证。

### 角色档案与搜索

「新对话」选择角色时可以预览身份、生日、元素和语言风格。档案保存在 black/personas.py，生日和元素取自 [Yatta 角色图鉴](https://gi.yatta.moe/api/v2/chs/avatar)，说话方式为本项目编写。网页和 API 对话共用档案。角色台词库继续用于悄悄话，不再把前三条台词当作交谈范文。未收录的自定义角色使用通用设定。

网页版提供「自动搜索」「总是搜索」「关闭搜索」。自动模式按问题判断是否需要实时信息。询问今晚或明晚的英超比赛时，应用会向 [ESPN](https://www.espn.com/soccer/schedule/_/league/eng.1) 查询日期，按电脑时区筛选当日 18 时到次日 6 时的开球场次。向 ESPN 仅查询公开联赛日期。数据完整时直接交给模型组织答案，其他实时问题可请求 DeepSeek 网页搜索。请求搜索不保证服务一定返回结果。关闭搜索同时停用两项查询。API 与离线模式不启用这两项查询。

### 网页版（免费，默认）

1. 在设置里点「打开 DeepSeek 网页版」，登录你自己的免费账号；
2. 按 F12 打开开发者工具，切到 Console（控制台），粘贴设置里「复制提取命令」拿到的命令并回车，凭证就已经在剪贴板里：

   ```js
   copy(JSON.parse(localStorage.userToken).value)
   ```

   也可以到 Application → Local Storage → chat.deepseek.com 复制 `userToken` 的 `value` 字段，整段粘贴同样能识别；
3. 回到「设置 → AI 对话 → 网页版（免费）」，把凭证粘贴到「登录凭证」，点「测试连接」后保存。

之后每次提问，应用会把角色人设、近期对话和学习快照一起发给 chat.deepseek.com，**只取回正式回答正文**：请求关闭了深度思考，流式返回里的 THINK 思维链片段会被丢弃，不会保存或显示。每次提问会新建一个临时网页会话，回答完成后尽量删除，不占用网页版里的历史记录。

网页版凭证约一天有效，失效后重新复制一次即可。这是按网页版现有页面接口实现的非官方用法，不保证长期可用，官方改版后可能需要更新；请使用自己的账号并适度使用。

### API（自带 Key）

1. 切换到「API（自带 Key）」；
2. 填写兼容 OpenAI `/chat/completions` 的接口地址、模型名和**你自己的 API Key**；
3. 点「测试连接」。

### 离线陪伴

网页版凭证与 API Key 都不填时，Black 用本地规则回应，不联网。

网页版凭证与 API Key 都只保存在本机的 `data/black.json`。这个目录已在 `.gitignore` 中排除，不会被提交或分享。**请不要把凭证或 API Key 写进 README、代码或任何提交文件。**

## 音乐导入

乐音页的「导入音乐」支持：

- 关键词搜索 B 站公开视频；
- 直接粘贴 Bilibili、YouTube 等 yt-dlp 支持的视频链接；
- 选择本地 `mp4 / mkv / m4a / wav` 转换为 MP3。

如果粘贴的链接是**合集**（B 站多 P 视频、UP 主合集，或其他站点的播放列表），会先弹出「选择要下载的片段」，顶部可以切换下载范围：

- **本视频的分P**（默认）——比如一张 OST 专辑的上百首曲目；
- **所在合集**——这个视频所属的 UP 主合集（另一批视频）；
- **整个合集**——把大合集里所有分卷都算进来。

默认选中的是「本视频的分P」，所以搜到某张专辑点下载时，拿到的是这张专辑本身，而不是 UP 主的整个大合集。超过 25 段时默认不勾选，可以逐条勾选或「全选」；进度条会显示第几首、共几首。搜索到的单个视频如果本身属于合集，同样会先让你选。

合集里的勾选框是真正的复选框：点方框或点整行都能切换；「全选 / 全不选」会同步勾选框和时间显示。

如果某一首解析失败（例如 B 站要求登录、视频被删除或触发风控），**只会跳过这一首，后面的继续下载**，结束后会提示跳过了哪几首。常见的「Unable to extract initial state」属于 B 站风控，稍后重试或用 `python -m pip install -U yt-dlp` 更新解析器通常能恢复。

导入的 MP3 保存到当前本地曲库，默认是 `assets/music/`；可以在乐音页更换曲库目录。转换后的文件不是 MP4，原始音频/视频临时文件会在转换后删除。

也可以使用命令行：

```powershell
python tools/fetch_music.py --query "原神 钢琴" --limit 10
python tools/fetch_music.py --query "原神 钢琴" --pick 1
python tools/fetch_music.py --url "https://www.bilibili.com/video/BV..."
python tools/fetch_music.py --convert "D:\Videos\video.mp4"
```

B 站部分视频需要登录或大会员权限；下载内容请仅用于个人合法用途。

## 角色语音

仓库内置了 **29 位角色、共 145 条**中文语音（约 13MB，位于 `assets/audio/voices/`）。悄悄话弹出时，右下角会有一个喇叭按钮：

- 亮着 = 正在播放该角色的语音，点一下关闭、再点一下打开，选择会记住；
- 没有该角色语音时按钮禁用，并提示可以把录音放进 `data/voice/`。

设置页「角色语音」可以看已就绪条数、打开自定义语音目录、开关语音与「宽松匹配」（没有逐句对应的录音时随机播该角色一条）。

想用自己的录音（会**优先于内置**，且 `data/` 不进 git）：

```text
data/voice/琴/rest.mp3
data/voice/钟离/line01.wav
data/voice/manifest.json      # 可选：把某句台词精确对应到某个文件
```

```powershell
python tools/import_voices.py --list
python tools/import_voices.py --speaker 琴 --source D:\my_voices
python tools/import_voices.py --speaker 琴 --text "休息也是骑士团的规定。" --file rest.mp3
python tools/fetch_voices.py --list          # 重新抓取/更新内置语音
python tools/fetch_voices.py --all --limit 5
```

支持 mp3 / wav / ogg / m4a / flac / opus；`manifest.json` 的格式是
`{"琴": {"台词原文": "rest.mp3"}}`。

内置语音的版权与来源说明见 [assets/audio/voices/README.md](assets/audio/voices/README.md)：音频版权归米哈游，
本项目为非商业的个人学习工具，若权利方有异议会立即移除。

## 补充立绘（自行收集，不入库）

仓库里只有内置的官方立绘；**同人图不随仓库分发**，需要你自己收集，固定放在：

```text
data/
└── art_extra/
    ├── manifest.json
    └── jean/
        ├── px144539345.jpg
        └── px144539345_thumb.jpg
```

`manifest.json` 的格式（`art` / `thumb` 可以写相对 `data/art_extra/` 的路径，也可以写绝对路径）：

```json
{
  "jean": [
    {
      "id": "pixiv-144539345",
      "label": "人气 1",
      "orientation": "portrait",
      "art": "jean/px144539345.jpg",
      "thumb": "jean/px144539345_thumb.jpg",
      "source": "pixiv",
      "credit": "作品名 / 作者 / https://www.pixiv.net/artworks/144539345"
    }
  ]
}
```

最省事的做法是让脚本代劳（自动建目录、下载、按收藏数排序并写清单）：

```powershell
python tools/fetch_popular_art.py --list
python tools/fetch_popular_art.py --character jean --limit 6
python tools/fetch_popular_art.py --character 甘雨 --query "甘雨 原神" --name-tag "甘雨(原神)" --limit 8
```

脚本会抓 5 页候选、逐张取详情，再按**真实收藏数**从高到低排序，所以拿到的是人气最高的几张。
放好之后打开「角色」选择器就能看到多出来的「人气 N」立绘；设置里的「显示收集的立绘」可以一键隐藏。
同人图版权归原作者，仅供个人本地使用，请不要随仓库分发。
米游社的接口需要登录签名，脚本未实现，想用米游社的图请手动保存到同样的目录并在清单里补一条。

## 数据与隐私

以下内容默认不进入 Git：

- `data/`：设置、考试、聊天记录、API Key 与 DeepSeek 网页版凭证
- `journal/`：每日手札
- `cache/`、`build/`：缓存与构建产物
- `model/`、`Vodyanitsa_image/`、`除了沃雅妮莎之外/`：原始模型和素材
- `docs/screenshots/`：可能包含个人学习状态的截图
- `dsh-history/`：找回的旧对话记录
- `.mp3` 等本地音乐、日志、锁文件和密钥

`assets/audio/` 里的内置音效是原创合成或 CC0 素材，可以随仓库分发；
`assets/audio/custom/` 是放自己收集音效的地方（见该目录下的 README），
里面的文件会被提交，放进游戏内录音效前请先确认授权范围。

如果你要提交 PR，请先确认没有把 `data/`、`journal/`、API Key、网页版凭证或个人截图加入提交。

## 开发与 PR

```powershell
python -m pip install -r requirements.txt
python tools/test_core.py
python tools/test_flows.py
python tools/test_characters.py
python tools/test_theme.py
python tools/test_landscape.py
python tools/test_playlists.py
python tools/test_playlist_actions.py
python tools/test_local_playlist.py
python tools/test_music.py
python tools/test_tray_music.py
python tools/test_sounds.py
python tools/test_whisper_size.py
python tools/test_levels.py
python tools/test_timer.py
python tools/test_parallel_timer.py
python tools/test_responsive.py
python tools/test_resize.py
python tools/test_resize_snapshot.py
python tools/test_settings_picker.py
python tools/test_import_fixes.py
python tools/test_voices.py
python tools/test_extra_art.py
python tools/test_api.py
python tools/test_web_ai.py
```

追加角色（素材脚本，需要联网，只补新增角色，不动已有素材）：

```powershell
python tools/add_characters.py
python tools/fetch_popular_art.py --character jean --limit 6
python tools/import_voices.py --speaker 琴 --source D:\my_voices
```

主要目录：

```text
app.py                 启动入口
black/                 应用源码
  mainwindow.py        主窗口
  pages/               修习、手札、乐音、交谈、设置
  theme.py             颜色、字体、图标和全局样式
  stage.py             左侧角色舞台
  paimon_popup.py      派蒙主题弹窗
assets/                图片、头像、字体、音频
tools/                 素材生成、音乐导入、测试和截图脚本
```

欢迎提交 Issue 或 PR。提交前请先跑过至少 `tools/test_core.py` 和 `tools/test_characters.py`；涉及界面的改动请附截图，但截图不要包含个人考试、手札或曲库信息。

## 素材与致谢

- 角色立绘来自 [ScobbleQ/HoYo-Assets](https://github.com/ScobbleQ/HoYo-Assets)，角色中文信息来自 [Project Amber](https://gi.yatta.moe/)，仅供个人本地使用。
- 元素徽记使用工作区 `assets/images/elements/` 中提供的图标；左上角品牌头像使用工作区补充的「小王子」与「彩特琳德-卡牌」素材，夜晚显示黑猫，白天显示彩特琳德。
- 派蒙头像来自 [Enka Network](https://enka.network/) 的公开静态资源。
- 内置 UI 音效：`chime / levelup / interact / click / confirm / open / cancel` 由脚本合成（原创，可自由使用），`error.wav` 来自 [Kenney UI Audio](https://kenney.nl/assets/ui-audio)（CC0）。想换成其他音效时，把同名 WAV 放进 `data/sounds/` 即可，见 `tools/install_genshin_sfx.py`。
- 字体 Cinzel 来自 Google Fonts，遵循 SIL Open Font License，见 `assets/fonts/OFL.txt`。
- 《原神》及相关角色、图片权利归 HoYoverse 所有；本项目与米哈游/HoYoverse 无关联。游戏内录音效不随仓库分发。

本项目用于个人本地学习陪伴，不包含、不分发第三方歌曲。
