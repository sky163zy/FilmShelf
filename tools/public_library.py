"""Build the independent FilmShelf example catalog using only the Python standard library.

Run: python tools/public_library.py --output build/public
The target may be reused only if its existing files belong to this generator.
"""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import struct
import tempfile

SOURCE = "https://github.com/sky163zy/FilmShelf/blob/main/docs/SOURCES.md"
# All examples use still-camera settings. These are menu targets, not hardware tests.
FAMILIES = {
    "Early IV": "X-T3|X-T30",
    "III": "X-T20|X-T2|X-Pro2|X100F|X-E3|X-H1",
    "IV": "X100V|X-Pro3|X-T4|X-S10|X-E4|X-T30 II",
    "V": "X-H2S|X-H2|X-T5|X-S20|X100VI|X-T50|X-M5|X-E5|X-T30 III",
    "VI": "X-T6",
    "GFX": "GFX 50S|GFX 50R|GFX100|GFX100S|GFX 50S II|GFX100 II|GFX100S II|GFX100RF",
    "II": "X100S|X100T|X-E2|X-E2S|X-T1|X-T10|X70|X20|X30|XQ1|XQ2",
    "I": "X-Pro1|X-E1|X-M1",
    "Bayer": "X100|X-A1|X-A2|X-A3|X-A5|X-A7|X-A10|X-A20|XF10|X-T100|X-T200",
    "EXR": "XF1|X10|X-S1",
}
CAMERAS = [(g, m) for g, models in FAMILIES.items() for m in models.split("|")]

# Each palette goes from sky to horizon, sun, distance, midground and foreground.
# Settings vary in simulation, highlight, shadow, color, red shift and blue shift.
LOOKS = [
    ("Harbor Linen", "海港亚麻", "Provia", -1, -1, -1, 1, -1,
     "94bcc3 f1ddbc fff4d5 93aaa4 457b80 183d48",
     "在海边拍白帆时稍微压低高光，让帆布和水面的反光都有层次。对准白帆测光，先检查最亮的折痕。",
     "Try a white sail against sunlit water. Meter the canvas and check the brightest fold before framing the reflection."),
    ("Clay Quarter", "陶色街区", "Classic Chrome", 0, 1, 1, 2, -2,
     "c67f61 f4bb83 ffe2ab b65f43 723b36 35282d",
     "趁太阳快落到屋顶时拍砖墙。暖色偏移会突出烧陶般的红褐色，留一小块背阴的墙面作对照。",
     "Look for low sun on brick walls. Leave a small wall in shade so the warm red tones stand out."),
    ("Mist Between Pines", "松间薄雾", "Astia", -2, -1, -1, -1, 1,
     "9db6a2 efe8c8 fff6db a3ae8b 547567 193f3d",
     "雨后沿山路找远近两排树。阴影拉浅一档，给深绿的松针留出空间，也让远处的雾显得更厚。",
     "After rain, line up two ridges of trees. Softer shadows keep detail in the nearest pines as the distant ridge fades into mist."),
    ("Night Crossing", "夜渡", "Acros", 1, 2, None, 0, 0,
     "303439 999da0 f4f2ec 717374 3b3d3f 121419",
     "试拍傍晚水边的剪影。把明亮的月面放在画面一侧，让船和倒影分开，观察深黑处是否还保留轮廓。",
     "Place the evening moon off center and separate a boat from its reflection. Check whether the darkest silhouette still has an edge."),
    ("Apricot Ridge", "杏黄山脊", "Velvia", -1, 0, 1, 1, -2,
     "e9a367 f4d09d fbf3c1 dc9756 9c5037 542a2f",
     "第一束阳光落在山脊时试用。稍暖的日光白平衡会强化金黄色，拍摄前可检查红色通道是否溢出。",
     "Try the first light on a ridge. A warm daylight balance brings out gold tones. Check the red channel for clipping."),
    ("Lantern Tide", "灯塔潮汐", "PRO Neg. Std", -1, 1, 0, 0, 2,
     "635d8c e8a092 f8e4c1 967293 514569 251f40",
     "在蓝调时刻让暖灯与紫蓝色海面同框。如果天空还很亮，先按天空曝光，再检查灯光附近的色彩。",
     "Pair a warm beacon with blue-hour water. Expose for the sky first, then check the color around the lamp."),
    ("Silver Blocks", "银灰街角", "Monochrome", 0, 1, None, 0, 0,
     "898989 e7e7e7 f9f9f9 b0b0b0 5d5d5d 242424",
     "在街角等一束斜光。用窗框和楼顶重复的方形构图，看看明暗交界处能否形成清楚的线。",
     "Wait for diagonal light at a street corner. Use repeating roofs and window frames to draw a clear line between light and shadow."),
    ("Glacier Steps", "冰川台阶", "Provia", -1, 1, 0, -2, 2,
     "6591af d3e1dc f8f3d8 86b0bf 407986 143848",
     "冷色偏移适合阴天的山谷。把近处的深色岩石留在画面下方，和远处的蓝灰色山坡形成明暗对比。",
     "Try a cool shift in an overcast valley. Keep dark rocks at the bottom of the frame to contrast with the blue slopes in the distance."),
]


def signed(n):
    return f"{n:+d}" if n else "0"


def recipes():
    for name, zh, base, high, shadow, color, red, blue, _, zh_text, en_text in LOOKS:
        key = "shelf-" + name.lower().replace(" ", "-")
        simple = base in ("Provia", "Velvia", "Astia", "Monochrome") and abs(high) <= 1
        groups = ["III", "IV", "V", "VI", "GFX"]
        if simple:
            groups += ["I", "II", "Bayer", "EXR"]
        models = [m for family, m in CAMERAS if family in groups or family == "Early IV"]
        settings = dict(filmSimulation=base, dynamicRange="DR100", whiteBalance="Daylight",
                        wbRed=signed(red), wbBlue=signed(blue), highlight=signed(high),
                        shadow=signed(shadow), sharpness="0", noiseReduction="0")
        if color is not None:
            settings["color"] = signed(color)
        if not simple:
            settings["grain"] = "Weak" if base == "Acros" else "Off"
        yield dict(id=key, name=name, zh=zh, author="FilmShelf", articleAuthor="FilmShelf",
                   source=SOURCE, original=True, date="2026-12-25", settings=settings,
                   group=groups[0], groups=groups, models=models, modelSettings={},
                   photoID=key, photoURL="", approximate=False, usbXT3=True,
                   zhText=zh_text, enText=en_text,
                   notesZH=["FilmShelf 原创示例。配图为程序绘制的配色示意。"],
                   notes=["FilmShelf example. The illustration shows a color palette."])


def blend(a, b, fraction):
    return tuple(round(u + (v - u) * fraction) for u, v in zip(a, b))


def poster(index):
    """A 192 by 128 grid of solid tiles. Each illustration includes six swatches."""
    colors = [tuple(bytes.fromhex(code)) for code in LOOKS[index][8].split()]
    top, light, sun, far, middle, dark = colors
    cx, cy = [(136, 41), (51, 34), (110, 39), (61, 26),
              (137, 36), (119, 34), (123, 37), (61, 28)][index]
    for y in range(128):
        sky = blend(top, light, min(1, y / 78))
        water = blend(light, middle, max(0, (y - 74) / 44))
        for x in range(192):
            if y >= 118:
                yield colors[x // 32]
                continue
            c = sun if (x-cx)**2 + (y-cy)**2 < 14**2 else sky
            a = x / 21 + index
            if y >= 58 + 9*math.cos(a) + 3*math.sin(3*a):
                c = far
            if index in (0, 3, 5):
                if y >= 70 + 4*math.sin(a) and abs(x-96) > 49:
                    c = middle
                if y >= 74:
                    c = water
                    if abs(x-cx+4*math.cos(y)) < (y-69)/4 and y % 4 in (1, 2):
                        c = sun
                if index == 5:
                    if y > 118 - max(0, 80-x) * .58:
                        c = dark
                    if 47 <= y <= 99 and abs(x-47) <= 3+(y-47)/11:
                        c = dark if x > 47 or 63 < y < 71 else light
                    if 39 <= y < 49 and abs(x-47) <= 5:
                        c = sun if 40 < y < 46 else dark
                    if 34 <= y < 39 and abs(x-47) <= y-33:
                        c = dark
                else:
                    bx = 57 if not index else 135
                    if 55 <= y <= 84 and (-.52*(y-55) < x-bx < 0 or 1 < x-bx < .41*(y-58)):
                        c = sun if not index else dark
                    if 86 <= y <= 90 and abs(x-bx) < 107-y:
                        c = dark
                if y > 108 + 9*math.sin(x/29+index):
                    c = dark
            elif index in (1, 6):
                for layer, shade in enumerate((middle, dark)):
                    i, j = divmod(x + layer*12, 21)
                    roof = 64 + 27*layer + ((17*i+9*index+layer*11) % 36) - 18
                    if y >= roof:
                        c = shade
                        if 3 <= j <= 16 and j % 5 < 2 and 4 <= y-roof and (y-roof)%8 in (4, 5, 6):
                            c = sun if (i + y//8 + j//5)%5 == 0 else blend(top, shade, .8)
            else:
                if y >= 76 + 9*math.sin(a/1.2) + 2*math.cos(a*1.9):
                    c = middle
                ground = 94 + 11*math.cos(a/1.5)
                if y >= ground:
                    c = dark
                if index == 2:
                    off = abs((x+3)%13-6)
                    height = 17 + (x+3)//13 * 11 % 15
                    if 0 < ground-y < height-4*off:
                        c = dark
            yield c


def jpeg(tiles):
    """Encode flat 8×8 tiles as baseline JPEG with DC values and no AC terms."""
    def segment(tag, data):
        return bytes((255, tag)) + struct.pack(">H", len(data)+2) + data

    header = b"\xff\xd8" + segment(0xe0, b"JFIF\0\1\1\0\0\1\0\1\0\0")
    header += segment(0xdb, bytes([0] + [8]*64))
    header += segment(0xc0, struct.pack(">BHHB", 8, 1024, 1536, 3) + bytes([1,17,0,2,17,0,3,17,0]))
    # Four bits encode each DC category (0..8). One zero bit ends each block.
    header += segment(0xc4, bytes([0,0,0,0,9] + [0]*12 + list(range(9)) + [16,1] + [0]*16))
    header += segment(0xda, bytes([3,1,0,2,0,3,0,0,63,0]))
    prev = [0, 0, 0]
    raw = bytearray()
    bits = length = 0
    for r, g, b in tiles:
        values = (round(.299*r + .587*g + .114*b) - 128,
                  round(-.168736*r - .331264*g + .5*b),
                  round(.5*r - .418688*g - .081312*b))
        for plane, dc in enumerate(values):
            delta = dc - prev[plane]
            prev[plane] = dc
            size = delta.bit_length()
            amplitude = delta if delta >= 0 else delta + (1 << size) - 1
            bits = (((bits << 4 | size) << size) | amplitude) << 1
            length += size + 5
            while length >= 8:
                length -= 8
                raw.append(bits >> length)
                bits &= (1 << length) - 1
    if length:
        raw.append(((bits+1) << (8-length))-1)
    return header + bytes(raw).replace(b"\xff", b"\xff\x00") + b"\xff\xd9"


def build(output):
    import sqlite3
    output.mkdir(parents=True, exist_ok=True)
    entries = list(recipes())
    catalog = output / "recipes.sqlite"
    photos = output / "photos"
    if catalog.is_symlink() or photos.is_symlink():
        raise ValueError("Choose a local output directory without symlinks.")
    if catalog.exists():
        with closing(sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != 0x46534844:
                raise ValueError("Refusing to replace a non-demo catalog. Choose a separate output directory.")
    names = {row["photoID"] + ".jpg" for row in entries}
    if photos.exists() and any(p.name not in names or not p.is_file() or p.is_symlink() for p in photos.iterdir()):
        raise ValueError("The target contains other photos. Choose a separate output directory.")
    with tempfile.TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)
        with closing(sqlite3.connect(stage / "recipes.sqlite")) as db:
            db.executescript("""
                PRAGMA application_id = 0x46534844;
                PRAGMA user_version = 2;
                CREATE TABLE cameras(family TEXT, model TEXT PRIMARY KEY);
                CREATE TABLE compatible(recipe TEXT, model TEXT, PRIMARY KEY(recipe,model));
                CREATE TABLE recipes(id TEXT PRIMARY KEY, name TEXT NOT NULL, zh TEXT NOT NULL, json TEXT NOT NULL);
            """)
            db.executemany("INSERT INTO cameras VALUES (?,?)", CAMERAS)
            for i, row in enumerate(entries):
                db.execute("INSERT INTO recipes VALUES (?,?,?,?)",
                           (row["id"], row["name"], row["zh"], json.dumps(row, ensure_ascii=False)))
                db.executemany("INSERT INTO compatible VALUES (?,?)", ((row["id"], m) for m in row["models"]))
                (stage / (row["photoID"] + ".jpg")).write_bytes(jpeg(poster(i)))
            db.commit()
        photos.mkdir(exist_ok=True)
        for name in names:
            (stage / name).replace(photos / name)
        (stage / "recipes.sqlite").replace(catalog)
    print(f"Created {len(entries)} original recipes and illustrations for {len(CAMERAS)} camera filters.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True, help="Dedicated destination for recipes.sqlite and photos/")
    build(cli.parse_args().output)
