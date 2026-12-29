"""Calendar-month aggregates and local, evidence-based notes for the offline report."""

from collections import Counter
from dataclasses import dataclass
from datetime import date

from .achievements import LETTERS
from .core import Counts, IntradayCounts, SLOTS_PER_DAY, date_range, move_date
from .keys import key_name

Story = tuple[str, str]  # Optional title, then the supporting observation.
REVIEW_OPEN_DAYS = 5
TIME_WINDOWS = {
    "夜间钢琴演奏家": range(38, 48),
    "午夜独奏家": range(0, 10),
    "清晨序曲": range(10, 20),
    "午后演奏家": range(24, 34),
}


@dataclass(frozen=True)
class MonthlyReview:
    month: date
    total: int
    previous: int
    average: int
    active: int
    peak_day: date | None
    days: tuple[int, ...]
    keys: dict[str, int]
    weekdays: tuple[int, ...]
    slots: tuple[int, ...]
    stories: dict[str, Story]
    headline: str


def review_month(today: date) -> date | None:
    """Return the previous month's first day during the local export window."""
    first = today.replace(day=1)
    return move_date(first, "month", -1) if today.day <= REVIEW_OPEN_DAYS and first > date.min else None


def review_progress(today: date) -> float:
    """Fill from the first closed day until the next month's opening."""
    if today.day <= REVIEW_OPEN_DAYS:
        return 1.0
    _, end = date_range("month", today)
    return (today.day - REVIEW_OPEN_DAYS - 1) / (end.day - REVIEW_OPEN_DAYS)


def _mean(values: tuple[int, ...]) -> int:
    # Round half up without losing precision for large imported counts.
    return (sum(values) + len(values) // 2) // len(values)


def build_review(month: date, counts: Counts, intraday: IntradayCounts) -> MonthlyReview:
    """Read the captured aggregates once. Missing dates count as zero only in this report."""
    month, end = date_range("month", month)
    start = month.isoformat()
    lower = move_date(month, "month", -1).isoformat() if month > date.min else start
    days_in_month = {month.replace(day=n).isoformat(): 0 for n in range(1, end.day + 1)}
    by_key = Counter()
    previous = 0
    for (day, key), count in counts.items():
        if lower <= day < start:
            previous += count
        elif day in days_in_month and count:
            days_in_month[day] += count
            by_key[key] += count

    keys = dict(sorted(by_key.items(), key=lambda pair: (-pair[1], pair[0])))
    days = tuple(days_in_month.values())
    total = sum(days)
    active = sum(n > 0 for n in days)
    peak_day = month.replace(day=days.index(max(days)) + 1) if total else None
    groups = tuple(days[(i - month.weekday()) % 7::7] for i in range(7))
    weekdays = tuple(map(_mean, groups))
    per_day = [tuple(intraday.get((day, i), 0) for i in range(SLOTS_PER_DAY)) for day in days_in_month]
    slots = tuple(map(sum, zip(*per_day)))

    stories = {}
    headline = ""
    if total:
        # Alternate phrasing by calendar month, independently of dict order or time of export.
        variant = (month.year + month.month) % 2
        stories = {
            "daily": _daily(days, active, variant),
            "calendar": _calendar(days, active, variant),
            "key": _keyboard(keys, total, active, variant),
            "rank": _ranking(keys, total, active, variant),
            "weekday": _weekday(groups, weekdays, active, variant),
            "slot": _time_of_day(days, per_day, slots, active, variant),
        }
        priority = ("slot", "calendar", "key", "rank", "weekday", "daily")
        headline = next((stories[k][0] for k in priority if stories[k][0]), "")
    return MonthlyReview(month, total, previous, _mean(days), active, peak_day, days,
                         keys, weekdays, slots, stories, headline)


def _daily(days: tuple[int, ...], active: int, variant: int) -> Story:
    peak, total = max(days), sum(days)
    if active < 5 or total < len(days):
        return "", f"本月有 {active} 天留下敲击，单日最多 {peak:,} 次。"
    if peak * 4 >= total and days.count(peak) == 1:
        day = days.index(peak) + 1
        return "爆发型选手", (f"{day} 日敲了 {peak:,} 次，占全月的 {peak / total:.1%}。",
                         f"最热闹的是 {day} 日，一天就敲了 {peak:,} 次。")[variant]
    middle = len(days) // 2
    before, after = days[:middle], days[middle:]
    # Compare rates before display rounding, including odd-length months.
    first, last = _mean(before), _mean(after)
    a, b = sum(before) * len(after), sum(after) * len(before)
    if max(a, b) * 100 < min(a, b) * 115:
        title = "平稳演奏家"
    elif first != last:
        title = "渐入佳境" if last > first else "开场高音"
    else:
        title = ""
    return title, (f"前半月日均 {first:,} 次，后半月日均 {last:,} 次。",
                   f"从 {middle + 1} 日起日均 {last:,} 次，此前日均 {first:,} 次。")[variant]


def _calendar(days: tuple[int, ...], active: int, variant: int) -> Story:
    if active == len(days):
        return "全勤演奏家", (f"整整 {active} 天，每天都有敲击声。",
                         f"从 1 日到 {active} 日，日历上的每一格都亮了。")[variant]
    run = longest = end = 0
    for day, count in enumerate(days, 1):
        run = run + 1 if count else 0
        if run > longest:
            longest, end = run, day
    if longest < 3:
        return "", f"本月有 {active} 天使用键盘，最长连续 {longest} 天。"
    start = end - longest + 1
    label = "零一二三四五六七八九十"[longest] if longest <= 10 else str(longest)
    return f"{label}天连奏", (f"{start} 至 {end} 日，连续敲了 {longest} 天。",
                           f"最长的一段连奏从 {start} 日持续到 {end} 日。")[variant]


def _keyboard(keys: dict[str, int], total: int, active: int, variant: int) -> Story:
    if active >= 5:
        pad = sum(n for key, n in keys.items() if key_name(key).startswith("Num "))
        if pad * 5 >= total:
            return "数字魔法师", (f"数字小键盘响了 {pad:,} 次，占全月的 {pad / total:.1%}。",
                             f"全月 {pad / total:.1%} 的敲击在数字小键盘上，共 {pad:,} 次。")[variant]
        letters = [k for k in keys if k in LETTERS]
        if len(letters) >= 2 and (len(letters) == 2 or keys[letters[1]] > keys[letters[2]]):
            a, b = letters[:2]
            names = f"{key_name(a)} 和 {key_name(b)}"
            pair = keys[a] + keys[b]
            for side, group in (("左", "QWERTASDFGZXCVB"), ("右", "YUIOPHJKLNM")):
                if key_name(a) in group and key_name(b) in group:
                    return side + "侧双星", (
                        f"字母区{side}侧的 {names} 合计 {pair:,} 次，占全月的 {pair / total:.1%}。",
                        f"最常敲的两个字母键都在{side}侧，{names} 一共响了 {pair:,} 次。",
                    )[variant]
        if len(keys) >= 80:
            return "键盘探索家", (f"这个月有 {len(keys)} 个不同的物理键被你敲响。",
                             f"算上所有键区，你一共用过 {len(keys)} 个物理键。")[variant]
    return "", f"算上所有键区，本月用过 {len(keys)} 个物理键。"


def _ranking(keys: dict[str, int], total: int, active: int, variant: int) -> Story:
    top = list(keys.items())[:5]
    key, n = top[0]
    if active >= 5 and (len(top) == 1 or n > top[1][1]):
        name = key_name(key)
        if name == "Space" and len(top) >= 3:
            (_, second), (_, third) = top[1:3]
            if n > second + third:
                return "空格键独奏", (f"空格键比第二、三名加起来还多响了 {n - second - third:,} 次。",
                                  f"空格键响了 {n:,} 次，第二、三名合计 {second + third:,} 次。")[variant]
        if name == "Enter":
            return "回车指挥官", (f"主键区的回车键以 {n:,} 次排在第一。",
                             f"主键区回车键领跑，贡献了全月 {n / total:.1%} 的敲击。")[variant]
        if name == "Backspace" and n * 10 >= total:
            return "退格修正师", (f"退格键响了 {n:,} 次，占全月的 {n / total:.1%}。",
                             f"最常用的键是退格键，累计敲了 {n:,} 次。")[variant]
    return "", f"榜上 {len(top)} 个按键合计敲了 {sum(n for _, n in top):,} 次。"


def _weekday(groups: tuple[tuple[int, ...], ...], means: tuple[int, ...],
             active: int, variant: int) -> Story:
    weekdays = sum(groups[:5], ())
    weekend = groups[5] + groups[6]
    if active < 5 or sum(weekdays) + sum(weekend) < len(weekdays) + len(weekend):
        return "", f"周一至周五共 {sum(weekdays):,} 次，周末共 {sum(weekend):,} 次。"
    work, rest = _mean(weekdays), _mean(weekend)
    summary = f"周一至周五日均 {work:,} 次，周末日均 {rest:,} 次。"
    a, b = sum(weekdays) * len(weekend), sum(weekend) * len(weekdays)
    if work != rest and max(a, b) * 4 >= min(a, b) * 5:
        title = "周末狂想曲" if rest > work else "工作日主场"
        return title, (summary, f"周末平均每天敲 {rest:,} 次，周一到周五则是 {work:,} 次。")[variant]
    peak = max(means)
    best = means.index(peak)
    if means.count(peak) == 1 and sum(n > 0 for n in groups[best]) >= 2:
        name = "周" + "一二三四五六日"[best]
        return name + "领奏", (f"{name}日均 {peak:,} 次，位居一周之首。",
                             f"平均每天敲得最多的是{name}，达到 {peak:,} 次。")[variant]
    return "", summary


def _time_of_day(days: tuple[int, ...], per_day: list[tuple[int, ...]], slots: tuple[int, ...],
                 active: int, variant: int) -> Story:
    known = sum(slots)
    if not known:
        return "", "本月暂无分时统计数据。"
    if any(sum(row) != n for row, n in zip(per_day, days)):
        return "", f"仅展示已知时段的 {known:,} 次敲击。"
    if active >= 5:
        for title, window in TIME_WINDOWS.items():
            span = slice(window.start, window.stop)
            count = sum(slots[span])
            if count * 10 < known * 3 or sum(any(row[span]) for row in per_day) < 2:
                continue
            period = f"{clock_label(span.start)} 至 {clock_label(span.stop)}"
            note = (f"{period} 共敲了 {count:,} 次，约占全月的 {count / known:.1%}。",
                    f"全月约 {count / known:.1%} 的敲击在 {period}，共 {count:,} 次。")[variant]
            peak = max(slots[span])
            if slots[span].count(peak) == 1:
                i = slots.index(peak, span.start, span.stop)
                note += f"其中 {clock_label(i)} 至 {clock_label(i + 1)} 最热闹，累计 {peak:,} 次。"
            return title, note
    return "", f"按半小时合并后，共有 {sum(n > 0 for n in slots)} 个时段留下敲击。"


def clock_label(slot: int) -> str:
    return f"{slot // 2:02}:{slot % 2 * 30:02}"
