"""Permanent awards and aggregate progress. No sequence of presses is retained."""

from dataclasses import dataclass, field
from datetime import date
from string import ascii_uppercase

from .keys import KEYS

RULES_VERSION = 1
TOTAL_TARGET = 100_000
DAYS_TARGET = 30
SINGLE_KEY_TARGET = 10_000
LETTERS = frozenset(k.key_id for k in KEYS if len(k.label) == 1 and k.label in ascii_uppercase)
ARROWS = frozenset(k.key_id for k in KEYS if k.label in {"Up", "Down", "Left", "Right"})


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
)
BADGE_IDS = {badge.id for badge in BADGES}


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
        self.days.add(day)
        if key in LETTERS:
            self.letters.add(key)
        if key in ARROWS:
            self.arrows.add(key)
        if len(self.unlocks) < len(BADGES):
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
                "letters": sorted(self.letters), "arrow_day": self.arrow_day, "arrows": sorted(self.arrows)}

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
        return cls({r["achievement_id"]: Earned(r["earned_day"], r["earned_minute"]) for r in snapshot["unlocks"]},
                   p["total"], dict(p["key_totals"]), set(p["active_days"]), set(p["letters"]),
                   p["arrow_day"], set(p["arrows"]))
