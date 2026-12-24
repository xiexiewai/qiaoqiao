"""Render an offline monthly archive from detached counts in the persistence worker."""

import base64
import json
import math
from datetime import date, datetime
from html import escape
from pathlib import Path
from string import Template

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter

from .backup import write_atomic
from .core import Counts, IntradayCounts
from .keys import key_name
from .layouts import KeyboardLayout
from .monthly_review import TIME_WINDOWS, MonthlyReview, Story, build_review, clock_label
from .theme import (
    DIGITS, HEAT_STOPS, KEY_DISABLED, KEY_IDLE, MINT, PINK, SHADOW, heat_color, key_ink, paint_pixel_icon,
)

ASSETS = Path(__file__).resolve().parents[1] / "assets"
TEMPLATE = ASSETS / "monthly_review"
GOLD, VIOLET, SUB, LINE = "#FFE6B5", "#BCACF3", "#B9ADC9", "#44384F"
WEEK = "一二三四五六日"
MONTHS = "一 二 三 四 五 六 七 八 九 十 十一 十二".split()


def _png(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _image(image: QImage) -> str:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if image.isNull() or not image.save(buffer, "PNG"):
        raise ValueError("无法生成月报图片。")
    return _png(bytes(buffer.data()))


def _pet() -> str:
    folder = ASSETS / "pet" / "qiaoqiao-v2"
    manifest = json.loads((folder / "atlas.json").read_text("utf-8"))
    frame = manifest["actions"]["free.celebrate"]["frames"][3]["rect"]
    return _image(QImage(str(folder / manifest["image"])).copy(*frame))


def _icon(name: str, color: str) -> str:
    # QPixmap and the widget icon cache belong to the GUI thread.
    image = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        paint_pixel_icon(painter, name, color)
    return f'<img alt="" src="{_image(image)}">'


def _digits(total: int) -> str:
    label = f"{total:,}"
    if len(label) > 13:
        return f'<b class="long">{label}</b>'
    paths = []
    x = 0
    for character in label:
        glyph = DIGITS[character]
        for y, row in enumerate(glyph):
            for j, bit in enumerate(row):
                if bit == "1":
                    paths.append(f"M{x + j} {y}h1v1h-1Z")
        x += len(glyph[0]) + 1
    return (f'<svg width="{(x - 1) * 8}" viewBox="0 0 {x - 1} 8" role="img" aria-label="{label}">'
            f'<path shape-rendering="crispEdges" fill="{MINT}" d="{"".join(paths)}"/></svg>')


def _comparison(review: MonthlyReview) -> str:
    previous = (review.month.month - 2) % 12 + 1
    if not review.previous:
        return f"{previous} 月未记录敲击" if review.total else ""
    delta = review.total - review.previous
    if not delta:
        return f"与 {previous} 月持平"
    action, style = ("多", "up") if delta > 0 else ("少", "down")
    percent = f"{delta / review.previous:+,.1%}"
    if abs(delta) * 2000 < review.previous:
        percent = ("+" if delta > 0 else "−") + "&lt;0.1%"
    return f'<span>比 {previous} 月{action}敲了 {abs(delta):,} 次</span><b class="{style}">{percent}</b>'


def _stats(review: MonthlyReview) -> str:
    peak = review.peak_day
    items = (
        ("day", MINT, "日均敲击", review.average, "次"),
        ("calendar", PINK, "活跃天数", review.active, f"/ {len(review.days)} 天"),
        ("peak", GOLD, "单日最高", max(review.days), f"次　{peak.month} 月 {peak.day} 日" if peak else "次"),
    )
    return "".join(f'<div class="stat">{_icon(icon, ink)}{name}<b>{value:,}</b><small>{unit}</small></div>'
                   for icon, ink, name, value, unit in items)


def _svg(width, height, art):
    return f'<svg viewBox="0 0 {width} {height}" role="group">{"".join(art)}</svg>'


def _rect(x, y, w, h, color, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}" {extra}/>'


def _step(x, y, w, h, color, cut=3, extra=""):
    right, bottom = x + w, y + h
    path = (f"M{x + cut} {y}H{right - cut}V{y + cut}H{right}V{bottom - cut}H{right - cut}"
            f"V{bottom}H{x + cut}V{bottom - cut}H{x}V{y + cut}H{x + cut}Z")
    return f'<path d="{path}" fill="{color}" {extra}/>'


def _text(x, y, label, size=16, ink=SUB, anchor="middle", style=""):
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'fill="{ink}" class="{style}">{escape(str(label))}</text>')


def _star(x, y, color):
    return (_rect(x - 2, y - 6, 4, 12, color) + _rect(x - 6, y - 2, 12, 4, color)
            + _rect(x - 4, y - 4, 8, 8, color))


def _heat(count: int, high: int) -> tuple[str, str]:
    if not count:
        return KEY_IDLE, SUB
    fill = heat_color(math.log1p(count) / math.log1p(high))
    return fill.name(), key_ink(fill).name()


def _legend() -> str:
    colors = (KEY_IDLE, *(color for _, color in HEAT_STOPS))
    blocks = "".join(f'<i style="background:{color}"></i>' for color in colors)
    return f'<span class="legend" aria-label="热度从少到多">少{blocks}多</span>'


def _attributes(kind, identity, label, detail, first):
    return (f'class="hit {kind}" role="button" tabindex="{0 if first else -1}" aria-pressed="false" '
            f'data-id="{escape(identity)}" data-label="{escape(label)}" data-detail="{escape(detail)}" '
            f'aria-label="{escape(label)}，{escape(detail)}"')


def _hit(attrs, area, rim, art):
    target = _rect(*area, "none", 'pointer-events="all"')
    outline = _step(*rim, "none", 2, 'class="rim" stroke-width="2.5" opacity="0"')
    return f'<g {attrs}>{target}{art}{outline}</g>'


def _heading(icon: str, color: str, title: str, hint: str) -> str:
    return (f'<div class="heading"><h2>{_icon(icon, color)}{title}</h2>'
            f'<span>{escape(hint)}</span></div>')


def _caption(story: Story, color: str, legend: bool = False) -> str:
    title, note = story
    tag = f"<b>{escape(title)}</b>" if title else ""
    return (f'<figcaption style="--accent:{color}"><div class="note"><span>{tag}{escape(note)}</span>'
            f'{_legend() if legend else ""}</div></figcaption>')


def _day_attrs(review: MonthlyReview, kind: str, index: int) -> str:
    day = review.month.replace(day=index + 1)
    label = f"{day.month} 月 {day.day} 日　星期{WEEK[day.weekday()]}"
    n = review.days[index]
    detail = f"{n:,} 次　占全月 {n / review.total:.1%}" if n else "0 次　未使用键盘"
    if n == max(review.days):
        detail += "　本月最高"
    return _attributes(kind, f"day-{day.day}", label, detail, index == 0)


def _calendar(review: MonthlyReview) -> str:
    days, start = review.days, review.month.weekday()
    high = max(days)
    art = [_text(33 + i * 65, 17, name, ink=PINK if i >= 5 else SUB, style="label")
           for i, name in enumerate(WEEK)]
    # Fit four, five or six calendar rows without letting the legend cover the last week.
    rows = math.ceil((start + len(days)) / 7)
    pitch = 210 // rows
    for i, n in enumerate(days):
        x, y = 3 + (start + i) % 7 * 65, 29 + (start + i) // 7 * pitch
        color, ink = _heat(n, high)
        tile = (_step(x, y, 59, pitch - 5, color, 3, 'class="lit"')
                + _text(x + 29, y + pitch // 2 + 3, i + 1, 17, ink))
        if n == high:
            tile += _star(x + 49, y + 9, ink)
        area = x - 2, y - 2, 63, pitch - 1
        art.append(_hit(_day_attrs(review, "calendar", i), area, area, tile))
    hint = f"{review.active} 天有敲击，{len(days) - review.active} 天未使用"
    space_at_end = rows * 7 - start - len(days)
    legend = _legend() if space_at_end >= 3 else ""
    return ('<figure>' + _heading("month", PINK, "使用日历", hint)
            + f'<div class="drawing dates">{_svg(456, 240, art)}{legend}</div>'
            + _caption(review.stories["calendar"], PINK, not legend) + '</figure>')


def _axis(peak: int) -> tuple[int, int]:
    """Choose an integer tick step with about three divisions, even for sparse counts."""
    magnitude = 10 ** max(0, len(str(peak)) - 2)
    step = next(n * magnitude for n in (1, 2, 5, 10, 20, 50) if n * magnitude * 4 >= peak)
    return step, step * ((peak + step - 1) // step)


def _bars(review: MonthlyReview, *, daily: bool) -> str:
    values = review.days if daily else review.slots
    peak = max(values)
    step, top = _axis(peak)
    left = max(52, 16 + 8 * len(f"{top:,}"))
    width = max(600 if daily else 1104, left + 500)
    base, height = (215, 190) if daily else (198, 174)
    pitch = (width - left) / len(values)
    art = []
    highlighted = range(0) if daily else TIME_WINDOWS.get(review.stories["slot"][0], range(0))
    if highlighted:
        art.append(_step(round(left + pitch * highlighted.start), 4, round(pitch * len(highlighted)),
                         base - 4, "#352638"))
    for n in range(0, top + 1, step):
        y = base - round(n * height / top)
        art.append(_text(left - 10, y + 5, f"{n:,}", 14, SUB, "end", "tick"))
        art.append(_rect(left, y, width - left, 1, LINE))
    for i, n in enumerate(values):
        x = left + round(i * pitch)
        w = left + round((i + 1) * pitch) - x
        h = max(3, round(n * height / top))
        ink = GOLD if n == peak else PINK if i in highlighted else MINT
        bar = _rect(x + 3, base - h, w - 6, h, ink if n else "#716582", 'class="lit"')
        if n:
            bar += _rect(x + 3, base - h, w - 6, 3, "#FFF2CD" if ink == GOLD else "#F2EBF4", 'opacity=".6"')
        if n == peak:
            bar += _star(x + w // 2, base - h - 12, GOLD)
        if daily:
            attrs = _day_attrs(review, "daily", i)
            if i == 0 or i + 1 == len(values) or ((i + 1) % 5 == 0 and i + 3 < len(values)):
                bar += _text(x + w // 2, base + 24, i + 1, 15, style="tick")
        else:
            label = f"{clock_label(i)} – {clock_label(i + 1)}"
            detail = f"{n:,} 次　占全月 {n / review.total:.1%}"
            attrs = _attributes("slot", f"slot-{i}", label, detail, i == 0)
        area = x, 2, w, base + 3
        rim = x + 1, base - max(6, h) - 2, w - 2, max(6, h) + 5
        art.append(_hit(attrs, area, rim, bar))
    if not daily:
        for i in range(0, 49, 6):
            art.append(_text(min(width - 21, left + round(i * pitch)), base + 25, clock_label(i), 14, style="tick"))
    return f'<div class="drawing">{_svg(width, base + 29, art)}</div>'


def _period(review: MonthlyReview) -> str:
    day = review.peak_day
    hint = f"{day.month} 月 {day.day} 日最高，共 {max(review.days):,} 次"
    return ('<div class="charts period"><figure>' + _heading("trend", MINT, "每日敲击", hint)
            + _bars(review, daily=True) + _caption(review.stories["daily"], GOLD)
            + '</figure>' + _calendar(review) + '</div>')


def _time(review: MonthlyReview) -> str:
    known = sum(review.slots)
    hint = "每半小时累计，共 48 段"
    if known != review.total:
        # Rounding an almost-complete month to “100%” would conceal missing history.
        ratio = min(999, known * 1000 // review.total)
        hint += f" · 分时覆盖率 {ratio / 10:.1f}%"
    graph = (_bars(review, daily=False) + _caption(review.stories["slot"], PINK)
             if known else '<p class="no-time">本月暂无分时统计数据</p>')
    return ('<figure class="charts time">' + _heading("intraday", MINT, "一天的敲击节奏", hint)
            + graph + '</figure>')


def _key_label(key_id: str) -> str:
    name = key_name(key_id)
    return "Num Lock" if name == "Num Num" else name


def _key_attrs(review: MonthlyReview, kind: str, key_id: str, first: bool, prefix: str = "") -> str:
    name = _key_label(key_id)
    if name.startswith("Num ") and name != "Num Lock":
        name = "小键盘 " + name[4:]
    else:
        name = {"Space": "空格键 Space", "Backspace": "退格键 Backspace", "Enter": "主键区 Enter"}.get(name, name)
    n = review.keys.get(key_id, 0)
    detail = f"{n:,} 次　占全月 {n / review.total:.1%}" if n else "0 次　本月未使用"
    return _attributes(kind, "key-" + key_id, prefix + name, detail, first)


def _keyboard(review: MonthlyReview, layout: KeyboardLayout) -> str:
    visible = layout.key_ids
    used = visible & review.keys.keys()
    peak = max((review.keys[k] for k in used), default=0)
    hint = f"{layout.name} · 布局内用过 {len(used)} 个键"
    heading = _heading("keyboard", PINK, "键盘热区", hint)
    unit = 1104 / layout.width
    arrows = {"Up": "↑", "Left": "←", "Down": "↓", "Right": "→"}
    art = []
    for index, key in enumerate(layout.keys):
        x, y = round(unit * key.x) + 2, round(unit * key.y) + 3
        w, h = round(unit * key.width) - 5, round(unit * key.height) - 6
        count = review.keys.get(key.key_id, 0)
        fill, ink = _heat(count, peak) if key.key_id else (KEY_DISABLED, SUB)
        label = arrows.get(key.label, key.label)
        size = min(20 if len(label) == 1 else 16, int((w - 5) / (len(label) * .58)))
        if label == "Space" and len(f"{count:,}") < 20:
            label += f"　{count:,}"
        cap = (_step(x, y + 2, w, h + 1, SHADOW, 4)
               + _step(x, y, w, h, fill, 4, 'class="lit"')
               + _rect(x + 4, y, w - 8, 2, "#FFF8EE", 'opacity=".17"')
               + _rect(x + 4, y + h - 4, w - 8, 4, SHADOW, 'opacity=".18"')
               + _text(x + w // 2, y + h // 2 + size // 3, label, size, ink))
        if key.key_id is None:
            art.append(cap)
            continue
        attrs = _key_attrs(review, "key", key.key_id, index == 0)
        art.append(_hit(attrs, (x, y, w, h), (x - 1, y - 1, w + 2, h + 2), cap))

    drawing = _svg(1104, round(unit * layout.height) + 5, art)
    outside = []
    for key_id, n in review.keys.items():
        if key_id not in visible:
            attrs = _key_attrs(review, "extra", key_id, not outside, "布局外按键　")
            outside.append(f'<button {attrs}>{escape(_key_label(key_id))} · {n:,}</button>')
    extra = ('<div class="outside drawing">布局外按键' + "".join(outside) + '</div>') if outside else ""
    return (f'<figure class="charts board">{heading}<div class="drawing">{drawing}</div>{extra}'
            + _caption(review.stories["key"], PINK, True) + '</figure>')


def _ranking(review: MonthlyReview) -> str:
    top = list(review.keys.items())[:5]
    colors = (GOLD, "#F2B6AA", PINK, "#D28CAE", "#AE789E")
    total = sum(n for _, n in top)
    hint = f"占全月 {total / review.total:.1%}"
    title = "常用键前五名" if len(top) == 5 else f"常用键 · 共 {len(top)} 个"
    heading = _heading("ranking", PINK, title, hint)
    peak = top[0][1]
    digits = len(f"{peak:,}")
    wide = " long" if digits > 13 else ""
    rows = []
    for i, (key, count) in enumerate(top):
        attrs = _key_attrs(review, "rank", key, i == 0, f"第 {i + 1} 名　")
        rows.append(
            f'<button {attrs}><span>{i + 1:02}</span><b>{escape(_key_label(key))}</b>'
            f'<i><i class="lit" style="--color:{colors[i]};--share:{count / peak:.3%}"></i></i>'
            f'<strong>{count:,}</strong><span>{count / review.total:.1%}</span></button>'
        )
    return (f'<figure>{heading}<div class="ranks drawing{wide}" style="--count:{max(64, digits * 11)}px">'
            + "".join(rows) + '</div>' + _caption(review.stories["rank"], GOLD) + '</figure>')


def _weekdays(review: MonthlyReview) -> str:
    heading = _heading("week", VIOLET, "一周分布", "按星期几计算日均次数")
    art = [_rect(0, n, 504, 1, LINE) for n in (198, 124)]
    peak = max(review.weekdays)
    for i, mean in enumerate(review.weekdays):
        group = review.days[(i - review.month.weekday()) % 7::7]
        label = f"周{WEEK[i]}"
        attrs = _attributes("weekday", f"week-{i}", f"{label}　日均 {mean:,} 次",
                            f"{len(group)} 个{label}累计 {sum(group):,} 次", i == 0)
        x = 36 + i * 72
        h = max(3, round(mean * 165 / max(1, peak)))
        color = GOLD if peak and mean == peak else VIOLET
        bar = (_rect(x - 20, 198 - h, 40, h, color if mean else "#716582", 'class="lit"')
               + _rect(x - 20, 198 - h, 40, 3, "#FFFFFF", 'opacity=".4"')
               + _text(x, 223, label, ink=SUB, style="label"))
        if len(f"{mean:,}") <= 8:
            bar += _text(x, 187 - h, f"{mean:,}", 14 if mean >= 100000 else 16, color)
        art.append(_hit(attrs, (x - 35, 0, 70, 230), (x - 22, 196 - h, 44, h + 4), bar))
    return (f'<figure>{heading}<div class="drawing">{_svg(504, 233, art)}</div>'
            + _caption(review.stories["weekday"], VIOLET) + '</figure>')


def _charts(review: MonthlyReview, layout: KeyboardLayout) -> str:
    if not review.total:
        return ('<section class="empty"><h2>上月未记录敲击</h2><p>这个月，键盘安静地休息了一阵。</p>'
                '<p>敲敲期待与你开启下一段演奏。</p></section>')
    guide = ('<div class="guide"><span><span class="desktop">悬停查看次数，单击固定提示，再次单击或按 Esc 取消。</span>'
             '<span class="mobile">轻触查看次数，横向滑动可查看完整键盘与图表。</span></span>'
             '<span class="desktop">每日柱图与日历、键位与排行同步高亮</span></div>'
             '<p class="sr">按 Tab 切换图表，用方向键查看数据，按回车键固定提示，按 Esc 取消。</p>')
    return (guide + _period(review) + _keyboard(review, layout)
            + '<div class="charts pair">' + _ranking(review) + _weekdays(review) + '</div>' + _time(review))


def render_report(review: MonthlyReview, layout: KeyboardLayout, generated_at: datetime) -> str:
    """Render the complete, portable file without embedding the source data or local paths."""
    month = review.month
    headline = review.headline or ("下个月见" if not review.total else f"有 {review.active} 天的回响")
    coverage = "无记录日期按 0 次计入日均。"
    if review.total:
        known = sum(review.slots)
        coverage += ("分时数据覆盖本月全部敲击。" if known == review.total else
                     f"本月 {review.total:,} 次敲击中，{known:,} 次有分时记录。")
    template = Template((TEMPLATE / "template.html").read_text("utf-8"))
    return template.substitute(
        period=f"{month.year} 年 {month.month} 月", month_name=MONTHS[month.month - 1] + "月",
        date_range=f"{month:%Y.%m}.01 – {month:%m}.{len(review.days)}",
        style=(TEMPLATE / "report.css").read_text("utf-8"), script=(TEMPLATE / "report.js").read_text("utf-8"),
        logo=_png((ASSETS / "qiaoqiao-pixel.png").read_bytes()), night=_png((TEMPLATE / "night.png").read_bytes()),
        pet=_pet(), headline=escape(headline), headline_size=min(20, 180 // len(headline)),
        digits=_digits(review.total), comparison=_comparison(review), stats=_stats(review),
        content=_charts(review, layout), coverage=coverage, generated=generated_at.strftime("%Y-%m-%d %H:%M"),
    )


def write_report(path: Path, month: date, counts: Counts, intraday: IntradayCounts,
                 layout: KeyboardLayout, generated_at: datetime) -> None:
    """Generate the selected month from one snapshot and atomically publish a single HTML file."""
    if path.suffix.lower() != ".html":
        raise ValueError("月度回顾文件名必须以 .html 结尾。")
    document = render_report(build_review(month, counts, intraday), layout, generated_at)
    write_atomic(path, document.encode("utf-8"))
