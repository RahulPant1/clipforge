"""CPU poster layouts over the facts already present in a social draft."""
import re

from PIL import Image, ImageColor, ImageDraw

from . import comic_posters

TEMPLATES = {
    "number": ("Big Number", "#173BA0", "#F9F2DB"),
    "comparison": ("Before and After", "#11665F", "#FFD4BD"),
    "hardware": ("Can It Run?", "#172532", "#D5F98B"),
    "diagram": ("How It Works", "#193D38", "#B6F4DC"),
    "impact": ("What Changes for You", "#55294E", "#F5E2F0"),
    "timeline": ("Timeline", "#152951", "#FFE19A"),
    "quiz": ("Sach or Jhooth", "#742515", "#FFF1CF"),
    "bulletin": ("News Bulletin", "#852D25", "#F9EFDD"),
    "field": ("Field Note", "#4B5429", "#F0E4C9"),
    "comic": ("Character Comic", "#46286C", "#F8E8FF"),
}
TEMPLATES.update({key: style[:3] for key, style in comic_posters.STYLES.items()})
PALETTES = {"original": "Template colors", "paper": "Ink and paper", "night": "Midnight"}


POSTER_LIMITS = {"takeaway": 90, "label": 40, "value": 12, "side": 30, "text": 60, "year": 4}


def _stat_value(stat):
    return re.sub(r"[^\w.]", "", str(stat.get("value", ""))).casefold()


def hero_stat(item):
    """The writer's poster.hero, else the stat the headline names, else the first."""
    stats = item["stats"]
    chosen = (item.get("poster") or {}).get("hero")
    if isinstance(chosen, int) and 0 <= chosen < len(stats):
        return stats[chosen]
    headline = re.sub(r"[^\w.]", "", item.get("headline", "")).casefold()
    return next((s for s in stats if _stat_value(s) and _stat_value(s) in headline), stats[0])


def quotes(value):
    """Every "evidence" string anywhere in an item."""
    if isinstance(value, dict):
        return [q for k, v in value.items() for q in ([v] if k == "evidence" and isinstance(v, str) else quotes(v))]
    if isinstance(value, list):
        return [q for v in value for q in quotes(v)]
    return []


def check_poster(item, quotes, unsupported):
    """Problems with the optional item["poster"] block: [{level, field, message}]. quotes = every evidence quote in
    the item; unsupported(shown, evidence) = the checker's number test."""
    poster = item.get("poster")
    problems = []

    def error(field, message):
        problems.append({"level": "error", "field": f"poster.{field}", "message": message})

    if poster is None:
        return problems
    if not isinstance(poster, dict):
        return [{"level": "error", "field": "poster", "message": "an object"}]
    sources = item.get("sources") or []
    if poster.get("layout") is not None and poster["layout"] not in {"classic", *TEMPLATES}:
        error("layout", "classic or one of " + ", ".join(TEMPLATES))
    if poster.get("single") is not None and not isinstance(poster["single"], bool):
        error("single", "true or false")
    hero = poster.get("hero")
    if hero is not None and not (isinstance(hero, int) and 0 <= hero < len(item.get("stats") or [])):
        error("hero", "the index of one of the stats")

    def fact(field, row, keys):
        if not isinstance(row, dict):
            error(field, "an object")
            return
        for key in keys:
            value = row.get(key)
            if not isinstance(value, str) or not value.strip():
                error(f"{field}.{key}", "missing")
            elif len(value) > POSTER_LIMITS[key]:
                error(f"{field}.{key}", f"{len(value)} characters, at most {POSTER_LIMITS[key]}")
        source, evidence = row.get("source"), row.get("evidence")
        if not (isinstance(source, int) and 0 <= source < len(sources)):
            error(f"{field}.source", "the index of one of the sources")
        if not isinstance(evidence, str) or not evidence.strip():
            error(f"{field}.evidence", "missing: a verbatim quote")
            return
        shown = " ".join(str(row.get(k, "")) for k in keys)
        missing = unsupported(shown, evidence)
        if missing:
            error(field, f"number(s) {', '.join(sorted(missing))} not in the evidence quote")

    compare = poster.get("compare")
    if compare is not None:
        if not isinstance(compare, dict):
            error("compare", "an object with before and after")
        else:
            if len(compare.get("label") or "") > POSTER_LIMITS["label"]:
                error("compare.label", f"at most {POSTER_LIMITS['label']} characters")
            for side in ("before", "after"):
                row = compare.get(side)
                if isinstance(row, dict):
                    row = {**row, "side": row.get("label")}
                fact(f"compare.{side}", row, ("value", "side"))
    timeline = poster.get("timeline")
    if timeline is not None:
        if not isinstance(timeline, list) or not 2 <= len(timeline) <= 4:
            error("timeline", "2-4 dated rows")
        else:
            for k, row in enumerate(timeline):
                fact(f"timeline[{k}]", row, ("year", "text"))
            years = [str(r.get("year")) for r in timeline if isinstance(r, dict)]
            if years != sorted(years):
                error("timeline", "rows in year order")
    takeaway = poster.get("takeaway")
    if takeaway is not None:
        if not isinstance(takeaway, str) or len(takeaway) > POSTER_LIMITS["takeaway"]:
            error("takeaway", f"text of at most {POSTER_LIMITS['takeaway']} characters")
        else:
            missing = set.intersection(*[unsupported(takeaway, q) for q in quotes]) if quotes else set()
            if missing:
                error("takeaway", f"number(s) {', '.join(sorted(missing))} not in any quote")
    return problems


def _poster_extras(item, choices):
    poster = item.get("poster") or {}
    compare = poster.get("compare")
    if isinstance(compare, dict) and all(isinstance(compare.get(k), dict) for k in ("before", "after")):
        choices["comparison"] = (compare.get("label", ""), [f'{compare[k]["label"]}|{compare[k]["value"]}'
                                                            for k in ("before", "after")])
    timeline = poster.get("timeline")
    if isinstance(timeline, list) and len(timeline) >= 2:
        choices["timeline"] = ("", [f'{r["year"]} · {r["text"]}' for r in timeline])
    preferred = poster.get("layout")
    if preferred in choices:
        choices = {preferred: choices[preferred], **choices}
    return choices


def _comic_line(item):
    for panel in item["panels"]:
        for frame in panel.get("frames") or []:
            for line in frame.get("lines") or []:
                if line.get("line"):
                    return line["line"]
    return item.get("intro") or ""


def content(series, item, gpu=None):
    """Map compatible layouts to text already included in the draft (and its checked poster block)."""
    takeaway = (item.get("poster") or {}).get("takeaway")
    if series == "release-watch":
        stats = item["stats"]
        hero = hero_stat(item)
        choices = {"number": (hero["value"], [hero["label"], takeaway or item["why"]]),
                   "impact": ("", [item["why"]]),
                   "bulletin": ("", [item["title"], item["why"]]),
                   "comic": ("", [item["quote"]])}
        if item.get("clever"):
            choices = {"diagram": ("", [item["clever"]["text"]]), **choices}
        if gpu:
            choices["hardware"] = gpu
        # Older drafts: explicitly labeled, individually sourced values.
        before = next((s for s in stats if s["label"].casefold().startswith(("before", "old", "previous"))), None)
        after = next((s for s in stats if s["label"].casefold().startswith(("after", "new", "current"))), None)
        if before and after:
            choices["comparison"] = ("", [f'{s["label"]}|{s["value"]}' for s in (before, after)])
        choices = _poster_extras(item, choices)
        return item["headline"], {**choices, **comic_posters.eligible(choices)}

    panels = item["panels"]
    panel = panels[0]
    fmt = item["format"]
    choices = {"bulletin": ("", [p["title"] for p in panels])}
    if fmt == "comic":
        return item["heading"], _poster_extras(item, {"comic": ("", [_comic_line(item)]), **choices})
    if fmt == "numbers":
        choices["number"] = (panel["number"], [panel["number_label"], takeaway or panel["fact"]])
    if fmt == "samjhao":
        choices["diagram"] = ("", panel["steps"])
    if fmt == "sach_jhooth":
        return item["heading"], _poster_extras(item, {"quiz": ("Sach ya jhooth?", [p["claim"] for p in panels])})
    if fmt == "jugaad" or panel.get("lane") == "local":
        choices["field"] = ("", [panel["fact"]])
    if fmt == "aaj_ke_din" and len(panels) >= 2:
        dated = sorted((str(p["year"]), p["title"]) for p in panels)
        if len({year for year, _ in dated}) == len(dated):
            choices["timeline"] = ("", [f"{year} · {title}" for year, title in dated])
    if fmt in {"scene", "trending"}:
        choices["impact"] = ("", [panel["fact"]])
    choices = _poster_extras(item, choices)
    variants = comic_posters.eligible(choices)
    if fmt == "samjhao":
        variants = {key: value for key, value in variants.items() if key not in comic_posters.FEATURES}
    return item["heading"], {**choices, **variants}



def options(choices, recent):
    first = next(iter(choices))
    variants = comic_posters.eligible(choices)

    def rank(layout):
        # The writer's poster.layout (put first by content) wins, then a story-specific design over the general
        # fallback. Rotate within a fit tier.
        order = list(variants) if layout in variants else list(choices)
        return layout != first, layout not in variants, layout == "bulletin", recent.count(layout), order.index(layout)

    ordered = sorted(choices, key=rank)
    return [{"id": layout, "label": TEMPLATES[layout][0]} for layout in ordered]


def color_choice(recent):
    return min(PALETTES, key=recent.count)


def cover(rw, kicker, title, layout, palette, copy, sources, host=None, diagram=None, *,
          theme=None, footer="swipe →", prop=None):
    label, ink, paper = TEMPLATES[theme or layout]
    if palette == "paper":
        ink, paper = "#222827", "#FAF3E5"
    elif palette == "night":
        paper, ink = "#122037", "#E4F0FF"
    accent = TEMPLATES[theme or layout][1 if palette != "night" else 2]
    background = paper
    if theme and palette != "night":
        # A warm reading surface for the fact pages keeps the cover color as the accent.
        background = tuple(round(channel * 0.28 + neutral * 0.72)
                           for channel, neutral in zip(ImageColor.getrgb(paper), (251, 248, 240), strict=True))
    img = Image.new("RGB", (rw.W, rw.H), background)
    draw = ImageDraw.Draw(img)
    margin = 62
    right = rw.W - margin
    bottom = 1130

    def fit(value, width, height, sizes, kind="bold"):
        for size in sizes:
            font = rw._text_font(value, size, kind)
            text = "\n".join(rw._wrap(draw, value, font, width))
            box = draw.multiline_textbbox((0, 0), text, font=font, spacing=9)
            if box[2] - box[0] <= width and box[3] - box[1] <= height:
                return font, text, box
        raise ValueError(f"Text does not fit {label}. Choose a different poster design.")

    def block(value, box, sizes, fill, kind="bold", anchor_x="left"):
        """Draw value at the top of box at the largest size that fits; returns the bottom y used."""
        x, y, x1, y1 = box
        font, text, bounds = fit(value, x1 - x, y1 - y, sizes, kind)
        left = x - bounds[0] if anchor_x == "left" else x + (x1 - x - (bounds[2] - bounds[0])) // 2 - bounds[0]
        draw.multiline_text((left, y - bounds[1]), text, font=font, spacing=9, fill=fill,
                            align="center" if anchor_x == "center" else "left")
        return y + bounds[3] - bounds[1]

    draw.rectangle((0, 0, rw.W, 123), fill=ink)
    block(kicker, (margin, 40, right, 101), (35, 30, 24), paper)
    draw.rectangle((margin, 145, margin + 145, 155), fill=accent)
    title_bottom = 410
    if layout == "bulletin":
        draw.line((margin, 160, right - (325 if host is not None else 0), 160), fill=ink, width=2)
    elif layout == "field":
        draw.rectangle((margin - 22, 182, margin - 14, 490), fill=accent)
    portrait = host is not None and layout != "comic"
    title_right = right - 325 if portrait else right
    y = block(title, (margin, 192, title_right, title_bottom), (92, 76, 62, 48, 38), ink, "head") + 50
    if portrait:
        # Keep the host in a dedicated header slot, away from the headline and facts.
        x, top, width, height = right - 284, 145, 284, 276
        shape = (x, top, x + width, top + height)
        if layout in {"diagram", "hardware", "timeline"}:
            draw.rounded_rectangle(shape, radius=34, outline=ink, width=5)
        else:
            draw.ellipse(shape, outline=ink, width=5)
        figure = rw._trimmed(host).copy().convert("RGBA")
        figure.thumbnail((width - 28, height - 22), Image.Resampling.LANCZOS)
        img.paste(figure, (x + (width - figure.width) // 2, top + height - figure.height - 8), figure)
        if prop in rw.PROPS:
            icon, _ = rw.PROPS[prop]
            rw._emoji(img, icon, (x + width - 26, top + height - 36), 50)
        y = max(y, top + height + 36)
    hero, rows = copy
    rows = [r for r in rows if r]
    if layout == "comparison":
        if hero:
            y = block(hero, (margin, y, right, y + 90), (44, 38, 32), accent if palette != "night" else ink) + 30
        gap = 20
        half = (right - margin - gap) // 2
        for index, row in enumerate(rows):
            side, value = row.split("|", 1)
            x = margin + index * (half + gap)
            draw.rounded_rectangle((x, y, x + half, bottom), radius=24, fill=ink if index else paper,
                                   outline=ink, width=4)
            colour = paper if index else ink
            top = block(side.upper(), (x + 28, y + 36, x + half - 28, y + 140), (34, 28, 24), colour)
            block(value, (x + 28, top + 30, x + half - 28, bottom - 40), (150, 120, 96, 76, 60), colour, "head")
            if index == 0:
                draw.polygon([(x + half + 2, (y + bottom) // 2 - 26), (x + half + gap - 2, (y + bottom) // 2),
                              (x + half + 2, (y + bottom) // 2 + 26)], fill=accent)
    elif layout == "comic" and host is not None:
        figure = rw._host_panel(img, host, (margin, y, 440, bottom))
        if rows:
            rw._bubble(img, rows[0], (480, y + 10, right, min(bottom, y + 420)),
                       (figure[2] - 10, figure[1] + (figure[3] - figure[1]) // 4))
    else:
        if layout == "hardware":
            bottom = 960
        if not rows and layout == "comic":
            rows = ["Swipe for the story"]
        marker = layout in {"diagram", "timeline"}
        boxed = layout in {"impact", "quiz", "field"}
        pad = 30 if boxed else 0
        indent = 64 if marker else pad
        gap = 25 if theme else (48 if layout == "bulletin" else 30)
        hero_colour = accent if palette != "night" else ink
        # Measure first, then centre the group in the space under the title.
        parts = []
        if hero:
            parts.append(("hero", hero, fit(hero, right - margin, 300, (230, 190, 150, 120, 96), "head")))
        if diagram:
            parts.append(("diagram", diagram, None))
        room = bottom - y - sum((330 if p[0] == "diagram" else p[2][2][3] - p[2][2][1]) + gap for p in parts)
        each = room // max(1, len(rows))
        for index, row in enumerate(rows):
            small = layout == "number" and index > 0  # the takeaway under the number's label
            sizes = (44, 38, 34, 30, 26) if small else (76, 66, 58, 50, 44, 38, 32, 27)
            parts.append(("row", row, fit(row, right - margin - indent - pad, max(60, each - gap - 2 * pad), sizes)))

        def height(part):
            kind, _, fitted = part
            if kind == "diagram":
                return 330
            extra = 2 * pad if kind == "row" else 0
            return fitted[2][3] - fitted[2][1] + extra

        total = sum(height(p) for p in parts) + gap * (len(parts) - 1)
        y += max(0, (bottom - y - total) // 3)  # a little above the middle reads better than dead centre
        rows_drawn = [p for p in parts if p[0] == "row"]
        for part in parts:
            kind, value, fitted = part
            tall = height(part)
            if kind == "diagram":
                rw._diagram(img, draw, value, (margin, y, right, y + tall))
            elif kind == "hero":
                font, text, bounds = fitted
                draw.multiline_text((margin - bounds[0], y - bounds[1]), text, font=font, spacing=9,
                                    fill=hero_colour)
            else:
                font, text, bounds = fitted
                index = rows_drawn.index(part)
                if boxed:
                    draw.rounded_rectangle((margin, y, right, y + tall), radius=24, outline=ink, width=4)
                elif layout == "bulletin":
                    draw.line((margin, y - 12, right, y - 12), fill=ink, width=2 if theme else 4)
                elif marker:
                    draw.ellipse((margin, y + 6, margin + 40, y + 46), fill=hero_colour)
                    if index < len(rows_drawn) - 1:
                        draw.line((margin + 20, y + 46, margin + 20, y + tall + gap + 6), fill=ink, width=3)
                draw.multiline_text((margin + indent - bounds[0], y + pad - bounds[1]), text, font=font,
                                    spacing=9, fill=ink)
            y += tall + gap
    if layout == "hardware":
        need = int(hero.split()[0])
        chips_top = 990
        width = (right - margin - 4 * 16) // 5
        for index, tier in enumerate(rw.TIERS):
            x = margin + index * (width + 16)
            fits = need <= tier
            draw.rounded_rectangle((x, chips_top, x + width, chips_top + 76), radius=14, outline=ink,
                                   fill=ink if fits else paper, width=3)
            block(f"{tier} GB", (x + 8, chips_top + 20, x + width - 8, chips_top + 66), (32, 28, 24),
                  paper if fits else ink, anchor_x="center")
        verdict = "runs" if need <= rw.TIERS[0] else "too big"
        block(f"Filled = fits.  On an {rw.TIERS[0]} GB card: {verdict}", (margin, chips_top + 96, right, 1150),
              (30, 26, 22), ink)
    draw.line((margin, 1160, right, 1160), fill=ink, width=3)
    domains = list(dict.fromkeys(re.sub(r"^https?://(?:www\.)?", "", s["url"]).split("/")[0] for s in sources))
    block("Sources · " + " · ".join(domains) + "   ·   " + footer, (margin, 1190, right, 1275), (26, 23, 20), ink,
          "regular")
    return img


def recommendations(module, item):
    _, choices = module.design_content(item)
    preferred = (item.get("poster") or {}).get("layout")
    state = module._state()["items"]
    recent = [state.get(row["id"], {}).get("poster_used") or {} for row in module.history()[:5]]
    used = [design.get("layout") for design in recent]
    if preferred not in choices:
        variants = [key for key in comic_posters.eligible(choices) if key in choices]
        if variants:
            preferred = min(variants, key=used.count)
    if preferred in choices:
        choices = {preferred: choices[preferred], **choices}
    return options(choices, used), color_choice(
        [design.get("palette") for design in recent])


def resolve(module, item, selection):
    available, color = recommendations(module, item)
    layout = selection.get("layout", "auto")
    palette = selection.get("palette", "auto")
    if palette != "auto" and palette not in PALETTES:
        raise ValueError("Unknown poster palette")
    if layout == "classic":
        return None
    if layout == "auto":
        layout = available[0]["id"]
    if layout not in {option["id"] for option in available}:
        raise ValueError("This poster layout needs different source material.")
    return {"layout": layout, "palette": color if palette == "auto" else palette}


def selected(module, entry, selection):
    """Keep saved choices stable. Legacy exports keep their design until an explicit change."""
    if selection is not None:
        return resolve(module, entry["item"], selection)
    saved = entry.get("design")
    if saved:
        return resolve(module, entry["item"], saved)
    # Never drawn: the layout picked while writing (poster.layout) is used, if the story's material fits it
    picked = (entry["item"].get("poster") or {}).get("layout")
    if picked and not entry.get("rendered_design"):
        try:
            return resolve(module, entry["item"], {"layout": picked})
        except ValueError:
            return None
    return None


QUIZ_PROMPT = "Comment karo, phir swipe →"  # the cover hero already asks "Sach ya jhooth?"


def render_cover(rw, content_for_item, item, design, host, kicker=None):
    title, choices = content_for_item(item)
    hero, rows = choices[design["layout"]]
    if design["layout"] in comic_posters.STYLES:
        layout = design["layout"]
        daily = "panels" in item
        speech = _comic_line(item) if daily else item["quote"]
        diagram = (item.get("clever") or {}).get("diagram") if layout == "whiteboard" else None
        if layout == "split_screen":
            cards = [tuple(row.split("|", 1)) for row in rows]
        elif layout == "arcade":
            context = f"Minimum GPU memory · {rows[0]}" if "hardware" in choices else rows[0]
            cards = [(hero, context)]
        elif layout == "lab_bench":
            cards = [(hero, " · ".join(rows))]
        elif layout == "whiteboard":
            cards = [(f"Step {index + 1}" if daily else "How it works", row) for index, row in enumerate(rows)]
        elif daily and item["format"] == "samjhao":
            cards = [(f"Step {i}", step) for i, step in enumerate(item["panels"][0]["steps"], 1)]
        elif daily:
            cards = [(str(panel.get("year") or "In this issue"), panel["title"]) for panel in item["panels"]]
        else:
            cards = [("Why care?", item["why"])]
        return comic_posters.page(rw, design, kicker or f"Release Watch · {item['maker']}", title, host,
                                  role=0, cards=cards, speech=speech, diagram=diagram,
                                  stats=item.get("stats", ()) if item.get("clever") else (), prop=item.get("prop"),
                                  sources=item["sources"], page_label="Swipe →")
    if "panels" in item and item.get("intro") and item["format"] != "comic" and design["layout"] != "comparison":
        rows = [*rows, item["intro"]]
    if kicker is None:
        kicker = "Daily Dose" if "panels" in item else f"Release Watch · {item.get('maker', '')}".rstrip(" ·")
    footer = "swipe →"
    if design["layout"] == "quiz" and item.get("format") == "sach_jhooth":
        footer = QUIZ_PROMPT  # the quiz cover asks the question itself, so no question page repeats the claim
    return cover(rw, kicker, title, design["layout"], design["palette"], (hero, rows), item["sources"], host,
                 (item.get("clever") or {}).get("diagram") if design["layout"] == "diagram" else None,
                 prop=item.get("prop"), footer=footer)


def continuation(rw, kicker, title, rows, sources, design, number, total, host):
    """Use the selected cover colors on readable fact pages with their own host pose."""
    return cover(rw, kicker, title, "bulletin", design["palette"], ("", rows), sources,
                 host=host, theme=design["layout"], footer=f"{number} / {total}")


def preview(module, ident, selection):
    from base64 import b64encode
    from io import BytesIO
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="clipforge-poster-") as folder:
        path = Path(folder)
        result = module._render(ident, False, preview=path, selection=selection)
        pages = []
        for name in result["files"]:
            with Image.open(path / name) as image:
                image.thumbnail((540, 675), Image.Resampling.LANCZOS)
                output = BytesIO()
                image.save(output, format="JPEG", quality=86)
            pages.append(b64encode(output.getvalue()).decode("ascii"))
        return pages


def save(module, entry, selection):
    if entry["status"] == "published":
        raise ValueError("Already posted")
    chosen = resolve(module, entry["item"], selection) or {"layout": "classic"}
    current = entry.get("design")
    if current != chosen:
        preview(module, entry["id"], chosen)
        module._store(entry["id"], design=chosen)
    return {"design": chosen}
