"""Public Premier League fixtures for a local evening, without forwarding chat text."""
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

import requests

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"


def _day(day):
    response = requests.get(SCOREBOARD, params={"dates": day.strftime("%Y%m%d")}, timeout=(3, 4))
    response.raise_for_status()
    return response.json()["events"]


def match_context(question, now=None):
    if "英超" not in question or not any(s in question for s in ("今晚", "今夜", "明晚", "今天晚上")):
        return ""
    now = now or datetime.now().astimezone()
    start = now.replace(hour=18, minute=0, second=0, microsecond=0)
    if "明晚" in question:
        start += timedelta(days=1)
    end = start + timedelta(hours=12)
    # ESPN calendar dates can differ from the local date. Filter by exact kickoff after merging.
    days = [start.date() + timedelta(days=i) for i in (-1, 0, 1)]
    matches = set()
    incomplete = False
    with ThreadPoolExecutor(max_workers=3) as pool:
        for job in [pool.submit(_day, day) for day in days]:
            try:
                for event in job.result():
                    kickoff = datetime.fromisoformat(event["date"].replace("Z", "+00:00")).astimezone(now.tzinfo)
                    if start <= kickoff < end:
                        state = event["status"]["type"]["name"]
                        status = {
                            "STATUS_FULL_TIME": "已结束", "STATUS_IN_PROGRESS": "进行中",
                            "STATUS_POSTPONED": "延期", "STATUS_CANCELED": "取消",
                            "STATUS_SCHEDULED": "未开赛",
                        }.get(state, "")
                        away, sep, home = event["name"].partition(" at ")
                        teams = f"{home} vs {away}" if sep else away
                        matches.add(f"{kickoff:%m-%d %H:%M} {teams} {status}".strip())
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                incomplete = True
    if not matches:
        return ""
    disclaimer = "（部分日期未能核实）" if incomplete else ""
    return (
        f"英超 · 本地时间 UTC{start:%z} · {start:%Y-%m-%d} 18:00 至次日 06:00{disclaimer}\n"
        + "\n".join(sorted(matches))
        + f"\n来源 ESPN https://www.espn.com/soccer/schedule/_/date/{start:%Y%m%d}/league/eng.1\n"
    )
