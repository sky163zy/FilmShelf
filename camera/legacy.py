"""Model-specific settings backup codecs. Protocol sources in README.md."""
from dataclasses import replace
import re
from fujistuff import blob, catalogue

THIRD = ('X-T20', 'X-T2', 'X100F', 'X-Pro2', 'X-E3')
MODELS = ('X-T3', *THIRD, 'X-T30')
MIN_FW = {'X-T2':'4.10', 'X-T20':'2.00', 'X100F':'2.00','X-E3':'1.20','X-Pro2':'5.00'}

# Offsets relative to the film simulation byte on X-Processor Pro bodies.
# The published X100F map lists four related cameras as candidates. Never
# reuse Gen4's global WB / name / checksum fields on these cameras.
OFFSETS = {'wb_mode':-33, 'wb_kelvin':-32, 'noise_reduction':-7, 'film_simulation':0,
           'dynamic_range':3, 'color':7, 'sharpness':9, 'highlight':10, 'shadow':11, 'grain':12}


def profile(model, xt3):
    if model == 'X-T3':
        return xt3
    if model == 'X-T30':
        # Only bank values have a shared map. Leave global settings alone.
        return replace(xt3, camera=model, fields=tuple(f for f in xt3.fields if f.id.startswith('slot.')),
                       volatile=frozenset([176,177,248,380,408,3276,*range(0x7af6,0x7afa)]))
    if model not in THIRD:
        raise ValueError(model)
    fields=[]
    for name, offset in OFFSETS.items():
        field=catalogue.field_of(xt3,'C1.'+name)
        spec=field.spec
        if name=='film_simulation':
            spec={name:code for name,code in spec.items() if name!='Eterna'}
        fields.append(replace(field,offset=offset,spec=spec,status='read',source='X100F bank map'))
    result=catalogue.Catalogue(model,5660,frozenset(),7,3909,256,tuple(fields))
    catalogue.validate(result)
    return result


def header(data):
    if not data.startswith(blob.MAGIC) or len(data)<72:
        return ''
    return data[0x14:0x34].split(b'\0',1)[0].decode('ascii','replace').strip()


def same_model(name, expected):
    # Whole labels only. X-T2, X-T20 and X-T200 are never interchangeable.
    name=name.upper().removeprefix('FUJIFILM ')
    return name in (expected.upper(), expected.upper().replace('-',''))


def writable(model, version):
    if model=='X-T3':
        return version=='5.11'
    match=re.fullmatch(r'(\d+)\.(\d{1,2})',version)
    if not match:
        return False
    ver=int(match[1])*100+int(match[2].ljust(2,'0'))
    return model in MODELS and ver >= int(MIN_FW.get(model,'1.00').replace('.',''))


def patch(cat, data, changes):
    if cat.camera not in THIRD:
        return catalogue.patch(cat, data, changes)
    out=bytearray(data)
    for key,value in changes.items():
        field=catalogue.field_of(cat,key)
        raw=catalogue.encode_value(field,value)
        pos,=catalogue.offsets(cat,key)
        if len(raw)!=1 or not key.startswith('C') or not 0<=pos<len(data):
            raise ValueError('invalid bank patch')
        out[pos]=raw[0]
    return bytes(out)


def checked_fields(cat, data):
    before=catalogue.decode(cat,data)
    if cat.camera=='X-T3':
        return before
    # A plausible total size alone is insufficient to authorize edits.
    for slot in range(1, cat.slot_count + 1):
        offsets = (i for k in before if k.startswith(f'C{slot}.') for i in catalogue.offsets(cat, k))
        if not any(data[i] for i in offsets):
            raise ValueError(f'blank bank C{slot}')
    for key,value in before.items():
        if isinstance(value,catalogue.Unknown):
            raise ValueError(key)
    return before
