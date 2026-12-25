"""Offline recipe-to-camera mapping. A menu match is separate from USB support.
Reference links are listed in docs/SOURCES.md.
"""
from collections import OrderedDict

FAMILIES=OrderedDict([
    ('Early IV',['X-T3','X-T30']),
    ('III',['X-T20','X-T2','X-Pro2','X100F','X-E3','X-H1']),
    ('IV',['X100V','X-Pro3','X-T4','X-S10','X-E4','X-T30 II']),
    ('V',['X-H2S','X-H2','X-T5','X-S20','X100VI','X-T50','X-M5','X-E5','X-T30 III']),
    ('VI',['X-T6']),
    ('II',['X100S','X100T','X-E2','X-E2S','X-T1','X-T10','X70','X20','X30','XQ1','XQ2']),
    ('I',['X-Pro1','X-E1','X-M1']),
    ('Bayer',['X100','X-A1','X-A2','X-A3','X-A5','X-A7','X-A10','X-A20','XF10','X-T100','X-T200']),
    ('EXR',['XF1','X10','X-S1']),
    ('GFX',['GFX 50S','GFX 50R','GFX100','GFX100S','GFX 50S II','GFX100 II','GFX100S II','GFX100RF']),
    ('IR',['X-T4 ES']),
    ('Video',['GFX ETERNA 55'])
])

def frames(r):
    return [f for f in (r['settings'],r.get('secondSettings')) if f]

def old_controls(s):
    return s.get('colorChrome','Off')=='Off' and s.get('monochromaticColor','0') in ('0','+0','Off')

def modern_control(s):
    return 'Bleach Bypass' in s['filmSimulation'] or 'Priority' in s.get('whiteBalance','') or any(
        '.5' in s.get(k,'') for k in ('highlight','shadow'))

# These two GFX recipes also name the X-T3 / X-T30 and use their exact controls.
EARLY_GFX = {'ektachrome-gfx','provia-400'}
GFX100S_MATCHES = {
    'fujicolor-c200-v2','kodachrome-blue','kodak-portra-do-sol','bewaremyvelvia',
    'vivid-velvia','vivid-chrome','spring-provia-original','astia-azure',
    'atlantic-sunrise-original','agfa-scala-v','classic-b-w','frgmt-b-w',
    'agfachrome-rsx-ii-200-expired',
}

def menu_changes(r):
    """Only model menu values change. Preserve the source and preview settings."""
    s=r['settings']
    if 'GFX 50S II' in r['models']:
        value=float(s['shadow'])+0.5
        return {'GFX 50S II':{'shadow':format(value,'+g') if value else '0'}}
    if 'GFX ETERNA 55' in r['models']:
        # Corresponding positions on the two nine-step scales. A suggestion,
        # not a claim that the different image processors have the same output.
        return {'GFX ETERNA 55':{k:str(int(s[k])+4) for k in ('sharpness','noiseReduction')}}
    return {}

def supported(r,modern_version=False):
    groups=set(r['groups'])
    f=frames(r)
    sims={s['filmSimulation'] for s in f}
    supported=set()
    add=supported.update
    standard={'Provia','Velvia','Astia','Monochrome','Sepia'}
    ordinary=all(s in standard or s.startswith('Monochrome') for s in sims)
    # Never conflate an adjustment of a source with the source's native generation.
    if r.get('approximate'):return []
    if r['id'] in EARLY_GFX:
        add(FAMILIES['Early IV']+['GFX 50R','GFX 50S'])
    elif r.get('usbXT3'):
        add(FAMILIES['Early IV'])
        if all(old_controls(s) for s in f):
            if 'Eterna' not in sims:
                add(FAMILIES['III'])
            elif all(x in standard or x=='Eterna' for x in sims):
                add(['X-H1'])
        if not modern_version and not r.get('secondSettings') and all(s.get('monochromaticColor','0') in ['0','+0'] for s in f):
            add(FAMILIES['IV'])
    elif 'IR' in groups:
        if not any(x in sims for x in ('Nostalgic Neg.','Reala Ace','Forte Chrome')) and 'x-t3-x-t30' not in r['source']:
            add(['X-T4 ES'])
    elif 'Video' in groups:
        add(FAMILIES['V'])
        if all(-4<=int(s[k])<=4 for s in f for k in ('noiseReduction','sharpness')):
            add(FAMILIES['Video'])
        if r['id']=='vivid-fujichrome':add(['X-Pro3','X100V'])
        if not sims.intersection({'Nostalgic Neg.','Reala Ace','Forte Chrome'}):
            add(['X-T4','X-S10','X-E4','X-T30 II'])
    else:
        if 'VI' in groups:add(FAMILIES['VI'])
        if 'V' in groups:
            add(FAMILIES['V'])
            if not sims.intersection({'Reala Ace','Nostalgic Neg.','Classic Chrome','Classic Neg.','Eterna','Eterna Bleach Bypass','Forte Chrome'}):
                add(FAMILIES['IV'])
        if 'IV' in groups:
            if r.get('ivClass')=='early' and all(not any(k in s for k in ('clarity','grainSize','colorChromeBlue')) for s in f):
                add(FAMILIES['Early IV'])
            add(FAMILIES['IV'])
            if all(s.get('colorChromeBlue','Off')=='Off' or s['filmSimulation'] not in
                   ['Classic Chrome','Classic Neg.','Eterna','Eterna Bleach Bypass'] for s in f):
                add(FAMILIES['V'])
        if 'III' in groups:
            add(FAMILIES['III'])
            if r['id']!='expired-eterna-iii':
                add(FAMILIES['Early IV'])
                if not r.get('secondSettings'):add(FAMILIES['IV'])
        # Cross-family applicability stated in the articles. Still exclude
        # cameras lacking the named simulation or double-exposure mode.
        if r['id'] in {'kodachrome-64-ii','kodachrome-ii-ii','kodacolor-ii',
                       'ektachrome-100sw','agfa-optima-ii','faded-monochrome-ii'}:
            add(FAMILIES['Bayer'])
        if r['id'] in {'ektachrome-100sw','agfa-optima-ii','faded-monochrome-ii'}:
            add(FAMILIES['I'])
        if r.get('articleID')=='classic-chrome-bayer':add(FAMILIES['I']+FAMILIES['II'])
        if r['id']=='faded-monochrome-ii':supported.discard('X100')
        if 'II' in groups:add(FAMILIES['II'])
        if 'I' in groups:add(FAMILIES['I'])
        if 'Bayer' in groups:add(FAMILIES['Bayer'])
        if 'EXR' in groups and ordinary:add(FAMILIES['EXR']+['X100'])
        if 'GFX' in groups:add(['GFX 50R','GFX 50S'])
    if sims.intersection({'PRO Neg. Hi','PRO Neg. Std'}) or any(x.startswith('Monochrome+') for x in sims):
        supported.difference_update(['X-M1','X-A1','X-A2','X-A10','X-A20'])
    if sims.intersection({'PRO Neg. Hi','PRO Neg. Std'}):supported.discard('XQ2')
    # Narrow a generation recommendation when an option is unavailable.
    if any(modern_control(s) for s in f):supported.difference_update(['X-Pro3','X100V'])
    if 'Classic Chrome' in sims:
        supported.difference_update(['X100','X100S','X20','XQ1','X-A1']+FAMILIES['I']+FAMILIES['EXR'])
    if not ordinary:
        supported.difference_update(['X-M1','X100','X-A1','XQ1']+FAMILIES['EXR'])
    if any(x in sims for x in ('Nostalgic Neg.','Reala Ace','Forte Chrome')):
        supported.difference_update(FAMILIES['IV']+FAMILIES['Early IV']+FAMILIES['III'])
    if any(s in sims for s in ('Classic Neg.','Eterna Bleach Bypass')):
        supported.difference_update(FAMILIES['Early IV']+FAMILIES['III'])
    if 'Eterna' in sims:supported.difference_update(set(FAMILIES['III'])-{'X-H1'})
    if 'Forte Chrome' in sims:supported.intersection_update(['X-T6'])
    # Fuji X Weekly's Jan 2025 medium-format guide and the individual
    # recipe pages take precedence over the broad GFX directory heading.
    if 'X-T5' in supported:
        add(['GFX100 II','GFX100S II','GFX100RF'])
        if all(s.get('dynamicRangePriority','Off')=='Off' for s in f):add(FAMILIES['VI'])
    if ('X-T3' in supported and 'GFX' not in groups and len(f)==1) or r['id']=='bewaremyvelvia':
        add(['GFX100'])
    if ('X-T4' in supported and 'Video' not in groups) or r['id'] in GFX100S_MATCHES:
        add(['GFX100S'])
    if ('GFX100S' in supported and r.get('ivClass')=='modern' and len(f)==1
            and f[0].get('dynamicRangePriority','Off')=='Off' and 'shadow' in f[0]
            and -2<=float(f[0]['shadow'])<=3.5):
        add(['GFX 50S II'])
    return [m for members in FAMILIES.values() for m in members if m in supported]
