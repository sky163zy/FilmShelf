"""Decode public recipe parameter blocks without copying article text."""
import re
from ._text import paragraphs
from ._legacy import CREDITS, FIELDS, WB_ALIASES, normalize_iso, contrast, required

ORIGINALS = {
    'mccurry-kodachrome', 'kodak-tri-x-400', 'kodak-t-max-400', 'verano-tostado',
    'monochrome-negative', 'spring-provia', 'atlantic-sunrise', 'reggies-portra',
    'kodak-gold-v2', 'kodak-brilliance', 'pure-negative', 'timeless-negative',
    'eterna-v2', 'super-hg-astia', 'serrs-500t', 'ilford-hp5-plus-400', 'ilford-ortho-plus-80',
}
# The X-T3 archive only included one of the following articles' several tables.
OLD_VARIANTS = {
    ('vintage-eterna', 1): ('iv', 'Vintage Eterna', ['IV']),
    ('vintage-eterna', 2): ('v', 'Vintage Eterna', ['V']),
    ('expired-eterna', 1): ('iii', 'Expired Eterna', ['III']),
    ('sepia', 0): ('iv', 'Sepia', ['IV']),
    ('sepia', 2): ('i-ii', 'Sepia', ['I', 'II', 'Bayer']),
}
NAMED_TABLES = {
    'kodachrome-ii-kodachrome-ii-v2': ['Kodachrome II','Kodachrome II v2'],
    'kodaneg-vc-nc': ['KodaNeg VC (with Diffusion Filter)','KodaNeg NC (with Diffusion Filter)',
                     'KodaNeg VC (without filter)','KodaNeg NC (without filter)'],
    'indoor-angouleme': ['Vibrant Arizona','Vibrant Arizona','Indoor Angouleme','Indoor Angouleme'],
    'expired-slide-expired-slide-v2':['Expired Slide','Expired Slide v2'],
    'kodak-ektachrome-e100vs-v1-v2':['Kodak Ektachrome E100VS v1','Kodak Ektachrome E100VS v2'],
    'classic-chrome-ii':['Classic Chrome','Velvia','Monochrome'],
    'classic-chrome-bayer':['Classic Chrome','Velvia','Monochrome'],
}
# Match labels independent of capitalization, dash style and extra spaces.
def key(name):
    return re.sub('[^a-z0-9]', '', name.lower())


LABELS = {key(k): v for k,v in FIELDS.items()}
LABELS.update({
    'clarity':'clarity', 'colorchromefxblue':'colorChromeBlue',
    'colorchromeeffectblue':'colorChromeBlue', 'colorchromeblue':'colorChromeBlue',
    'toning':'monochromaticColor','monochromaticcolor':'monochromaticColor',
    'monochromaticcolortoning':'monochromaticColor',
    'bwtoning':'monochromaticColor','grainstrength':'grain', 'grainsize':'grainSize',
    'drangepriority':'dynamicRangePriority', 'dynamicrangepriority':'dynamicRangePriority',
    'areaoptimaldynamicrange':'areaOptimalDR', 'areaoptimaldynamicrangenight':'areaOptimalDRNight',
    'wb':'whiteBalance','wbshift':'wbShift','whitebalanceshift':'wbShift',
    'dr':'dynamicRange', 'drange':'dynamicRange',
    'highisonoisereduction':'noiseReduction','nr':'noiseReduction',
    'sharpen':'sharpness','sharpeness':'sharpness','film':'filmSimulation','filmsim':'filmSimulation',
    'highlightsandshadows':'both','highlightshadow':'both', 'highlightsshadow':'both',
    'highlightshadows':'both','highlightsshadows':'both',
    'colorchromeeffectcolorchromeeffectblue':'bothChrome',
    'colorchromeeffectcolorchromefxblue':'bothChrome',
    'shadowtone':'shadow','highlighttone':'highlight',
    'filters':'filters', 'interframenr':'interframeNR',
})
SIMULATIONS = {
    'classicnegative':'Classic Neg.', 'classicneg':'Classic Neg.', 'classicchrome':'Classic Chrome',
    'nostalgicnegative':'Nostalgic Neg.', 'nostalgicneg':'Nostalgic Neg.',
    'realaace':'Reala Ace', 'provia':'Provia','proviastd':'Provia','proviastandard':'Provia',
    'astia':'Astia','astiasoft':'Astia','velvia':'Velvia','velviavivid':'Velvia',
    'proneghi':'PRO Neg. Hi','pronegstd':'PRO Neg. Std','pronegativestd':'PRO Neg. Std','pronegativehi':'PRO Neg. Hi',
    'eterna':'Eterna','eternacinema':'Eterna','eternableachbypass':'Eterna Bleach Bypass',
    'bleachbypass':'Eterna Bleach Bypass','sepia':'Sepia','fortechrome':'Forte Chrome',
}
NUM = re.compile(r'^[+\-]?\s*\d+(?:\.\d+)?')


def simulation(raw):
    value = raw.split(' (')[0].strip()
    mono = re.fullmatch(r'(Acros|Monochrome)\s*(?:\+\s*(Ye?|R|G))?', value, re.I)
    if mono:
        suffix = {'y':'+Ye', 'ye':'+Ye', 'r':'+R', 'g':'+G', '':''}[(mono[2] or '').lower()]
        return mono[1].title()+suffix
    return SIMULATIONS.get(key(value))


def number(raw):
    n = NUM.match(raw)
    if not n:
        return raw
    value = float(n[0].replace(' ', ''))
    return f'{value:+g}' if value else '0'


def setting_line(line):
    label, colon, value = line.partition(':')
    if colon:
        return LABELS.get(key(label)), value.strip()
    if line.startswith('ISO '):
        return 'iso',line[4:]
    if match := re.fullmatch(r'Dynamic Range\s+(DR[0-9]+|DR-Auto)', line, re.I):
        return 'dynamicRange',match[1]
    if simulation(line) and len(line) < 90:
        return 'filmSimulation',line
    return None, line


def shifts(text):
    result = {}
    for value, channel in re.findall(r'([+-]?\s*\d+)\s*(Red|Blue)\b',text,re.I):
        field = 'wb'+channel.title()
        if field in result:
            raise ValueError("Duplicate white-balance channel")
        result[field] = number(value.strip())
    return result


def parse(lines):
    settings = {}
    other = []
    for line in lines:
        line = line.replace('−','-').replace('–','-').replace('‑','-').strip()
        kind, raw = setting_line(line)
        if not kind or not raw or kind in settings:
            other.append(line)
            continue
        if kind=='filmSimulation':
            raw = simulation(raw) or raw
        elif kind=='whiteBalance':
            mode = raw.partition(',')[0].split(' (X100V')[0].strip()
            raw = WB_ALIASES.get(mode,mode)
            raw=raw.replace('Auto Ambiance Priority','Auto Ambience Priority')
            if match:=re.match(r'(Fluorescent [123]|Daylight)\b',raw):
                raw=match[1]
            correction = shifts(line)
            if re.search(r'\b(?:red|blue)\b',line,re.I) and len(correction) != 2:
                raise ValueError("Malformed white-balance shift")
            settings.update(correction)
        elif kind in ('dynamicRange','dynamicRangePriority'):
            if match:=re.match(r'(?:DR-P|D-Range Priority(?: \(DR-P\))?)\s*(Auto|Strong|Weak)',raw,re.I):
                kind='dynamicRangePriority'
                raw=match[1].title()
            elif match:=re.match(r'(DR(?:100|200|400)|DR-Auto)\b',raw,re.I):
                raw=match[1]
        elif kind=='wbShift':
            if not shifts(raw):
                other.append(line)
            settings.update(shifts(raw))
            continue
        elif kind=='grain':
            size = re.search(r'\b(Small|Large)\b', raw, re.I)
            if size:
                settings['grainSize'] = size[1].title()
            strength = re.search(r'\b(Weak|Strong|Off)\b',raw,re.I)
            raw = strength[1].title() if strength else raw
        elif kind in ('colorChrome','colorChromeBlue','bothChrome'):
            strength = re.match(r'(Weak|Strong|Off)\b',raw,re.I)
            raw = strength[1].title() if strength else raw
            if kind=='bothChrome':
                settings['colorChrome'] = settings['colorChromeBlue'] = raw
                continue
        elif kind in ('noiseReduction','sharpness','highlight','shadow','color','clarity','both'):
            raw=number(raw)
            if kind=='both':
                settings['highlight'] = settings['shadow'] = raw
                continue
        elif kind=='monochromaticColor':
            axis = re.findall(r'\b(WC|MG)\s*:?\s*([+-]?\s*\d+)', raw, re.I)
            if axis:
                for channel,value in axis:
                    field = 'monochromaticColor' if channel.upper()=='WC' else 'monochromaticMG'
                    settings[field]=number(value.strip())
                continue
            raw=number(raw)
        elif kind=='iso':
            raw=normalize_iso(raw)
        elif kind=='exposureCompensation':
            raw=re.sub(r'(?<=\d)-(?=\d/)', ' ', raw.replace('+ ', '+'))
        settings[kind]=raw
    if other:
        settings['other']=' · '.join(other)
    return settings


def blocks(html):
    """Return paragraphs with the setting labels, never post body or comments."""
    for p in paragraphs(html):
        lines = p.splitlines()
        if len(lines)<4:
            continue
        if sum(setting_line(l)[0] is not None for l in lines) >= 4:
            yield lines


def make_recipe(row, idx, lines, total, old):
    article = row['id']
    name,code,groups = row['name'],article,row['groups']
    if article in old:
        if (article,idx) in OLD_VARIANTS:
            version,name,groups = OLD_VARIANTS[article,idx]
            code += '-'+version
        elif article in ORIGINALS:
            code += '-original'
            name = 'Provia Positive' if article=='spring-provia' else name
            groups=['IV','V'] if article in ('spring-provia','atlantic-sunrise') else ['IV']
        else:
            return
    elif idx:
        if article not in NAMED_TABLES:
            raise ValueError('Review additional tables for '+article)
        code += '-version-'+str(idx+1)
    if article in NAMED_TABLES:
        if total!=len(NAMED_TABLES[article]):
            raise ValueError('Review changed variant count for '+article)
        name=NAMED_TABLES[article][idx]
    if article=='indoor-angouleme':
        groups=[('V','IV','V','IV')[idx]]
    elif article in ('kodak-ektachrome-e100vs-v1-v2','expired-kodak-vision2-250d'):
        groups=['IV','V']
    elif article=='classic-chrome-ii':
        groups=['II','Bayer'] if idx==0 else ['I','II','Bayer']
    byline=row.get('author') or 'Ritchie Roesch'
    result = dict(id=code,articleID=article,name=name,source=row['source'],groups=groups,
                  settings=parse(lines),settingsRaw=lines,author=CREDITS.get(article,byline),
                  articleAuthor=byline,date=row['date'],notes=[])
    if article=='spring-provia':
        result['author']='Ritchie Roesch & Dan Allen'
    if article=='aerochrome-v2-x-t3-x-t30':
        result['author']='Dan Allen'
    if 'IV' in groups:
        result['ivClass']='modern' if article in old else row.get('ivClass','modern')
    return result


def variants(item, html):
    """Separate settings explicitly distinguished in a single article block."""
    if item['articleID'] in ('universal-recipe-set','fujifilm-x-t50-film-dial-recipes'):
        # One control set plus 14 individual film simulation/name pairs.
        mappings = []
        for paragraph in paragraphs(html):
            heading = re.fullmatch(r'([^\n]+) [—–] “([^”]+)”',paragraph)
            if heading and (film:=simulation(heading[1].split(",")[0])):
                mappings.append((film,heading[2]))
        if len(mappings)!=14 or len({m[0] for m in mappings})!=14:
            raise ValueError('Review dial options for '+item['id'])
        for index,(film,name) in enumerate(mappings):
            code=item['id']+('-version-'+str(index+1) if index else '')
            lines=['Film Simulation: '+film]+item['settingsRaw'][1:]
            if film in ('Acros','Monochrome','Sepia'):
                lines=[l for l in lines if not l.startswith('Color:')]
            if film in ('Acros','Monochrome'):
                lines.insert(1,'Monochromatic Color: WC 0 & MG 0')
            if item['articleID']=='universal-recipe-set' and film in ('Eterna','Acros'):
                limit=required(r'Eterna and Acros, ISO can be up to ISO (\d+)', ' '.join(paragraphs(html)))[1]
                lines=['ISO: Auto, up to ISO '+limit if l.startswith('ISO:') else l for l in lines]
            yield dict(item,id=code,name=name,settingsRaw=lines,settings=parse(lines))
        return
    if item['articleID']=='kodak-tri-x-400':
        for level,settings in contrast(item['settings'], " ".join(paragraphs(html))):
            high,shadow = settings['highlight'], settings['shadow']
            suffix='' if level=='Mid' else '-'+level.lower()
            name=item['name']+' '+level+' Contrast'
            yield dict(item,id=item['id']+suffix,name=name,settings=settings,
                       settingsRaw=['Highlight: '+high if l.startswith('Highlight:') else
                                    'Shadow: '+shadow if l.startswith('Shadow:') else l for l in item['settingsRaw']])
        return
    if set(item['groups'])=={'IV','V'}:
        for line in item['settingsRaw']:
            if setting_line(line)[0]!='colorChromeBlue':
                continue
            choices = {group:value for value,group in re.findall(
                r'(Off|Weak|Strong) \(X-Trans (IV|V)\)',line)}
            if pair:=re.search(r'(Off|Weak|Strong) — (Off|Weak|Strong) for X-Trans V$',line):
                choices={'IV':pair[1],'V':pair[2]}
            if set(choices)=={'IV','V'} and choices['IV']!=choices['V']:
                yield dict(item,groups=['IV'],settings=dict(item['settings'],colorChromeBlue=choices['IV']))
                second=dict(item,id=item['id']+'-v',groups=['V'],
                            settings=dict(item['settings'],colorChromeBlue=choices['V']))
                second.pop('ivClass',None)
                yield second
                return
    yield item
