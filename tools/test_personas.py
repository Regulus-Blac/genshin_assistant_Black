"""Exercise the mixed question without real credentials, internet or user history."""
import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from black import ai, content, deepseek_web, fixtures  # noqa: E402
from black.personas import PROFILES  # noqa: E402

QUESTION = "你的生日是什么时候呀，以及你会计网吗？这门课好学吗？今晚英超比赛有哪些呀，我学一会去看比赛了"
CTX = {"speaker": "沃雅妮莎", "local_time": "2025-08-16 17:00:00 UTC+0900"}


def profiles():
    gallery = json.loads((ROOT / "assets/gallery.json").read_text("utf8"))
    from black.aliases import ALIASES, nickname
    assert ALIASES.keys() == PROFILES.keys() - {"Black"}
    assert all(c["title"] == nickname(c["name"]) for c in gallery["characters"])
    assert len(set(p.voice for p in PROFILES.values())) == len(PROFILES)
    for name, entry in PROFILES.items():
        if name != "Black":
            datetime.strptime("2000年" + entry.birthday, "%Y年%m月%d日")
            assert entry.birthday in content.offline_reply("你的生日是哪天", {"speaker": name})
    assert PROFILES["钟离"].birthday == "12月31日"
    assert ai.wants_search(QUESTION)
    assert ai.wants_search("最新消息") and not ai.wants_search("讲讲传输层")
    assert not ai.wants_search(QUESTION, "off")
    assert not ai.wants_search("不要联网，今天有什么比赛", "always")
    assert not content.course_terms("会计网课在哪上")
    prompt = ai.build_web_prompt(CTX, [], QUESTION, search=True)
    assert all(x in prompt for x in ("3月29日", "剧团首席女高音", "水妖", "计算机网络", "逐一回应", "UTC+0900"))
    assert "潮声会记得" not in prompt and "项目说明" not in prompt
    assert "计算机网络" in ai.build_system_prompt(CTX, QUESTION)
    assert "3月29日" not in ai.build_system_prompt({"speaker": "钟离"}, QUESTION)


def schedule():
    now = datetime.fromisoformat("2025-08-16T17:00:00+09:00")
    def game(time):
        return {"date": time, "name": "A at B", "status": {"type": {"name": "STATUS_SCHEDULED"}}}
    events = [game("2025-08-16T08:59Z"), game("2025-08-16T16:30Z"), game("2025-08-16T21:00Z")]
    with patch.object(fixtures, "_day", return_value=events):
        extra = fixtures.match_context(QUESTION, now)
        assert "08-17 01:30 B vs A" in extra and extra.count("B vs A") == 1
    with patch.object(fixtures, "_day", side_effect=KeyError):
        assert not fixtures.match_context(QUESTION, now)
    fallback = ai.offline_reply_for(QUESTION, dict(CTX, schedule=extra))
    assert all(x in fallback for x in ("3月29日", "计算机网络", "08-17 01:30"))
    for enabled, auto in [(True, True), (True, False), (False, False)]:
        with patch.object(fixtures, "match_context", return_value=extra) as scores, \
             patch.object(deepseek_web, "web_chat", return_value="已收到") as provider:
            worker = ai.WebChatWorker("dummy", "测试", search=enabled, question=QUESTION, auto_search=auto)
            worker.run()
            assert scores.called == enabled
            assert ("B vs A" in provider.call_args.args[1]) == enabled
            assert provider.call_args.kwargs["search"] == (enabled and not auto)


def streaming():
    chunks = [
        {"p": "response/fragments", "o": "APPEND", "v": [{"type": "SEARCH", "content": "搜索列表"}]},
        {"p": "response/fragments/-1/content", "v": "搜索细节"},
        {"p": "response", "o": "BATCH", "v": [
            {"p": "fragments", "o": "APPEND", "v": [{"type": "RESPONSE", "content": "生日"}]},
            {"p": "fragments/-1/content", "v": "是3月29日。"},
            {"p": "status", "v": "FINISHED"},
        ]},
    ]
    assert deepseek_web._consume_completion("data: " + json.dumps(c) for c in chunks) == "生日是3月29日。"


if __name__ == "__main__":
    profiles()
    schedule()
    streaming()
    print("OK")
