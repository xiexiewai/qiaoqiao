"""Permanent awards and aggregate progress. No sequence of presses is retained."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from string import ascii_uppercase

from .keys import KEYS

RULES_VERSION = 2
TOTAL_TARGET = 100_000
DAYS_TARGET = 30
SINGLE_KEY_TARGET = 10_000
LETTERS = frozenset(k.key_id for k in KEYS if len(k.label) == 1 and k.label in ascii_uppercase)
ARROWS = frozenset(k.key_id for k in KEYS if k.label in {"Up", "Down", "Left", "Right"})
ENTER_KEYS = frozenset(k.key_id for k in KEYS if k.label == "Enter")
SHIFT_KEYS = frozenset(k.key_id for k in KEYS if k.label in {"Shift L", "Shift R"})
DIGIT_GROUPS = tuple(tuple(k.key_id for k in KEYS if k.label == str(i)) for i in range(10))
DIGIT_KEYS = frozenset(key for group in DIGIT_GROUPS for key in group)


@dataclass(frozen=True)
class Badge:
    id: str
    name: str
    description: str
    method: str


BADGES = (
    Badge("first_press", "初次见面", "你好呀！很高兴认识你~", "首次在敲敲中留下 1 次有效敲击。"),
    Badge("echoes", "十万次回响", "这一刻，掌声归你。", "所有物理按键的敲击次数累计达到 100,000 次。"),
    Badge("thirty_days", "三十日，常相见", "你来啦。老位置，给你留着呢。",
          "累计有 30 个不同的自然日留下过有效敲击，无需连续。"),
    Badge("alphabet", "字母表集齐了", "想写点什么？故事的开头交给你。",
          "A 到 Z 的 26 个物理字母键，每个都至少敲击过 1 次。"),
    Badge("old_friend", "老搭档", "这么有默契，想必是位老朋友。",
          "首次有任意一个物理键的累计敲击次数达到 10,000 次。"),
    Badge("four_letters", "四方来信", "展信愉快。远方也有人惦记着你。",
          "在同一个自然日内，分别敲击过上、下、左、右四个方向键。"),
    Badge("new_line", "另起一行", "后来呢？我还想听。",
          "回车键累计敲击 5,000 次，主键区和小键盘回车合计。"),
    Badge("corner_shop", "街角杂货铺", "门铃一响，老板把收音机调小了些。",
          "数字 0 至 9 各累计敲击 200 次，同一数字的主键区与小键盘次数合计。"),
    Badge("neighbors", "左右邻居", "原来，你那边也亮着灯。",
          "左 Shift 和右 Shift 各累计敲击 500 次。"),
    Badge("seven_colors", "一周七色", "这张彩色玻璃，送给来串门的你。",
          "星期一至星期日各集齐 8 个有过有效敲击的自然日，可以跨周累计。"),
    Badge("postmarks", "隔月邮戳", "昨天寄出的信，今天就到了。",
          "累计 6 次在月末及紧接着的下月初一都有有效敲击，月份可间断，跨年也算。"),
    Badge("four_seasons", "四季有座", "靠窗的老位置，一直给你留着。",
          "春（3 至 5 月）、夏（6 至 8 月）、秋（9 至 11 月）、冬（12 至 2 月）各有 1 个活跃日，可跨年。"),
)
BADGE_IDS = {badge.id for badge in BADGES}
LEGACY_BADGE_IDS = {"first_press", "echoes", "thirty_days", "alphabet", "old_friend", "four_letters"}


def keyboard_awards(totals: dict[str, int], key: str | None = None) -> Iterator[str]:
    if key is None or key in ENTER_KEYS:
        if sum(totals.get(k, 0) for k in ENTER_KEYS) >= 5_000:
            yield "new_line"
    if key is None or key in SHIFT_KEYS:
        if all(totals.get(k, 0) >= 500 for k in SHIFT_KEYS):
            yield "neighbors"
    if key is None or key in DIGIT_KEYS:
        if all(sum(totals.get(k, 0) for k in group) >= 200 for group in DIGIT_GROUPS):
            yield "corner_shop"


@dataclass
class CalendarProgress:
    weekdays: list[int] = field(default_factory=lambda: [0] * 7)
    month_pairs: int = 0
    seasons: set[int] = field(default_factory=set)

    def add(self, day: date, seen: set[str]) -> None:
        self.weekdays[day.weekday()] += 1
        self.seasons.add(day.month % 12 // 3)
        # Either half can arrive last if the local clock moves back.
        if day.day == 1 and day > date.min:
            self.month_pairs += (day - timedelta(days=1)).isoformat() in seen
        elif day.day >= 28 and day < date.max:
            tomorrow = day + timedelta(days=1)
            self.month_pairs += tomorrow.day == 1 and tomorrow.isoformat() in seen

    def awards(self) -> Iterator[str]:
        if min(self.weekdays) >= 8:
            yield "seven_colors"
        if self.month_pairs >= 6:
            yield "postmarks"
        if len(self.seasons) == 4:
            yield "four_seasons"

    def snapshot(self) -> dict:
        return {"weekdays": self.weekdays.copy(), "month_pairs": self.month_pairs, "seasons": sorted(self.seasons)}


@dataclass(frozen=True)
class Earned:
    day: str
    minute: str | None = None

    def rank(self) -> tuple:
        return self.day, self.minute is None, self.minute or ""

    def display(self) -> str:
        return f"{self.day} {self.minute}" if self.minute else self.day


@dataclass
class Album:
    unlocks: dict[str, Earned] = field(default_factory=dict)
    total: int = 0
    key_totals: dict[str, int] = field(default_factory=dict)
    days: set[str] = field(default_factory=set)
    letters: set[str] = field(default_factory=set)
    arrow_day: str | None = None
    arrows: set[str] = field(default_factory=set)
    calendar: CalendarProgress = field(default_factory=CalendarProgress)

    def merge(self, unlocks: dict[str, Earned]) -> None:
        for key, earned in unlocks.items():
            if key not in self.unlocks or earned.rank() < self.unlocks[key].rank():
                self.unlocks[key] = earned

    def align(self, day: str, counts: dict) -> None:
        if self.arrow_day != day:
            self.arrow_day = day
            self.arrows = {key for key in ARROWS if counts.get((day, key), 0) > 0}

    def _add(self, day: str, key: str, count: int, minute: str | None) -> None:
        self.total += count
        self.key_totals[key] = self.key_totals.get(key, 0) + count
        if day not in self.days:
            self.calendar.add(date.fromisoformat(day), self.days)
            self.days.add(day)
            for badge in self.calendar.awards():
                if badge not in self.unlocks:
                    self.unlocks[badge] = Earned(day, minute)
        if key in LETTERS:
            self.letters.add(key)
        if key in ARROWS:
            self.arrows.add(key)
        if len(self.unlocks) < len(BADGES):
            for badge in keyboard_awards(self.key_totals, key):
                if badge not in self.unlocks:
                    self.unlocks[badge] = Earned(day, minute)
            for badge, reached in (
                ("first_press", True), ("echoes", self.total >= TOTAL_TARGET),
                ("thirty_days", len(self.days) >= DAYS_TARGET), ("alphabet", self.letters == LETTERS),
                ("old_friend", self.key_totals[key] >= SINGLE_KEY_TARGET), ("four_letters", self.arrows == ARROWS),
            ):
                if reached and badge not in self.unlocks:
                    self.unlocks[badge] = Earned(day, minute)

    def press(self, day: str, key: str, minute: str | None, counts: dict) -> None:
        self.align(day, counts)
        self._add(day, key, 1, minute)

    @classmethod
    def rebuild(cls, counts: dict, today: date | None = None) -> "Album":
        album = cls()
        for (day, key), value in sorted(counts.items()):
            if value > 0:
                if day != album.arrow_day:
                    album.arrow_day = day
                    album.arrows.clear()
                album._add(day, key, value, None)
        album.align((today or date.today()).isoformat(), counts)
        return album

    def progress(self) -> dict:
        return {"total": self.total, "key_totals": self.key_totals.copy(), "active_days": sorted(self.days),
                "letters": sorted(self.letters), "arrow_day": self.arrow_day, "arrows": sorted(self.arrows),
                "calendar": self.calendar.snapshot()}

    def snapshot(self) -> dict:
        return {
            "rules_version": RULES_VERSION,
            "unlocks": [{"achievement_id": key, "earned_day": value.day, "earned_minute": value.minute}
                        for key, value in sorted(self.unlocks.items())],
            "progress": self.progress(),
        }

    @classmethod
    def from_snapshot(cls, snapshot: dict) -> "Album":
        """Caller has validated the backup or read an application-owned snapshot."""
        p = snapshot["progress"]
        c = p["calendar"]
        return cls({r["achievement_id"]: Earned(r["earned_day"], r["earned_minute"]) for r in snapshot["unlocks"]},
                   p["total"], dict(p["key_totals"]), set(p["active_days"]), set(p["letters"]),
                   p["arrow_day"], set(p["arrows"]),
                   CalendarProgress(list(c["weekdays"]), c["month_pairs"], set(c["seasons"])))
