"""Portable, versioned backups of daily aggregates, without device preferences."""

import hashlib
import hmac
import json
import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from . import __version__
from .achievements import (
    ARROWS, BADGE_IDS, DAYS_TARGET, LEGACY_BADGE_IDS, LETTERS, RULES_VERSION, SINGLE_KEY_TARGET, TOTAL_TARGET,
    Album, CalendarProgress, Earned, keyboard_awards,
)
from .core import SLOTS_PER_DAY, Counts, IntradayCounts

FORMAT = "qiaoqiao-backup"
FORMAT_VERSION = 3
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_COUNT = 2**63 - 1
MIN_DAY = date(1900, 1, 1)
KEY_PATTERN = re.compile(r"(?:e[01]_)?[0-7][0-9a-f]")


@dataclass(frozen=True)
class Backup:
    start: date | None
    end: date | None
    counts: Counts
    app_version: str
    exported_at: str
    achievements: dict | None = None
    intraday: IntradayCounts = field(default_factory=dict)

    def select(self, start: date | None, end: date | None) -> Counts:
        if start is None and end is None and self.start is None and self.achievements is not None:
            return {}
        if self.start is None or start is None or end is None or not self.start <= start <= end <= self.end:
            raise ValueError("导入日期必须位于备份文件的范围内。")
        return select_counts(self.counts, start, end)


def select_counts[K](counts: dict[tuple[str, K], int], start: date, end: date) -> dict[tuple[str, K], int]:
    lower, upper = start.isoformat(), end.isoformat()
    return {key: value for key, value in counts.items() if lower <= key[0] <= upper}


def _day(value: object) -> date:
    if not isinstance(value, str):
        raise ValueError("日期必须使用 YYYY-MM-DD 格式。")
    try:
        result = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("备份包含无效日期。") from error
    if value != result.isoformat() or result < MIN_DAY:
        raise ValueError("日期必须使用 YYYY-MM-DD 格式，且不早于 1900-01-01。")
    return result


def _canonical(payload: dict) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _checksum(payload: dict) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _unique_object(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("备份包含重复字段。")
        result[key] = value
    return result


def validate_unlocks(rows: object) -> set[str]:
    if not isinstance(rows, list):
        raise ValueError("成就记录必须是数组。")
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"achievement_id", "earned_day", "earned_minute"}:
            raise ValueError("成就记录字段无效。")
        key, minute = row["achievement_id"], row["earned_minute"]
        if not isinstance(key, str) or key not in BADGE_IDS or key in ids:
            raise ValueError("成就标识无效或重复。")
        _day(row["earned_day"])
        if minute is not None and (not isinstance(minute, str)
                                   or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", minute)):
            raise ValueError("成就时间必须精确到分钟或仅保留日期。")
        ids.add(key)
    return ids


def _validate_album(album: object, counts: Counts) -> None:
    if not isinstance(album, dict) or set(album) != {"rules_version", "unlocks", "progress"}:
        raise ValueError("完整换机备份缺少成就数据。")
    version = album["rules_version"]
    if type(version) is not int or version not in (1, RULES_VERSION):
        raise ValueError("不支持此成就规则版本，请使用兼容版本的敲敲。")
    ids = validate_unlocks(album["unlocks"])
    if version == 1 and not ids <= LEGACY_BADGE_IDS:
        raise ValueError("成就标识与规则版本不一致。")
    progress = album["progress"]
    fields = {"total", "key_totals", "active_days", "letters", "arrow_day", "arrows"}
    if version == RULES_VERSION:
        fields.add("calendar")
    if not isinstance(progress, dict) or set(progress) != fields:
        raise ValueError("成就进度字段无效。")
    arrow_day = _day(progress["arrow_day"]).isoformat()
    # Cross-check aggregate evidence without replaying presses or reconstructing award dates.
    totals, days, daily_arrows = {}, set(), {}
    calendar = CalendarProgress()
    for (day, key), value in counts.items():
        if value:
            totals[key] = totals.get(key, 0) + value
            if day not in days:
                if version == RULES_VERSION:
                    calendar.add(date.fromisoformat(day), days)
                days.add(day)
            if key in ARROWS:
                daily_arrows.setdefault(day, set()).add(key)
    total = sum(totals.values())
    letters = LETTERS.intersection(totals)
    declared = progress["key_totals"]
    if (type(progress["total"]) is not int or progress["total"] != total
            or not isinstance(declared, dict) or any(type(n) is not int for n in declared.values())
            or declared != totals):
        raise ValueError("成就累计进度与统计记录不一致。")
    for name, expected in (("active_days", days), ("letters", letters),
                           ("arrows", daily_arrows.get(arrow_day, set()))):
        values = progress[name]
        if (not isinstance(values, list) or len(values) != len(expected)
                or any(not isinstance(v, str) for v in values) or set(values) != expected):
            raise ValueError("成就集合进度与统计记录不一致。")
    required = {"first_press": total > 0, "echoes": total >= TOTAL_TARGET, "thirty_days": len(days) >= DAYS_TARGET,
                "alphabet": letters == LETTERS, "old_friend": max(totals.values(), default=0) >= SINGLE_KEY_TARGET,
                "four_letters": any(keys == ARROWS for keys in daily_arrows.values())}
    if version == RULES_VERSION:
        # JSON distinguishes booleans from integers, unlike Python container equality.
        if _canonical(progress["calendar"]) != _canonical(calendar.snapshot()):
            raise ValueError("日历成就进度与统计记录不一致。")
        required.update(dict.fromkeys(keyboard_awards(totals), True))
        required.update(dict.fromkeys(calendar.awards(), True))
    if any(reached and key not in ids for key, reached in required.items()):
        raise ValueError("备份缺少统计已达成的徽章。")
    if not counts and not ids:
        raise ValueError("完整备份没有可恢复的统计或徽章。")


def _parse_intraday(rows: object, counts: Counts) -> IntradayCounts:
    if not isinstance(rows, list):
        raise ValueError("分时统计记录必须是数组。")
    remaining = Counter()
    for (day, _), count in counts.items():
        remaining[day] += count
    slots: IntradayCounts = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"day", "slot", "count"}:
            raise ValueError("分时统计记录格式无效。")
        day, slot, count = row["day"], row["slot"], row["count"]
        _day(day)
        if day not in remaining or type(slot) is not int or not 0 <= slot < SLOTS_PER_DAY:
            raise ValueError("分时统计缺少对应的每日记录或时段编号无效。")
        if (day, slot) in slots:
            raise ValueError("分时统计包含重复时段。")
        # An upgrade or legacy import can leave some daily presses unattributed.
        if type(count) is not int or not 0 <= count <= min(MAX_COUNT, remaining[day]):
            raise ValueError("分时敲击次数无效或超过当天总数。")
        remaining[day] -= count
        slots[day, slot] = count
    return slots


def _parse(payload: object) -> Backup:
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("这不是敲敲备份文件。")
    fmt = payload.get("format_version")
    if type(fmt) is not int or fmt not in (1, 2, 3):
        raise ValueError("不支持此备份格式版本，请使用兼容版本的敲敲。")
    required = {"format", "format_version", "app_version", "exported_at", "date_range", "daily_counts", "checksum"}
    if fmt == 3:
        required.update(("kind", "intraday_counts"))
        if payload.get("kind") not in ("full", "range"):
            raise ValueError("无法识别备份类型。")
    full = fmt == 2 or (fmt == 3 and payload["kind"] == "full")
    if full:
        required.update(("kind", "achievements"))
        if payload.get("kind") != "full":
            raise ValueError("无法识别完整备份类型。")
    if set(payload) != required:
        raise ValueError("备份字段不完整或包含当前格式不支持的字段。")
    span = payload["date_range"]
    start = end = None
    if isinstance(span, dict) and set(span) == {"start", "end"}:
        start, end = _day(span["start"]), _day(span["end"])
    elif not full or span is not None:
        raise ValueError("备份必须明确声明起止日期。")
    if start is not None and start > end:
        raise ValueError("备份起始日期不能晚于结束日期。")
    version, stamp = payload["app_version"], payload["exported_at"]
    if not isinstance(version, str) or not version or len(version) > 64:
        raise ValueError("备份的应用版本无效。")
    try:
        if not isinstance(stamp, str) or len(stamp) > 64:
            raise ValueError()
        if datetime.fromisoformat(stamp).utcoffset() is None:
            raise ValueError()
    except ValueError as error:
        raise ValueError("备份导出时间必须包含时区。") from error
    rows = payload["daily_counts"]
    if not isinstance(rows, list):
        raise ValueError("备份统计记录必须是数组。")
    counts: Counts = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"day", "key_id", "count"}:
            raise ValueError("备份中的统计记录格式无效。")
        day = _day(row["day"])
        key_id, count = row["key_id"], row["count"]
        if start is None or not start <= day <= end:
            raise ValueError("备份记录超出了声明的日期范围。")
        # Accept physical scan IDs outside the displayed layouts as well.
        if not isinstance(key_id, str) or KEY_PATTERN.fullmatch(key_id) is None:
            raise ValueError("备份包含无效的物理键标识。")
        if type(count) is not int or not 0 <= count <= MAX_COUNT:
            raise ValueError("敲击次数必须是 SQLite 可保存的非负整数。")
        identity = (row["day"], key_id)
        if identity in counts:
            raise ValueError("备份包含重复的日期与物理键记录。")
        counts[identity] = count
    checksum = payload["checksum"]
    if (not isinstance(checksum, dict) or set(checksum) != {"algorithm", "value"}
            or checksum["algorithm"] != "sha256"
            or not isinstance(checksum["value"], str)
            or re.fullmatch(r"[0-9a-f]{64}", checksum["value"]) is None):
        raise ValueError("备份缺少有效的 SHA-256 校验和。")
    content = {key: value for key, value in payload.items() if key != "checksum"}
    if not hmac.compare_digest(checksum["value"], _checksum(content)):
        raise ValueError("备份校验失败，文件可能已损坏或被修改。")
    intraday = _parse_intraday(payload["intraday_counts"], counts) if fmt == 3 else {}
    album = payload.get("achievements")
    if full:
        if (start, end) != _extent(counts):
            raise ValueError("完整备份的日期范围必须与记录首尾一致。")
        _validate_album(album, counts)
        if album["rules_version"] == 1:
            upgraded = Album.rebuild(counts)
            upgraded.merge({r["achievement_id"]: Earned(r["earned_day"], r["earned_minute"])
                            for r in album["unlocks"]})
            album = upgraded.snapshot()
    return Backup(start, end, counts, version, stamp, album, intraday)


def read_backup(path: Path) -> Backup:
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("备份文件超过 64 MiB，请按更小日期范围导出。")
    try:
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object)
        return _parse(payload)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("无法读取备份，请选择有效的 UTF-8 JSON 文件。") from error


def _extent(counts: Counts) -> tuple[date | None, date | None]:
    if not counts:
        return None, None
    return date.fromisoformat(min(counts)[0]), date.fromisoformat(max(counts)[0])


def write_backup(path: Path, counts: Counts, start: date | None, end: date | None,
                 achievements: dict | None = None, intraday: IntradayCounts | None = None) -> Path:
    """Called in the persistence worker with a detached in-memory snapshot."""
    if achievements is not None:
        start, end = _extent(counts)
    else:
        counts = select_counts(counts, start, end)
        intraday = select_counts(intraday or {}, start, end)
    payload = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "kind": "full" if achievements is not None else "range",
        "app_version": __version__,
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "date_range": {"start": start.isoformat(), "end": end.isoformat()} if start else None,
        "daily_counts": [
            {"day": day, "key_id": key, "count": count}
            for (day, key), count in sorted(counts.items())
        ],
        "intraday_counts": [
            {"day": day, "slot": slot, "count": count}
            for (day, slot), count in sorted((intraday or {}).items())
        ],
    }
    if achievements is not None:
        payload["achievements"] = achievements
    payload["checksum"] = {"algorithm": "sha256", "value": _checksum(payload)}
    _parse(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("备份文件超过 64 MiB，请按更小日期范围导出。范围备份仅含统计。")
    return write_atomic(path, raw)


def write_atomic(path: Path, raw: bytes) -> Path:
    """Publish a complete backup or report without truncating an existing file on failure."""
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".qiaoqiao-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path
