"""Local, parameter-based bilingual labels. No article prose or translation API."""
import re

# This is a token glossary, not a lookup table of article names or translations.
_WORDS = {}
for pair in """
kodak=柯达 fujicolor=富士彩色 fujichrome=富士反转 fujifilm=富士 fuji=富士 negative=负片 neg=负片 positive=正片
pro=专业 color=彩色 portra=波特拉 chrome=反转片 classic=经典 kodachrome=柯达克罗姆 eterna=永恒 superia=超级
vintage=复古 monochrome=单色 film=胶片 velvia=维尔维亚 expired=过期 pushed=增感 push=增感 pulled=减感
summer=夏日 gold=金色 provia=普罗维亚 cinestill=电影胶片 analog=模拟 ilford=伊尔福 ektachrome=艾克塔克罗姆
contrast=反差 agfa=爱克发 plus=增强 kodacolor=柯达彩色 slide=反转片 astia=阿斯蒂亚 process=冲洗
max=极致 nostalgic=怀旧 vision=电影 super=超级 retro=复古 low=低 print=冲印 warm=暖调 bleach=漂白
bypass=跳过 sepia=棕褐 reala=瑞拉 faded=褪色 fade=褪色 filter=滤镜 arizona=亚利桑那 vibrant=鲜活 vivid=鲜明
aerochrome=红外反转 elite=精英版 industrial=工业 cross=交叉 high=高 blue=蓝色 emulsion=乳剂 ultramax=极限
acros=阿克罗斯 timeless=隽永 without=无 indoor=室内 vericolor=专业彩色 mccurry=麦凯瑞 cinematic=电影
polaroid=宝丽来 night=夜色 nights=夜晚 box=标称 speed=感光度 porto=波尔图 urban=都市 lomography=乐魔
redscale=红调 dramatic=戏剧感 mid=中等 verano=夏日 tostado=焦糖 everyday=日常 ektar=艾克塔 optima=优选
cine=电影 teal=青绿 scala=斯卡拉 atlantic=大西洋 sunrise=日出 brilliance=光彩 pure=纯净 ortho=正色
royal=皇家 old=老式 with=带 diffusion=柔光 pacific=太平洋 blues=蓝调 nostalgia=怀旧 natura=自然
scanned=扫描版 standard=标准 agfachrome=爱克发反转 ultra=超感 angouleme=昂古莱姆 bright=明亮
pan=全色 ace=王牌 sun=阳光 americana=美式风情 tone=色调 fortia=浓彩 winter=冬日 golden=金色
jeff=杰夫 davenport=达文波特 sensia=森西亚 overexposed=过曝 delta=德尔塔 noir=黑调 split=分离
toned=调色 cyanotype=蓝晒 improved=改良 mystery=神秘 tungsten=钨丝灯 agfacolor=爱克发彩色 melancholy=忧郁
aged=陈年 part=篇章 spring=春日 style=风格 definition=清晰 dreams=梦境 september=九月 vibes=氛围
premium=精选 magenta=洋红 vista=景致 creamy=奶油 nature=自然 neon=霓虹 grizzly=灰熊 ride=旅途
key=调 rockwell=洛克威尔 muted=柔和 metropolis=大都会 silver=银色 sol=太阳 moody=情绪
black=黑 white=白 infrared=红外 easy=轻松 appalachian=阿巴拉契亚 air=空气 california=加州 texas=德州
copenhagen=哥本哈根 amber=琥珀 azure=天青 fluorescent=荧光 bronze=青铜 cinema=电影 neopan=尼奥潘
reduced=减弱 universal=通用 city=都市 soft=柔和 hard=硬调 forte=浓郁 platinum=铂金 yosemite=优胜美地
red=红色 faux=仿制 reminiscent=追忆 cool=冷调 cotton=棉花 candy=糖果 natural=自然 punchy=强烈
apocalyptic=末日 glow=辉光 portrait=人像 daylight=日光 light=光影 sunset=日落 green=绿色 landscape=风光
street=街头 rain=雨中 fog=雾气 beach=海滩 evening=黄昏 morning=清晨 shadows=阴影
""".split():
    word, meaning = pair.split("=")
    _WORDS[word] = meaning

_SIM = {
    "Provia": "标准", "Astia": "柔和", "Velvia": "鲜艳", "Classic Chrome": "经典正片",
    "Classic Neg.": "经典负片", "Nostalgic Neg.": "怀旧负片", "Reala Ace": "瑞拉",
    "Forte Chrome": "浓彩正片", "Eterna": "电影", "Eterna Bleach Bypass": "电影漂白绕过",
    "PRO Neg. Hi": "高反差专业负片", "PRO Neg. Std": "标准专业负片",
    "Monochrome": "单色", "Acros": "阿克罗斯黑白", "Sepia": "棕褐色",
}
_WB = {"Daylight": "日光", "Shade": "阴影", "Auto": "自动", "Custom": "自定义", "Incandescent": "白炽灯",
       "Auto White Priority": "自动白色优先", "Auto Ambience Priority": "自动环境优先", "Underwater": "水下"}


def _title(name, base):
    name = re.sub(r"\bB\s*&\s*W\b", "黑白", name)
    name = re.sub(r"\bBleach Bypass\b", "漂白绕过", name, flags=re.I)
    text = re.sub(r"\b[A-Za-z]+\b", lambda m: _WORDS.get(m[0].lower(), m[0]), name)
    text = re.sub(r"(?<=[一-龥]) +(?=[一-龥])", "", text)
    if not re.search("[一-龥]", text):
        text = base + "风格 · " + text
    return text


def describe(row):
    s = row["settings"]
    simulation = s["filmSimulation"]
    base = _SIM.get(simulation.split("+")[0], "胶片")
    row["zh"] = _title(row["name"], base)
    row["generatedDescription"] = True
    zh = [f"以{base}（{simulation}）为基础。"]
    en = [f"Based on {simulation}."]
    if "highlight" in s and "shadow" in s:
        hi, lo = s["highlight"], s["shadow"]
        zh.append(f"高光 {hi}，阴影 {lo}。")
        en.append(f"Highlights {hi}, shadows {lo}.")
        if float(hi) < 0 and float(lo) <= 0:
            zh.append("可在明暗反差较大的场景中试拍，观察亮部和暗部的过渡。")
            en.append("Try a high-contrast scene and check the transitions at both ends of the tone range.")
        elif float(lo) > 0:
            zh.append("暗部较深，拍摄时留意背光区域的细节。")
            en.append("Look for deep shadows and check detail in backlit areas.")
        elif float(hi) > 0:
            zh.append("亮部反差较强，建议先检查白色物体的纹理。")
            en.append("Check textured whites first, as this setting increases contrast in the highlights.")
    elif "dynamicRangePriority" in s:
        zh.append("通过动态范围优先设置调节反差。")
        en.append("Contrast is controlled using D Range Priority.")
    if "whiteBalance" in s:
        mode = s["whiteBalance"]
        wb = _WB.get(mode, mode.replace("Fluorescent", "荧光灯"))
        shift = f" (R {s['wbRed']} / B {s['wbBlue']})" if "wbRed" in s else ""
        zh.append(f"白平衡采用{wb}{shift}。")
        en.append(f"White balance uses {mode}{shift}.")
    if s.get("grain") in ("Strong", "Weak"):
        zh.append("颗粒感明显。" if s["grain"] == "Strong" else "保留轻微颗粒感。")
        en.append("Grain is pronounced." if s["grain"] == "Strong" else "Grain is subtle.")
    zh.append("以上为参数摘要，创作背景请见原文。")
    en.append("This summary is generated from the settings. See the original article for context.")
    row["zhText"], row["enText"] = "".join(zh), " ".join(en)
    notes = []
    for note in row["notes"]:
        if note.startswith("Optional color filters:"):
            notes.append(("可选彩色滤镜" + note.partition(":")[2].rstrip(".") + "。", note))
    if row.get("secondSettings"):
        notes.append(("多重曝光需分别设置，第二次曝光的拍摄方法请查看原文。",
                      "Set each exposure separately. See the article for the second frame."))
    if row["approximate"]:
        notes.append(("X-T3 近似适配，实际成色可能不同。", "Approximate X-T3 adaptation. Results may differ."))
    if row["id"] == "ilford-ortho-plus-80":
        notes.append(("色温取相机最接近的可用值。", "The color temperature is rounded to the nearest available value."))
    if "IR" in row["groups"]:
        notes.append(("请确认机身改装及所需滤镜。", "Check the camera conversion and required filters."))
    if "Video" in row["groups"]:
        notes.append(("视频专用，请参考原文的录像设置。", "For video only. Consult the article for recording settings."))
    row["notesZH"] = [a for a, _ in notes]
    row["notes"] = [b for _, b in notes]
