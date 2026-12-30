"""Character voices, contextual whispers and the offline fallback chat."""
from __future__ import annotations

import hashlib
import random
import re
from datetime import datetime

from .aliases import nickname

from . import styles
from .personas import refresh_profiles

SPEAKERS: dict[str, dict] = {}
QUOTES: list[dict] = []

TAG_LABELS = {
    "focus": "专注",
    "rest": "休憩",
    "exam": "备考",
    "night": "夜色",
    "cute": "小互动",
    "courage": "勇气",
    "default": "陪伴",
}


def load_collection():
    from .collection import library
    from .theme_library import index_path

    refresh_profiles()
    dialogue = styles.current["dialogues"]
    SPEAKERS.clear()
    SPEAKERS.update({name: dict(meta) for name, meta in dialogue["speakers"].items()})
    QUOTES[:] = dialogue["quotes"]
    # Lines and portraits the user collected for the active theme.
    key = styles.current["key"]
    root = index_path(key).parent
    seen = {(q["speaker"], q["text"]) for q in QUOTES}
    for name, person in library(key).items():
        if not isinstance(person, dict) or not isinstance(person.get("items"), dict):
            continue
        meta = SPEAKERS.setdefault(name, {"title": nickname(name, "新伙伴"), "color": "#d9bc7d"})
        for item_id, item in person["items"].items():
            if not isinstance(item, dict):
                continue
            if item.get("kind") == "立绘":
                meta.setdefault("avatar", str(root / (item_id + "-small.png")))
            elif item.get("text") and (name, item["text"]) not in seen:
                seen.add((name, item["text"]))
                QUOTES.append(dict(speaker=name, text=item["text"], tags=["default", "focus"], collected=True))


load_collection()


def course_terms(text):
    terms = {
        "计网": "计算机网络", "计组": "计算机组成原理", "数电": "数字电子技术",
        "模电": "模拟电子技术", "线代": "线性代数", "高数": "高等数学",
        "大物": "大学物理", "离散": "离散数学", "马原": "马克思主义基本原理",
    }
    return {short: full for short, full in terms.items() if short in text and
            not (short == "计网" and re.search(r"会计网(?:络|课|站|校|上)", text))}


def persona(name):
    from .personas import PROFILES
    from .characters import all_characters

    profile = PROFILES.get(name)
    if profile:
        facts = f"生日是{profile.birthday}。" if profile.birthday else ""
        if profile.element:
            facts += f"元素是{profile.element}。"
        return f"【身份】{profile.identity}。{facts}【说话方式】{profile.voice}"
    meta = next((x for x in all_characters() if x["name"] == name), {})
    return f"【身份】{meta.get('title', '书桌旁的伙伴')}。自然亲切，未知的个人资料不要猜。"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _exam_days(context: dict | None) -> list[dict]:
    if not context:
        return []
    return [e for e in context.get("exams", []) if e.get("days") is not None]


def pick_quote(
    *,
    context: dict | None = None,
    tags: list[str] | None = None,
    exclude: set[str] | None = None,
    rng: random.Random | None = None,
    speaker: str | None = None,
) -> dict:
    """Pick a quote appropriate for the current moment.

    Context supports ``active`` (bool), ``late`` (bool), ``today_seconds`` and
    ``exams`` (each with ``name`` and ``days``).  When ``speaker`` is given,
    prefer that character's own lines (used by the whisper-avatar setting).
    """
    rng = rng or random.Random()
    exclude = exclude or set()
    source_pool = [q for q in QUOTES if not speaker or q["speaker"] == speaker]
    if not source_pool and speaker:
        return {"speaker": speaker, "tags": ["default"], "text": rng.choice([
            "接下来这一页，我陪你慢慢读。", "路标就在前面。把这一小节走完，再休息吧。",
            "要不要把刚才那个难点讲给我听？有时说出来，思路就清楚了。"])}
    if not source_pool:
        source_pool = list(QUOTES)
    now_tags = list(tags or [])
    if context:
        if context.get("late"):
            now_tags.append("night")
        if context.get("active") and context.get("today_seconds", 0) >= 100 * 60:
            now_tags.append("rest")
        if any(0 <= e.get("days", 999) <= 10 for e in _exam_days(context)):
            now_tags.append("exam")
        if not now_tags:
            now_tags.append("default")
    if not now_tags:
        now_tags = ["default", "focus"]

    pool = [q for q in source_pool if any(t in q["tags"] for t in now_tags) and q["text"] not in exclude]
    if not pool:
        pool = [q for q in source_pool if q["text"] not in exclude] or source_pool

    # Exam proximity deserves a tailored line every now and then.
    if context and "exam" in now_tags and rng.random() < 0.45 and not speaker:
        exams = sorted(_exam_days(context), key=lambda x: x["days"])
        if exams:
            e = exams[0]
            days = int(e["days"])
            if days == 0:
                text = f"今天是{e['name']}的日子。深呼吸，检查文具和证件。你已经准备了这么久，现在只需要把会的东西写下来。"
            elif days <= 3:
                text = f"距离{e['name']}只剩 {days} 天了。别开新坑，翻错题、早点睡，让状态站在你这边。"
            else:
                text = f"距离{e['name']}还有 {days} 天。今天不需要惊天动地，只要比昨天多弄懂一道题。"
            return {"speaker": "Black", "tags": ["exam"], "text": text}

    return rng.choice(pool)


def daily_quote(date_key: str) -> dict:
    seed = int(hashlib.sha1(("black-" + date_key).encode("utf-8")).hexdigest()[:12], 16)
    rng = random.Random(seed)
    pool = [q for q in QUOTES if "default" in q["tags"] or "focus" in q["tags"]]
    return rng.choice(pool)


def greeting(now: datetime | None = None, name: str = "") -> str:
    name = name or styles.current["user"]
    now = now or datetime.now()
    h = now.hour
    if h < 5:
        return f"夜还很深，{name}。"
    if h < 9:
        return f"早上好，{name}。"
    if h < 12:
        return f"上午好，{name}。"
    if h < 14:
        return f"午安，{name}。"
    if h < 18:
        return f"下午好，{name}。"
    if h < 23:
        return f"晚上好，{name}。"
    return f"夜深了，{name}。"


def greeting_sub(now: datetime | None = None, active: bool = False) -> str:
    now = now or datetime.now()
    if active:
        return "我正在替你看着计时。专心走你的路，别回头。"
    slot = sum(now.hour >= hour for hour in (5, 11, 14, 18, 23))
    return styles.current["greetings"][slot]


def format_countdown_line(exams: list[dict]) -> str:
    live = [e for e in exams if e.get("days") is not None]
    if not live:
        return "考试日期还没有设定。点开考试卡片，把目标写下来吧。"
    live.sort(key=lambda x: x["days"])
    e = live[0]
    days = int(e["days"])
    if days == 0:
        return f"{e['name']}就在今天。稳住，你可以的。"
    if days < 0:
        return "所有考试都已结束。要不要给自己倒一杯庆祝的茶？"
    return f"最近的一场是{e['name']}，还有 {days} 天。"


def offline_reply(text: str, context: dict | None = None) -> str:
    """A warm, rule-based reply when no API key is configured."""
    text = _clean(text).lower()
    context = context or {}
    exams = context.get("exams", [])
    today = context.get("today_text", "0 分钟")
    active = context.get("active_name")

    speaker = context.get("speaker", "Black")
    from .personas import PROFILES
    profile = PROFILES.get(speaker)
    answers = []
    if "生日" in text and any(w in text for w in ("你", "几月", "哪天", "什么时候", speaker)):
        if profile and profile.birthday:
            suffix = styles.current["dialogues"]["profiles"][speaker].get("birthday_reply", "")
            answers.append(profile.birthday + suffix if suffix else f"我的生日是{profile.birthday}。")
        else:
            answers.append("我的资料里还没写生日。")
    if "计算机网络" in text or "计网" in course_terms(text):
        answers.append("计网，也就是计算机网络，我可以陪你学。入门不难，容易混的是不同层各管什么。"
                       "拿看直播来说，DNS 帮你找服务器地址，IP 负责把数据包送到目的地。")
    if "英超" in text and any(w in text for w in ("今晚", "赛程", "比赛", "今天", "明天")):
        answers.append(context.get("schedule") or "这次没能核实赛程，我就不猜开球时间了。")
    if answers:
        return "\n".join(answers)
    if "几点" in text or "现在时间" in text:
        return "现在是 " + context.get("local_time", datetime.now().strftime("%H:%M:%S"))
    if any(k in text for k in ("进度", "目标", "学了多久")) and context.get("progress"):
        return "今天的手札里记着这些。\n" + "\n".join(context["progress"])
    if any(k in text for k in ("你是谁", "名字", "black")):
        if speaker != "Black":
            return f"我是{speaker}，{profile.identity}。" if profile else f"我是{speaker}。今天由我陪你修习。"
        return "我是 Black，一只住在你书桌边的黑猫。平时替你看时间、记手札，偶尔也说几句鼓励的话。"
    if any(k in text for k in ("累", "困", "难受", "焦虑", "摆烂", "不想学")):
        return "那就先不要逼自己。离开椅子，喝口水，走两分钟。回来之后只学十分钟也可以——我陪你数着。"
    if any(k in text for k in ("考试", "六级", "算法", "复习", "准备")):
        line = format_countdown_line(exams)
        return f"{line} 今天你已经投入 {today}。别一次想完整本书，先挑一个最薄弱的点，把它磨亮。"
    if any(k in text for k in ("开始", "学习", "专注", "计时")):
        if active:
            return f"你正在修习「{active}」。我这边计时没有停，先专心把这一段走完吧。"
        return "那就点一下卡片上的开始键。我会把这段时间记进手札，也会在合适的时候提醒你休息。"
    if any(k in text for k in ("音乐", "歌", "bgm", "听歌")):
        return "去「乐音」页吧。本地曲库里有环境乐，也可以联网找歌。别让选歌比学习还久哦。"
    if any(k in text for k in ("手札", "记录", "总结")):
        return "每天的学习会自动写成一页手札，点左边的「手札」就能看到。计时暂停和退出时，我也会补写。"
    if any(k in text for k in ("谢谢", "爱你", "喜欢")):
        if speaker != "Black":
            return "我也很高兴能与你同行。今天又多了一段值得记下的旅程。"
        return "哼，猫可不是那么好哄的。……不过，尾巴尖轻轻摇了一下，就当没看见吧。"
    if any(k in text for k in ("你好", "在吗", "hi", "hello", "嗨")):
        return f"{greeting(name=context.get('name', styles.current['user']))} 我在。{format_countdown_line(exams)} 要我陪你开始一段专注吗？"
    if any(k in text for k in ("加油", "鼓励", "安慰")):
        q = pick_quote(context=context, speaker=speaker)
        return f"{q['speaker']}：{q['text']}"

    q = pick_quote(context=context, speaker=speaker)
    return (
        "我听见了。现在还没有接入 AI，所以只能用自己的方式回答你——"
        f"但这句话我想认真说：{q['text']} 如果愿意，也可以去设置里填一个兼容 OpenAI 的接口，我就能陪你聊得更远。"
    )
