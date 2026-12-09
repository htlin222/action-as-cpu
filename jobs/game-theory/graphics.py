"""Draw diagrams in frame time so every shot can be reproduced."""
from functools import lru_cache
from math import cos, pi
from subprocess import check_output

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1280, 720, 24
INK, MUTED, PAPER, PANEL = "#19201f", "#4b5754", "#f4f3eb", "#202b28"
GRID, WHITE, ACCENT, DARK_ACCENT = "#41504c", "#f1f2e9", "#c7f177", "#496c20"
FONT_PATH, FONT_INDEX = check_output(
    ["fc-match", "-f", "%{file}|%{index}", "Noto Sans CJK TC"], text=True
).rsplit("|", 1)


@lru_cache(maxsize=128)
def font(size):
    return ImageFont.truetype(FONT_PATH, size, index=int(FONT_INDEX))


def label(draw, xy, value, size, color, anchor="lt", limit=1250):
    while size > 12 and font(size).getlength(value) > limit:
        size -= 1
    draw.text(xy, value, font=font(size), fill=color, anchor=anchor)


def wrap(value, width, size):
    lines, line = [], ""
    for char in value:
        if line and font(size).getlength(line + char) > width and char not in "，。？！、；」）":
            lines.append(line)
            line = ""
        line += char
    return lines + [line]


def ease(time, delay=0):
    p = max(0, min(1, (time - delay) / .7))
    return (1 - cos(pi * p)) / 2


def box(draw, xy, fill=GRID, outline=None):
    draw.rounded_rectangle(xy, radius=11, fill=fill, outline=outline, width=2)


def flow(draw, items, t):
    gap = 35
    w = (695 - gap * (len(items) - 1)) // len(items)
    pulse = t % 3.2
    for i, item in enumerate(items):
        x = 490 + i * (w + gap)
        y = 278 + 33 * (1 - ease(t, .16 * i))
        final = i == len(items) - 1
        box(draw, (x, y, x + w, y + 124), ACCENT if final else GRID)
        label(draw, (x + w / 2, y + 62), item, 31, INK if final else WHITE, "mm", w - 13)
        if i:
            tip = x - 7
            draw.line((x - 28, 340, tip, 340), fill=ACCENT, width=2)
            draw.line((tip - 6, 334, tip, 340, tip - 6, 346), fill=ACCENT, width=2)
            travel = pulse - .22 * (i - 1)
            if 0.12 < travel < .6:
                cursor = x - 28 + 20 * (travel - .12) / .48
                draw.ellipse((cursor - 3, 337, cursor + 3, 343), fill=WHITE)


def trace(draw, items, t):
    left, right, y = 505, 1157, 340
    draw.line((left, y, right, y), fill=GRID, width=3)
    p = ease(t / max(1, len(items) / 2), 0.1)
    draw.line((left, y, left + (right - left) * p, y), fill=ACCENT, width=3)
    for i, item in enumerate(items):
        fraction = i / max(1, len(items) - 1)
        x = left + (right - left) * fraction
        color = ACCENT if fraction <= p else WHITE
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=color)
        head, _, tail = item.partition("／")
        ty = y - 57 if i % 2 == 0 else y + 49
        label(draw, (x, ty), head, 25, color, "mm", 131)
        if tail:
            label(draw, (x, ty + 29), tail, 21, WHITE, "mm", 129)


def compare(draw, items, t):
    for i, item in enumerate(items):
        heading, detail = item.split("／", 1)
        x, y = 487 + i * 357, 232 + 36 * (1 - ease(t, .16 * i))
        box(draw, (x, y, x + 328, y + 222), PANEL, ACCENT if i else GRID)
        label(draw, (x + 23, y + 27), heading, 29, WHITE, limit=283)
        draw.line((x + 22, y + 80, x + 305, y + 80), fill=GRID, width=2)
        lines = wrap(detail, 275, 29)
        for j, line in enumerate(lines):
            label(draw, (x + 164, y + 145 + (j - (len(lines) - 1) / 2) * 36),
                  line, 29, ACCENT if i else WHITE, "mm")


def bars(draw, items, t):
    pairs = [(key, float(value)) for key, value in (item.rsplit(":", 1) for item in items)]
    scale = max(abs(value) for _, value in pairs) or 1
    top = max(value for _, value in pairs)
    origin, reach = (872, 214) if any(v < 0 for _, v in pairs) else (632, 470)
    spacing = min(100, 300 / len(pairs))
    for i, (name, value) in enumerate(pairs):
        y = 343 + (i - (len(pairs) - 1) / 2) * spacing
        label(draw, (618, y), name, 25, WHITE, "rm", 130)
        extent = value / scale * reach * ease(t, .13 * i)
        draw.line((origin, y - 23, origin, y + 23), fill=WHITE, width=2)
        if abs(extent) >= 3:
            box(draw, (min(origin, origin + extent), y - 15, max(origin, origin + extent), y + 15),
                ACCENT if value == top else "#78918a")
        label(draw, (origin + extent + (13 if value >= 0 else -11), y),
              f"{value:g}", 23, WHITE, "lm" if value >= 0 else "rm")


def tree(draw, items, t):
    root, *branches = items
    box(draw, (730, 206, 942, 265))
    label(draw, (836, 235), root, 25, WHITE, "mm", 195)
    for i, branch in enumerate(branches):
        action, outcome = branch.split(">")
        x = 836 + (340 if len(branches) == 2 else 224) * (i - (len(branches) - 1) / 2)
        y = 441 + 20 * (1 - ease(t, .16 * i))
        draw.line((836, 266, 836, 293, x, 293, x, y - 27), fill=GRID, width=3)
        box(draw, (x - 104, 311, x + 104, 356), PANEL)
        label(draw, (x, 333), action, 25, WHITE, "mm", 207)
        box(draw, (x - 103, y - 30, x + 103, y + 30), GRID, ACCENT)
        label(draw, (x, y), outcome, 25, WHITE, "mm", 192)


def matrix(draw, items, t):
    rows, cols = [axis.split(",") for axis in items[:2]]
    entries = items[2].split(";")
    if len(entries) != len(rows) * len(cols):
        raise ValueError(items)
    active = set(items[3].split(",")) if len(items) == 4 else set()
    cw, rh = min(192, 492 // len(cols)), min(90, 241 // len(rows))
    x0, y0 = 854 - len(cols) * cw / 2, 365 - len(rows) * rh / 2
    for j, col in enumerate(cols):
        label(draw, (x0 + (j + .5) * cw, y0 - 27), col, 23, WHITE, "mm", cw - 8)
    for i, row in enumerate(rows):
        label(draw, (x0 - 14, y0 + (i + .5) * rh), row, 23, WHITE, "rm", 127)
        for j in range(len(cols)):
            idx = i * len(cols) + j
            x, y = x0 + j * cw, y0 + i * rh
            lit = str(idx + 1) in active and t > 1.2 + .06 * idx
            box(draw, (x + 2, y + 2, x + cw - 2, y + rh - 2), ACCENT if lit else GRID)
            label(draw, (x + cw / 2, y + rh / 2), entries[idx], 30,
                  INK if lit else WHITE, "mm", cw - 8)


def board(draw, items, t):
    kind = items[0]
    if kind == "goal":
        draw.rectangle((617, 230, 1055, 410), outline=WHITE, width=4)
        for x in range(640, 1055, 24):
            draw.line((x, 232, x, 408), fill=GRID)
        for y in range(246, 410, 24):
            draw.line((619, y, 1053, y), fill=GRID)
        p = ease(t, .4)
        gx, bx, by = 836 + 125 * p, 836 - 157 * p, 480 - 166 * p
        draw.ellipse((gx - 10, 300, gx + 10, 320), fill=ACCENT)
        draw.line((gx, 320, gx, 361), fill=ACCENT, width=6)
        draw.line((gx - 38, 332, gx, 343, gx + 38, 330), fill=ACCENT, width=5)
        draw.line((gx - 20, 388, gx, 360, gx + 20, 388), fill=ACCENT, width=5)
        draw.ellipse((bx - 13, by - 13, bx + 13, by + 13), fill=WHITE, outline=INK, width=3)
        return
    if kind == "backgammon":
        box(draw, (608, 197, 1064, 489))
        for i in range(12):
            x = 618 + 37 * i
            for y, side in ((208, 1), (478, -1)):
                draw.polygon(((x, y), (x + 32, y), (x + 16, y + side * 111)),
                             fill="#98aaa5" if i % 2 else PANEL)
        for x, y, count, color, side in ((634, 223, 2, WHITE, 1), (893, 223, 4, ACCENT, 1),
                                          (745, 461, 3, ACCENT, -1), (1004, 461, 3, WHITE, -1)):
            for i in range(count):
                cy = y + side * 25 * i
                draw.ellipse((x - 12, cy - 12, x + 12, cy + 12), fill=color, outline=INK)
        for i, pips in enumerate((3, 5)):
            x, y = 774 + i * 65, 317 + 28 * (1 - ease(t, .16 * i))
            box(draw, (x, y, x + 54, y + 54), WHITE)
            dots = [(13, 13), (27, 27), (41, 41)] + ([(41, 13), (13, 41)] if pips == 5 else [])
            for dx, dy in dots:
                draw.ellipse((x + dx - 3, y + dy - 3, x + dx + 3, y + dy + 3), fill=INK)
        return
    tic = kind == "tic"
    if not tic and kind != "go":
        raise ValueError(kind)
    x0, y0, span = 693, 200, 286
    count = 3 if tic else 9
    step = span / (count if tic else count - 1)
    for i in range(1 if tic else 0, count):
        x, y = x0 + i * step, y0 + i * step
        draw.line((x, y0, x, y0 + span), fill="#82928d", width=2)
        draw.line((x0, y, x0 + span, y), fill="#82928d", width=2)
    moves = [(0, 0), (1, 1), (0, 1), (0, 2)] if tic else [
        (2, 2), (3, 6), (6, 3), (5, 6), (2, 3), (1, 3), (3, 3), (4, 4), (6, 4), (6, 5)]
    for i, (row, col) in enumerate(moves):
        if t < i * .43:
            break
        shift = step / 2 if tic else 0
        x, y = x0 + col * step + shift, y0 + row * step + shift
        if tic and i % 2 == 0:
            draw.line((x - 22, y - 22, x + 22, y + 22), fill=WHITE, width=5)
            draw.line((x + 22, y - 22, x - 22, y + 22), fill=WHITE, width=5)
        else:
            r = 24 if tic else 14
            draw.ellipse((x - r, y - r, x + r, y + r),
                         fill=None if tic else (WHITE if i % 2 else "#101514"),
                         outline=ACCENT if tic else GRID, width=4 if tic else 1)


DIAGRAMS = {painter.__name__: painter for painter in (flow, trace, compare, bars, tree, matrix, board)}


def frame(lesson, scene, t, caption, overall):
    kind, items, _ = lesson.scenes[scene]
    image = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    draw = ImageDraw.Draw(image)
    chapter, section = (int(part) for part in lesson.code.split("-"))
    label(draw, (60, 43), f"第 {chapter} 章  /  " + (f"第 {section} 節" if section else "章導讀"),
          22, DARK_ACCENT)
    label(draw, (1220, 43), "賽局理論", 21, MUTED, "rt")
    draw.line((60, 84, 1220, 84), fill="#acb4a1", width=1)
    label(draw, (60, 119), lesson.title, 48, INK)
    box(draw, (438, 188, 1220, 521), PANEL)
    label(draw, (60, 255), ("情境", "推理", "結論與應用")[scene], 22, DARK_ACCENT)
    for i, line in enumerate(wrap(lesson.concept, 350, 37)):
        label(draw, (60, 310 + i * 49), line, 37, INK)
    for i in range(3):
        draw.rectangle((61 + 39 * i, 481, 88 + 39 * i, 485),
                       fill=DARK_ACCENT if i == scene else "#bfc5b7")
    DIAGRAMS[kind](draw, items, t)
    box(draw, (60, 546, 1220, 649), "#e6e7db")
    lines = wrap(caption, 1060, 30)
    for i, line in enumerate(lines):
        label(draw, (640, 598 + (i - (len(lines) - 1) / 2) * 34), line, 30, INK, "mm")
    draw.rectangle((60, 679, 1220, 682), fill="#cdd3c5")
    draw.rectangle((60, 679, 60 + 1160 * overall, 682), fill=DARK_ACCENT)
    return image
