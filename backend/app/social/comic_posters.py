"""Character-led layouts built from ClipForge's comic drawing primitives."""

import math
from urllib.parse import urlsplit

from PIL import Image, ImageColor, ImageDraw

# Cover, explanation and verdict use different character positions and scales.
FEATURES = {
    "marquee": ("Cinema Marquee", "#FFCE68", "#FA8971", ("right", "left", "right")),
    "scrapbook": ("Scrapbook", "#ACDFD9", "#FFB657", ("left", "right", "left")),
    "arcade": ("Retro Arcade", "#65F4CC", "#F8ABDF", ("left", "right", "left")),
    "front_page": ("Sunday Front Page", "#FFD8A5", "#F56A48", ("left", "right", "left")),
}
STYLES = {
    **FEATURES,
    "comic_splash": ("Comic Splash", "#FFCF55", "#39B99C", ("left", "right", "left")),
    "lab_bench": ("Lab Bench", "#A9DEEC", "#F3CC64", ("right", "left", "right")),
    "whiteboard": ("Whiteboard Explainer", "#B9E7CD", "#FFAE7F", ("left", "right", "left")),
    "split_screen": ("Split Screen", "#FF9D88", "#A9DEEC", ("right", "left", "right")),
}


def eligible(choices):
    styles = {}
    for name, source in (
        ("split_screen", "comparison"),
        ("whiteboard", "diagram"),
        ("lab_bench", "hardware" if "hardware" in choices else "number"),
        ("arcade", "hardware" if "hardware" in choices else "number"),
        ("marquee", "bulletin"),
        ("scrapbook", "bulletin"),
        ("front_page", "bulletin"),
        ("comic_splash", "bulletin"),
    ):
        if source in choices:
            styles[name] = choices[source]
    return styles


# Decorative cues only. Values and captions always come from the checked draft.
CUES = (
    ("🏆", ("leaderboard", "win", "won ", "jeet", "manhunt", "medal")),
    ("💸", ("paid", "price", "cost", "rupee", "₹", "free ")),
    ("🎙", ("speech", "audio", "voice", "transcrib", "recording")),
    ("⚙", ("enable", "settings", "switch")),
    ("⏱", ("calendar", "year", "date", "schedule")),
    ("💻", ("gpu", "laptop", "download", "device")),
    ("🌏", ("language", "world", "country")),
    ("🎧", ("noisy", "listen")),
    ("🎯", ("error", "score", "test", "accuracy")),
    ("👥", ("shared", "team", "people")),
    ("🎬", ("film", "movie", "video")),
)


def _cue(text, index):
    return next(
        (glyph for glyph, keys in CUES if any(key in text.casefold() for key in keys)),
        ("💡", "🔎", "⚡", "📌")[index % 4],
    )


def _scene(img, rw, top, base, side, fill, accent, style):
    """Draw the background in a separate strip so the speed lines stop at the gutter."""
    strip = Image.new("RGB", (rw.W, base - top), fill)
    d = ImageDraw.Draw(strip)
    cx = 243 if side == "left" else rw.W - 243
    cy = strip.height * 0.58
    shade = rw._shade(ImageColor.getrgb(fill), 0.9)
    if style == "marquee":
        for px in range(14, rw.W, 50):
            d.ellipse((px, 10, px + 16, 26), rw.WHITE)
            d.ellipse((px, strip.height - 26, px + 16, strip.height - 10), rw.WHITE)
    elif style in ("scrapbook", "front_page"):
        for y in range(20, strip.height, 34):
            d.line((0, y, rw.W, y), shade, 3)
    elif style in ("whiteboard", "arcade"):
        for x in range(0, rw.W, 42):
            d.line((x, 0, x, strip.height), shade, 2)
        for y in range(0, strip.height, 42):
            d.line((0, y, rw.W, y), shade, 2)
    elif style == "lab_bench":
        for r in range(65, 1000, 55):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=shade, width=5)
        d.line((0, cy, rw.W, cy), shade, 4)
    else:
        for k in range(26):
            a = math.tau * k / 26
            d.polygon([(cx, cy), *((cx + 1300 * math.cos(t), cy + 1300 * math.sin(t)) for t in (a, a + 0.105))], shade)
    rw._halftone(strip, (0, 0, rw.W, strip.height), rw._shade(shade, 0.91), step=25)
    for x, y, r in [(cx - 173, 66, 29), (cx + 167, 100, 19), (cx - 191, cy, 14)]:
        d.polygon(
            [
                (
                    x + math.cos(i * math.pi / 4) * (r if i % 2 == 0 else r / 3),
                    y + math.sin(i * math.pi / 4) * (r if i % 2 == 0 else r / 3),
                )
                for i in range(8)
            ],
            fill=accent,
            outline=rw.NAVY,
            width=3,
        )
    img.paste(strip, (0, top))


def page(
    rw,
    design,
    kicker,
    title,
    host,
    *,
    role,
    cards=(),
    speech="",
    diagram=None,
    sources=(),
    page_label="",
    stats=(),
    prop=None,
    reactions=(),
    hype=None,
    local=None,
    info=None,
):
    ident = design["layout"]
    if ident in STYLES:
        label, primary, secondary, positions = STYLES[ident]
    else:
        from .poster_design import TEMPLATES

        label, _, primary = TEMPLATES[ident]
        secondary, positions = rw.YELLOW, ("left", "right", "left")
    navy, paper, white = rw.NAVY, rw.CREAM, rw.WHITE
    if design["palette"] == "night":
        paper = "#16243B"
    elif design["palette"] == "paper":
        primary, secondary = "#E5D4AD", "#D7E4D8"
    img = Image.new("RGB", (rw.W, rw.H), paper)
    draw = ImageDraw.Draw(img)
    x, right = 44, rw.W - 44
    ink = white if design["palette"] == "night" else navy

    def words(text, rect, sizes, color=navy, kind="bold", align="center"):
        if not text:
            return
        left, top, end, bottom = rect
        for size in sizes:
            font = rw._text_font(text, size, kind)
            lines = "\n".join(
                line for paragraph in text.splitlines() for line in rw._wrap(draw, paragraph, font, end - left)
            )
            opts = dict(font=font, spacing=6, align=align)
            a, b, c, d = draw.multiline_textbbox((0, 0), lines, **opts)
            if c - a <= end - left and d - b <= bottom - top:
                px = left if align == "left" else (left + end - c + a) // 2
                draw.multiline_text((px - a, (top + bottom - d - b) // 2), lines, fill=color, **opts)
                return
        raise ValueError(f"Text is too long for {label}. Choose Classic or shorten this slide's copy.")

    def scene(top, base, side, face, line, accessory=None):
        _scene(img, rw, top, base, side, primary, white, ident)
        draw.line((0, top, rw.W, top), navy, 6)
        left = side == "left"
        start, end = (x, 450) if left else (rw.W - 450, right)
        if face is not None:
            rw._host_free(img, face, (start, top + 14, end, base), accessory)
        else:
            rw._emoji(img, _cue(title, 0), ((start + end) // 2, (top + base) // 2), min(240, base - top - 30))
        draw.rectangle((0, base, rw.W, base + 27), fill=paper)
        draw.line((0, base, rw.W, base), navy, 8)
        if line:
            x0, r = (478, right) if left else (x, rw.W - 478)
            t, b = top + 35, base - 35
            mid = (t + b) // 2
            edge, sign = (x0, -1) if left else (r, 1)
            rw._panel(draw, (x0, t, r, b), white, radius=48)
            tip = [(edge, mid - 22), (edge + sign * 61, mid + 28), (edge, mid + 22)]
            draw.polygon(tip, white)
            draw.line(tip, navy, 5)
            words(line, (x0 + 25, t + 18, r - 25, b - 18), (53, 46, 41, 36, 32, 28, 25, 22), kind="black")

    def stats_strip(y):
        width = (right - x + 16) // len(stats)
        for i, stat in enumerate(stats):
            x0 = x + i * width
            r = x0 + width - 16
            rw._panel(draw, (x0, y, r, y + 163), (primary, secondary, rw.CORAL)[i % 3])
            if stat["icon"] == "date":
                # The stock calendar emoji has a hard-coded date.
                draw.rounded_rectangle((x0 + 16, y + 30, x0 + 79, y + 94), 8, white, navy, 3)
                draw.line((x0 + 17, y + 48, x0 + 77, y + 48), navy, 5)
                for pin in (x0 + 32, x0 + 61):
                    draw.line((pin, y + 22, pin, y + 40), navy, 6)
                draw.line([(x0 + 31, y + 67), (x0 + 44, y + 80), (x0 + 65, y + 57)], navy, 6)
            else:
                rw._icon(img, stat["icon"], (x0 + 49, y + 60), 68)
            words(stat["value"], (x0 + 87, y + 10, r - 8, y + 105), (80, 68, 55, 44, 36, 28, 23), kind="head")
            words(stat["label"], (x0 + 9, y + 107, r - 9, y + 155), (33, 28, 24, 20), kind="black")

    def facts(rows, top, bottom):
        # Illustrated reading path. Let longer facts use more of the vertical space.
        weights = [max(2, math.ceil(len(body) / 39)) for _, body in rows]
        if len(rows) == 1:
            top += 25
            bottom -= 25
        y = top
        for i, (heading, body) in enumerate(rows):
            floor = top + round((bottom - top) * sum(weights[: i + 1]) / sum(weights))
            mid = (y + floor) // 2
            rad = min(77, (floor - y) // 2 - 9)
            cx = x + 85
            color = (primary, secondary, rw.CORAL)[i % 3]
            if i:
                draw.line((cx + 100, y, right, y), ink, 2)
            if heading.isdigit():
                draw.rounded_rectangle((cx - 84, mid - 56, cx + 84, mid + 56), 12, white, navy, 5)
                draw.rectangle((cx - 80, mid - 52, cx + 80, mid - 27), secondary)
                words(heading, (cx - 78, mid - 21, cx + 78, mid + 46), (64, 52, 41), kind="head")
            else:
                draw.ellipse((cx - rad, mid - rad, cx + rad, mid + rad), color, navy, 4)
                rw._emoji(img, _cue(heading + " " + body, i), (cx, mid), int(rad * 1.35))
            offset = 0
            if heading.startswith(("Fact ", "Step ")):
                draw.ellipse((cx - rad - 3, mid - rad, cx - rad + 48, mid - rad + 51), navy)
                words(
                    heading.split()[-1], (cx - rad, mid - rad + 4, cx - rad + 45, mid - rad + 45), (32,), white, "head"
                )
            elif not heading.isdigit():
                offset = 47 + ((floor - y) // 6 if len(rows) == 1 else 0)
                tag_y = y if len(rows) > 1 else y + (floor - y) // 6
                words(heading.upper(), (x + 190, tag_y + 6, right, tag_y + 46), (36, 29, 24), ink, "head", "left")
            words(body, (x + 190, y + offset + 9, right, floor - 10), (50, 43, 38, 34, 30, 26, 23), ink, "bold", "left")
            y = floor

    def mechanism(top, text):
        rw._panel(draw, (x, top, right, top + 395), white)
        rw._tag(draw, (x + 27, top - 20), "THE CLEVER BIT", secondary, navy, 30)
        if diagram == "agent":
            for j, (action, glyph) in enumerate((("Plan", "📋"), ("Act", "⚡"), ("Check", "🔍"))):
                cx = 219 + 321 * j
                draw.ellipse((cx - 60, top + 46, cx + 60, top + 166), (primary, secondary, rw.MINT)[j], navy, 4)
                rw._emoji(img, glyph, (cx, top + 106), 83)
                words(action, (cx - 94, top + 174, cx + 94, top + 221), (41, 34), kind="head")
                if j:
                    rw._arrow(draw, (cx - 244, top + 106), (cx - 79, top + 106))
            draw.line(
                [(925, top + 106), (967, top + 106), (967, top + 235), (114, top + 235), (114, top + 106)], navy, 3
            )
            rw._arrow(draw, (114, top + 106), (151, top + 106), 3)
        else:
            rw._diagram(img, draw, diagram, (x + 49, top + 48, right - 49, top + 229))
        words(text, (x + 30, top + 245, right - 30, top + 379), (43, 38, 34, 29, 25))

    def portrait(rect):
        left, top, end, bottom = rect
        if host is None:
            rw._emoji(img, _cue(title, 0), ((left + end) // 2, (top + bottom) // 2), 220)
            return
        figure = rw._trimmed(host).convert("RGBA")
        scale = min((end - left) / figure.width, (bottom - top) / figure.height)
        figure = figure.resize((round(figure.width * scale), round(figure.height * scale)), Image.Resampling.LANCZOS)
        img.paste(figure, ((left + end - figure.width) // 2, bottom - figure.height), figure)

    def feature_cover():
        # Each composition reserves a different region for the hook and the speaker.
        headline = (104, 88, 73, 62, 53, 45, 38)
        quote = (54, 47, 41, 36, 31, 27, 23)
        if ident == "marquee":
            stage = "#391631" if design["palette"] != "night" else "#101329"
            draw.rectangle((0, 0, rw.W, 1250), stage)
            for edge in (0, rw.W):
                draw.polygon([(edge, 0), (540, 923), (edge, 923)], "#672348")
            for y in (104, 454):
                for px in range(50, 1050, 49):
                    draw.ellipse((px - 10, y - 10, px + 10, y + 10), primary)
            words(kicker.upper(), (x, 20, right, 78), (38, 31, 26, 22), primary, "head")
            words(title.upper(), (x, 137, right, 417), headline, white, "head")
            draw.ellipse((518, 491, 1038, 1011), primary)
            portrait((490, 462, 1055, 1004))
            words(speech, (46, 522, 491, 954), quote, white, "black")
            draw.rectangle((0, 1000, 1080, 1250), primary)
            for px in range(10, 1080, 48):
                for y in (1011, 1218):
                    draw.rounded_rectangle((px, y, px + 29, y + 20), 4, stage)
            body_rect = (x, 1048, right, 1206)
        elif ident == "scrapbook":
            for y in range(50, 1250, 46):
                draw.line((0, y, 1080, y), "#38455D" if ink == white else "#DED3BE", 2)
            draw.line((69, 0, 69, 1250), "#EF8871", 3)
            rw._panel(draw, (95, 134, 539, 808), white, 4)
            draw.rectangle((119, 160, 515, 702), primary)
            portrait((120, 162, 514, 702))
            draw.polygon([(165, 112), (431, 87), (437, 157), (176, 183)], secondary)
            words(kicker, (114, 715, 518, 790), (33, 28, 23, 19), navy, "head")
            words(title, (575, 84, 1041, 566), headline, ink, "head", "left")
            draw.line((577, 588, 1019, 567), secondary, 15)
            words(speech, (574, 625, 1041, 888), quote, ink, "black", "left")
            draw.polygon([(95, 944), (1030, 906), (1048, 1219), (112, 1240)], primary)
            draw.ellipse((534, 909, 574, 949), rw.CORAL, navy, 4)
            body_rect = (137, 964, 1000, 1194)
        elif ident == "arcade":
            draw.rectangle((0, 0, 1080, 1250), "#231638" if design["palette"] != "night" else "#101329")
            for px in range(-1100, 2300, 146):
                draw.line((540, 560, px, 1250), "#68409D", 4)
            for y in (680, 704, 739, 792, 873, 992, 1174):
                draw.line((0, y, 1080, y), "#68409D", 4)
            words(kicker.upper(), (x, 30, right, 97), (40, 34, 27, 23), primary, "head")
            words(title.upper(), (x, 119, right, 332), headline, white, "head")
            value, context = cards[0]
            draw.rounded_rectangle((51, 380, 1029, 779), 44, navy, primary, 9)
            words(value, (82, 409, 998, 669), (310, 247, 191, 149, 108, 84), primary, "head")
            portrait((32, 790, 453, 1250))
            rw._panel(draw, (467, 832, 1027, 1208), secondary, 30)
            words(speech, (491, 856, 1003, 1182), quote, navy, "black")
            words(context, (81, 694, 999, 768), (35, 29, 25, 21, 18), white)
            return
        else:  # Front page
            words(kicker.upper(), (x, 32, right, 110), (54, 45, 36, 29, 23), ink, "head")
            for y in (131, 143, 528):
                draw.line((x, y, right, y), ink, 5)
            words(title.upper(), (x, 175, right, 498), (146, 119, *headline), ink, "head", "left")
            draw.rectangle((x, 563, 518, 1234), primary)
            rw._halftone(img, (x, 563, 518, 1234), rw._shade(ImageColor.getrgb(primary), 0.84))
            portrait((x, 589, 518, 1234))
            draw.line((549, 563, 549, 1234), ink, 3)
            words(speech, (585, 564, right, 872), quote, ink, "black", "left")
            draw.rectangle((583, 904, right, 918), secondary)
            body_rect = (582, 948, right, 1236)
        text = " • ".join((heading + " · " if heading.isdigit() else "") + body for heading, body in cards)
        words(text, body_rect, (49, 43, 38, 33, 28, 24, 21, 19), ink if ident == "front_page" else navy, "black")

    def recap():
        draw.rectangle((0, 0, rw.W, 135), navy)
        words(kicker, (x, 9, 800, 46), (30, 25, 21), primary, "black", "left")
        words(page_label, (845, 9, right, 46), (29,), white)
        words(title.upper(), (x, 53, right, 122), (62, 53, 43, 36, 30, 25), white, "head", "left")
        scene(135, 408, positions[1], host, speech)
        if diagram:
            rw._panel(draw, (x, 425, right, 596), white)
            rw._diagram(img, draw, diagram, (x + 28, 446, right - 28, 580))
        else:
            stats_strip(388)
        y = 610 if diagram else 568
        points = []
        for heading, body in cards:
            if heading.startswith("Fact "):
                points.append(body)
            else:
                words(heading.upper(), (x, y, 225, y + 74), (29, 25, 21), ink, "head", "left")
                words(body, (234, y, right, y + 74), (32, 29, 26, 23, 20), ink, "bold", "left")
                y += 80
        if points:
            for i, body in enumerate(points):
                top = y + i * (1032 - y) // len(points)
                floor = y + (i + 1) * (1032 - y) // len(points)
                mid = (top + floor) // 2
                draw.line((x, top, right, top), ink, 2)
                draw.ellipse((x, mid - 31, x + 62, mid + 31), (primary, secondary, rw.CORAL)[i % 3], navy, 3)
                words(str(i + 1), (x, mid - 29, x + 62, mid + 29), (36,), kind="head")
                words(body, (125, top + 5, right, floor - 4), (39, 34, 31, 28, 25, 23, 21, 19), ink, "bold", "left")
        rw._panel(draw, (x, 1050, 518, 1250), rw.HYPE_COLOURS[hype["level"]])
        rw._tag(draw, (x + 16, 1035), "HYPE CHECK", white, navy, 25)
        words(hype["text"], (x + 16, 1086, 500, 1236), (32, 29, 26, 23, 21))
        if rw.need_gb(local) is None:
            rw._panel(draw, (540, 1050, right, 1250), navy)
            rw._emoji(img, "☁", (623, 1103), 86)
            words("HOSTED", (700, 1062, right - 20, 1140), (56, 48), primary, "head")
            words(local["text"], (556, 1148, right - 16, 1235), (32, 28, 24, 21), white)
        else:
            rw._gpu_box(img, draw, local, (540, 1050, right, 1250), info)

    side = positions[role]
    if local is not None:
        recap()
    elif role == 0 and ident in FEATURES:
        feature_cover()
    else:
        draw.rectangle((0, 0, rw.W, 220), navy)
        draw.rectangle((x, 18, 730, 65), primary)
        words(kicker.upper(), (x + 13, 21, 717, 62), (31, 26, 22, 18), navy, "head", "left")
        words(page_label, (790, 16, right, 70), (32, 26, 21), white, "black")
        words(title.upper(), (x, 78, right, 205), (88, 76, 65, 55, 47, 39, 33), white, "head")
        if role == 0:
            dense = len(cards) > 2
            scene(220, 583 if dense else 749, side, host, speech, prop)
            if ident == "lab_bench":
                value, explanation = cards[0]
                rw._panel(draw, (x, 790, right, 1228), navy)
                for i in range(33):
                    x0 = x + 32 + i * 29
                    draw.line((x0, 811, x0, 811 + (35 if i % 4 == 0 else 17)), primary, 5)
                rw._emoji(img, "🔬", (x + 151, 985), 208)
                words(value, (x + 281, 865, right - 35, 1080), (212, 170, 135, 105, 83, 68), secondary, "head")
                words(explanation, (x + 25, 1092, right - 25, 1209), (41, 36, 31, 26, 23), white)
            elif ident == "split_screen":
                for i, (heading, body) in enumerate(cards):
                    x0 = x + i * 516
                    rw._panel(draw, (x0, 803, x0 + 475, 1210), (secondary, primary)[i])
                    words(heading, (x0 + 20, 840, x0 + 455, 937), (47, 40, 34, 28), kind="black")
                    words(body, (x0 + 32, 958, x0 + 443, 1165), (135, 109, 83, 65, 48, 38, 31, 25), kind="head")
                draw.ellipse((485, 947, 595, 1057), navy)
                words("VS", (490, 950, 590, 1050), (54,), white, "head")
            elif diagram:
                mechanism(814, cards[0][1])
            else:
                if stats:
                    stats_strip(716)
                facts(cards, 906 if stats else 600 if dense else 775, 1238)
        elif role == 2 and not reactions:
            facts(cards, 236, 858)
            scene(880, 1240, side, host, speech)
        else:
            scene(220, 576, side, host, speech)
            facts(cards, 590, 917 if reactions else 1240)
        if reactions:
            face, line = reactions[0]
            scene(932, 1240, "left" if side == "right" else "right", face, line)
    names = list(dict.fromkeys(urlsplit(s["url"]).netloc for s in sources))
    words("Sources: " + ", ".join(names), (x, 1272, right, 1332), (26, 23, 20, 18), ink, "regular", "left")
    return img
