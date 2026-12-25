"""Early generation table conventions, named variants and creator credits."""
import re
from ._text import paragraphs, EXTRA

FIELDS = {
    "Film Simulation": "filmSimulation",
    "Dynamic Range": "dynamicRange",
    "Highlight": "highlight", "Highlights": "highlight",
    "Shadow": "shadow", "Shadows": "shadow",
    "Color": "color",
    "Noise Reduction": "noiseReduction", "Noise-Reduction": "noiseReduction",
    "High ISO NR": "noiseReduction",
    "Sharpening": "sharpness", "Sharpness": "sharpness",
    "Grain": "grain", "Grain Effect": "grain",
    "Color Chrome": "colorChrome", "Color Chrome Effect": "colorChrome",
    "White Balance": "whiteBalance",
    "Tone": "monochromaticColor", "Toning": "monochromaticColor",
    "ISO": "iso", "Exposure Compensation": "exposureCompensation",
    "Image Quality": "imageQuality", "Aspect Ratio": "aspectRatio", "Flash": "flash"
}
WB_ALIASES = {
    "Daylight Fluorescent (1)": "Fluorescent 1",
    "Fluorescent 1 (Daylight Fluorescent)": "Fluorescent 1",
    "Warm-White Fluorescent (2)": "Fluorescent 2",
    "Cloudy/Shade": "Shade",
    "AWB": "Auto",
    "Auto (use a shift on the second exposure)": "Auto",
}
# These identify the recipe creators, as distinct from the post byline.
CREDITS = {
    "mccurry-kodachrome": "Anders Lindborg & John Sevigny",
    "kodak-portra-160": "Ritchie Roesch & Piotr Skrzypek",
    "fujicolor-pro-160ns": "Anders Lindborg",
    "fujicolor-pro-400h": "Anders Lindborg & Ritchie Roesch",
    "warm-contrast": "Manuel Sechi",
    "urban-vintage-chrome": "Thomas Schwab",
    "monochrome-kodachrome": "Thomas Schwab & Ritchie Roesch",
    "ilford-delta-push-process": "K. Adam Christensen",
    "kodak-tri-x-400": "Anders Lindborg",
    "fujicolor-pro-400h-iii": "Ritchie Roesch & Mauricio",
    "kodak-tri-x-push-process": "Luis Costa",
    "mystery-chrome": "Fuji X Weekly community",
    "reggies-portra": "Reggie Ballesteros",
    "kodak-gold-v2": "Anders Lindborg",
    "kodak-brilliance": "Thomas Schwab",
    "pure-negative": "Thomas Schwab & Ritchie Roesch",
    "super-hg-astia": "Thomas Schwab",
    "serrs-500t": "Serr",
    "ilford-hp5-plus-400": "Anders Lindborg",
    "spring-provia": "Dan Allen",
    "atlantic-sunrise": "Dan Allen",
    "redscale": "Aycan Gonenc & Ritchie Roesch",
    "verano-tostado": "Ricardo Guzman",
    "kodak-t-max-400": "Thomas Schwab, Anders Lindborg & Ritchie Roesch",
    "nostalgic-emulsion": "Joy & Ritchie Roesch",
    "kodak-ektachrome-100sw": "Ilya Struzhkov & Ritchie Roesch",
}
DOUBLE = {'bleach-bypass', 'split-toned-b-w', 'vintage-color-fade', 'faded-monochrome', 'faded-color'}
PRO_SERIES = {"fujicolor-pro-160ns", "fujicolor-pro-400h"}
PRO_VARIANTS = ["Box Speed", "Pulled -1", "Pulled -2", "Pushed +1", "Pushed +2", "Pushed +3", "Pushed +4"]
BLOCK_COUNTS = {
    "vintage-eterna": 3, "sepia": 3, "expired-eterna": 2,
    "vintage-color-fade": 2, "bleach-bypass": 2, "split-toned-b-w": 2,
    **{key: 7 for key in PRO_SERIES},
}
APPROXIMATE = {
    "atlantic-sunrise", "reggies-portra", "kodak-gold-v2", "kodak-brilliance",
    "pure-negative", "timeless-negative", "eterna-v2", "super-hg-astia",
    "serrs-500t", "ilford-ortho-plus-80",
}
def signed(value):
    n = int(value)
    return f"{n:+d}" if n else "0"

def wb(value):
    mode, _, shift = value.partition(",")
    result = {"whiteBalance": WB_ALIASES.get(mode, mode)}
    if shift:
        m = re.fullmatch(r"\s*([+\-]?\d) Red\s*[&,]\s*([+\-]?\d) Blue", shift)
        if not m:
            raise ValueError(f"Unrecognized WB: {value}")
        result.update(wbRed=signed(m[1]), wbBlue=signed(m[2]))
    else:
        # A plain WB mode is reproduced with the shift centered. This is
        # different from a B&W recipe which does not specify any WB at all.
        result.update(wbRed="0", wbBlue="0")
    return result

def normalize_iso(value):
    limit = re.fullmatch(r"Auto,? up to (?:ISO )?(\d+)(?: \(typically\))?", value)
    if limit:
        return "Auto, up to ISO " + limit[1]
    if value in ("Auto between 3200 & 12800", "Auto, ISO 3200 to ISO 12800"):
        return "Auto, ISO 3200 to 12800"
    return value.removeprefix("ISO ").replace(" – ", " to ")

def parse(block, row):
    key = row["id"]
    settings, notes = {}, []
    for line in block.splitlines():
        if line in ("Exposure 1", "Exposure 2"):
            continue
        label, sep, raw = line.partition(":")
        value = raw.strip()
        if not sep:
            if line.startswith("ISO "):
                label, value = "ISO", line[4:]
            else:
                label, value = "Film Simulation", line
        if label in ("Clarity", "Color Chrome FX Blue", "Color Chrome Effect Blue"):
            # None of these fields is present in the X-T3 menus.
            if key not in EXTRA and key not in {"mccurry-kodachrome", "kodak-tri-x-400", "kodak-t-max-400", "verano-tostado"}:
                raise ValueError(f"Check X-T3 compatibility for {key}: {line}")
            continue
        if label == "Highlight & Shadow":
            settings["highlight"] = settings["shadow"] = signed(value)
            continue
        field = FIELDS[label]
        if field in settings:
            raise ValueError(f"Duplicate field for {key}: {line}")
        if field == "filmSimulation":
            value = {"PRO Neg. STD": "PRO Neg. Std", "Provia/STD": "Provia"}.get(value, value)
            if value.startswith(("Acros (", "Monochrome (", "Acros/")):
                notes.append("Optional color filters: " + ("R, G." if value.startswith("Acros/") else "Y, R, G."))
                value = value.split(" ")[0].split("/")[0]
        elif field == "whiteBalance":
            settings.update(wb(value))
            continue
        elif field == "grain":
            value = value.split(",")[0]
        elif field == "colorChrome" and "Off" in value:
            value = "Off"
        elif field in ("color", "highlight", "shadow", "sharpness", "noiseReduction", "monochromaticColor"):
            if field == "monochromaticColor" and value.startswith("WC "):
                value = value[3:].split(",")[0]
            value = signed(value.split()[0])
        elif field == "iso":
            value = normalize_iso(value)
        elif field == "exposureCompensation":
            value = re.sub(r"(?<=\d)-(?=\d/)", " ", value.replace("+ ", "+"))
        settings[field] = value
    if row["group"] == "III":
        settings.setdefault("colorChrome", "Off")
    return settings, notes


def required(pattern, text):
    match = re.search(pattern, text, re.I)
    if not match:
        raise ValueError("The article no longer describes the expected model adjustment.")
    return match


def contrast(settings, text):
    for level in ("Mid", "Low", "High"):
        result = settings.copy()
        if level != "Mid":
            high, shadow = required(level + r" contrast, set Highlight to ([+-]?\d) and Shadow to ([+-]?\d)", text).groups()
            result.update(highlight=signed(high), shadow=signed(shadow))
        yield level, result


def adapt(key, settings, text):
    # Extract generation-specific changes from the article itself. The source
    # contains a few original and alternate values in prose rather than tables.
    if key == "ilford-ortho-plus-80":
        value = settings["whiteBalance"]
        if not re.fullmatch(r"\d{4}K", value):
            raise ValueError("Unknown Kelvin adjustment")
        # Round to the nearest supported early-body menu position.
        n = int(value[:-1])
        settings["whiteBalance"] = f"{min((6300, 6700, 7100, 7700), key=lambda v:abs(v-n))}K"
        if abs(n-int(settings["whiteBalance"][:-1]))>150:
            raise ValueError("Review the updated Kelvin value")
    if key == "kodak-gold-v2":
        settings["whiteBalance"] = required(r"X-T3 and X-T30[^.]*White Balance (\d{4}K)", text)[1]
    if key == "eterna-v2":
        mode, hi, sh, sharp = required(r"X-T3 and X-T30[^.]*using (Auto) white balance[^.]*Highlight to ([+-]?\d) and Shadow to ([+-]?\d) plus Sharpness to ([+-]?\d)", text).groups()
        settings.update(whiteBalance=mode, highlight=hi, shadow=sh, sharpness=sharp)
    if key == "kodak-t-max-400":
        hi, sh = required(r"using ([+-]?\d) Highlight and ([+-]?\d) Shadow instead", text).groups()
        settings.update(highlight=hi, shadow=sh, monochromaticColor=required(r"using ([+-]?\d) \(warm\)", text)[1])
    if key == "fujicolor-npl-160-tungsten":
        settings["iso"] = "Auto, up to ISO " + required(r"maximum ISO to (\d+)", text)[1]


def article(row, html):
    key = row["id"]
    text = " ".join(paragraphs(html))
    ps = list(paragraphs(html))
    indices = [i for i,p in enumerate(ps) if re.search(r"\b(?:Noise[ -]Reduction|High ISO NR)\s*:", p, re.I)]
    if len(indices) != BLOCK_COUNTS.get(key, 1):
        raise ValueError(f"Review changed article {key}: found {len(indices)} blocks")
    base = dict(row, articleAuthor=row["author"], author=CREDITS.get(key, row["author"]))
    if key in APPROXIMATE and ("X-T3" not in " ".join(ps) or "X-T30" not in " ".join(ps)):
        raise ValueError(f"Review model adaptation for {key}")
    if key == "spring-provia":
        # Only the inline original applies to X-T3. The table is a newer-body variant.
        original = required(
            r"Spring Provia—use ([^,]+), (DR\d+), Grain Effect (\w+), Color Chrome Effect (\w+), "
            r"Color Chrome FX Blue Off, White Balance ([^,]+), WB Shift ([+-]?\d) Red & ([+-]?\d) Blue, "
            r"Highlight ([+-]?\d), Shadow ([+-]?\d), Color ([+-]?\d), Sharpness ([+-]?\d), High ISO NR ([+-]?\d), and Clarity 0",
            text)
        keys = ["filmSimulation", "dynamicRange", "grain", "colorChrome", "whiteBalance",
                "wbRed", "wbBlue", "highlight", "shadow", "color", "sharpness", "noiseReduction"]
        yield dict(base, settings=dict(zip(keys, original.groups())), notes=[])
        return
    if key in PRO_SERIES:
        for i, (where, variant) in enumerate(zip(indices, PRO_VARIANTS)):
            name = row["name"] + " " + variant
            if ps[where-1].casefold() != name.casefold():
                raise ValueError((key, variant, ps[where-1]))
            settings, notes = parse(ps[where], row)
            item = dict(base, name=name, settings=settings, notes=notes, variant=variant)
            if i:
                suffix = variant.lower().replace(" ", "-").replace("+", "").replace("--", "-")
                item.update(id=key + "-" + suffix, parentID=key)
            yield item
        return
    # Sepia's second block is explicitly titled for III/X-T3/X-T30.
    # Vintage Eterna's first block is for the X-H1/X-T3/X-T30.
    # Expired Eterna's second block is for cameras lacking Eterna.
    chosen = indices[1 if key == "sepia" else 0]
    settings, notes = parse(ps[chosen], row)
    adapt(key, settings, text)
    item = dict(base, settings=settings, notes=notes)
    if key == "kodachrome-64":
        shadow, color, grain, sharp = required(
            r"Kodachrome 25[^.]*Shadow to ([+-]?\d), Color to ([+-]?\d), Grain to (\w+), and Sharpness to ([+-]?\d)", text).groups()
        yield item
        yield dict(item, id="kodachrome-25", parentID=key, name="Kodachrome 25",
                   settings=dict(settings, shadow=shadow, color=color, grain=grain, sharpness=sharp))
        return
    if key == "kodak-tri-x-400":
        for version, changed in contrast(settings, text):
            variant = version + " Contrast"
            trix = dict(item, variant=variant, name=row["name"] + " " + variant, settings=changed)
            if version != "Mid":
                trix.update(id=key + "-" + version.lower(), parentID=key)
            yield trix
        return
    if key in DOUBLE:
        if len(indices) == 2:
            second, _ = parse(ps[indices[1]], row)
        else:
            both = settings["exposureCompensation"]
            first_ev, second_ev = both.split(" (main exposure), ")
            settings["exposureCompensation"] = first_ev
            second = dict(settings, exposureCompensation=second_ev.removesuffix(" (second exposure)"))
            if key == "faded-color":
                # The choice of the second shift depends on the desired tint.
                del second["wbRed"], second["wbBlue"]
        item["secondSettings"] = second
    yield item
