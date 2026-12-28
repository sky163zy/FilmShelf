"""Offline, additive exchange. Only app-owned fields are derived, never read from a file."""
import csv
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile

LIMIT = 4 * 1024 * 1024
COUNT = 1000
META = "name zh author source date zhText enText notes notesZH models".split()
FIELDS = ("filmSimulation dynamicRange whiteBalance wbKelvin wbRed wbBlue highlight shadow color "
          "sharpness noiseReduction grain grainSize colorChrome colorChromeBlue clarity monochromaticColor "
          "monochromaticMG dynamicRangePriority interframeNR filters areaOptimalDR areaOptimalDRNight "
          "iso exposureCompensation flash aspectRatio imageQuality other").split()
COLUMNS = META + FIELDS
NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")
EMBEDDED = {'id','photoID','photoURL','missingPhoto','localPhoto','original','groups','group','usbXT3',
            'approximate','articleAuthor','imported'}


class Invalid(ValueError):
    def __init__(self, field, index=0):
        self.field, self.index = field, index
        super().__init__(field)


def text(value, key, length=200):
    if isinstance(value, (int,float)) and not isinstance(value,bool) and math.isfinite(value):
        value = str(value)
    if not isinstance(value,str) or len(value)>length or re.search(r'[\0-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]',value):
        raise Invalid(key)
    return value.strip()


def unique(pairs):
    obj = dict(pairs)
    if len(obj)!=len(pairs):
        raise Invalid('JSON')
    return obj


def normalize(item, families):
    if not isinstance(item,dict) or set(item)-set(COLUMNS)-EMBEDDED-{'settings','modelSettings'}:
        raise Invalid('columns')
    if item.get('modelSettings'):
        raise Invalid('modelSettings')
    row = {key:text(item.get(key,''),key,3000 if key in ('zhText','enText') else 500) for key in META[:7]}
    if not row['name'] or len(row['name'])>120:
        raise Invalid('name')
    row['zh'] = row['zh'] or row['name']
    for key in ('notes','notesZH'):
        seq = item.get(key,[])
        if isinstance(seq,str):
            seq = seq.splitlines()
        if not isinstance(seq,list) or len(seq)>32:
            raise Invalid(key)
        row[key] = [text(x,key,500) for x in seq if x!='']
    models = item.get('models',[])
    if isinstance(models,str):
        models = re.split('[|,，;；]',models) if models else []
    if not isinstance(models,list) or len(models)>100:
        raise Invalid('models')
    valid = {m.upper():m for names in families.values() for m in names}
    try:
        row['models'] = list(dict.fromkeys(valid[text(m,'models').upper()] for m in models))
    except KeyError:
        raise Invalid('models') from None
    settings = item.get('settings',{})
    if not isinstance(settings,dict) or set(settings)-set(FIELDS):
        raise Invalid('settings')
    row['settings'] = {}
    for key in FIELDS:
        if key in item and key in settings:
            raise Invalid(key)
        value = text(settings.get(key,item.get(key,'')),key)
        if value:
            row['settings'][key]=value
    if not re.fullmatch(r"[\w .()+/'-]{1,80}",row['settings'].get('filmSimulation','')) or row['settings']['filmSimulation'] in ('__proto__','constructor','prototype'):
        raise Invalid('filmSimulation')
    for k,limit in [('wbRed',9),('wbBlue',9),('wbKelvin',10000)]:
        val=row['settings'].get(k)
        if val and (not re.fullmatch(r'[+-]?\d+',val) or not (-limit if k!='wbKelvin' else 2500)<=int(val)<=limit):
            raise Invalid(k)
    return row


def safe_cell(v):
    # Neutralize spreadsheet formulas while keeping signed numeric adjustments editable.
    if v.startswith(("'",'=', '+','-','@','＝','＋','－','＠')) and not NUMBER.fullmatch(v):
        return "'"+v
    return v


def parse(raw):
    if not raw or len(raw)>LIMIT:
        raise Invalid('size')
    data=raw.decode('utf-8-sig')
    if data.lstrip().startswith(('[','{')):
        obj=json.loads(data,object_pairs_hook=unique)
        if isinstance(obj,dict):
            if 'rows' in obj:
                if obj.get('version',1)!=1:
                    raise Invalid('version')
                obj=obj['rows']
            else:
                obj=[obj]
        if not isinstance(obj,list):
            raise Invalid('JSON')
        yield from obj
    else:
        reader=csv.reader(io.StringIO(data,newline=''),strict=True)
        header=[s.strip() for s in next(reader,[])]
        if not {'name','filmSimulation'}<=set(header) or set(header)-set(COLUMNS) or len(set(header))!=len(header):
            raise Invalid('columns')
        for cells in reader:
            if not cells:
                continue
            if len(cells)!=len(header):
                raise Invalid('columns',reader.line_num-1)
            yield dict(zip(header,[v[1:] if v.startswith("'") and safe_cell(v[1:])==v else v for v in cells]))


def dump(rows, fmt='json'):
    if not rows:
        raise Invalid('selection')
    if fmt=='json':
        data=json.dumps(dict(version=1,rows=rows),ensure_ascii=False,indent=2).encode()
    elif fmt=='csv':
        buf=io.StringIO(newline='')
        writer=csv.writer(buf)
        writer.writerow(COLUMNS)
        for row in rows:
            values={**row,**row['settings'],'models':'|'.join(row['models'])}
            for key in ('notes','notesZH'):
                values[key]='\n'.join(row[key])
            writer.writerow([safe_cell(values.get(k,'')) for k in COLUMNS])
        data=buf.getvalue().encode('utf-8-sig')
    else:
        raise Invalid('format')
    if len(data)>LIMIT:
        raise Invalid('size')
    return data


def identity(row):
    raw=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    return 'local-'+sha256(raw.encode()).hexdigest()[:32]


def atomic(path, data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        name=Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(name,path)
        finally:
            tmp.close()
            name.unlink(missing_ok=True)


def read(path):
    with Path(path).open('rb') as stream:
        return stream.read(LIMIT+1)


class Collection:
    def __init__(self,folder,base,families):
        self.path=Path(folder)/'Imported'/'recipes-v1.json'
        self.families=families
        self.base=base
        self.local={}
        self.error=False
        if self.path.exists():
            try:
                self.local=self.decode(read(self.path))[0]
            except (ValueError,TypeError,OverflowError,OSError,csv.Error,RecursionError):
                self.error=True

    def decode(self,raw):
        unique_rows={}
        count=0
        for count,item in enumerate(parse(raw),1):
            if count>COUNT:
                raise Invalid('count')
            try:
                row=normalize(item,self.families)
            except Invalid as exc:
                raise Invalid(exc.field,count) from exc
            unique_rows[identity(row)]=row
        if not count:
            raise Invalid('empty')
        return unique_rows,count

    def rows(self):
        result=self.base.copy()
        for key,r in self.local.items():
            groups=[g for g,names in self.families.items() if set(r['models']).intersection(names)]
            result[key]=dict(r,id=key,imported=True,groups=groups,group=next(iter(groups),''),
                             usbXT3='X-T3' in r['models'],modelSettings={},missingPhoto=True,photoID='')
        return result

    def add(self,raw):
        if self.error:
            raise Invalid('storage')
        incoming,count=self.decode(raw)
        known={identity(normalize(r,self.families)) for r in self.base.values()}
        updates={k:r for k,r in incoming.items() if k not in known and k not in self.local}
        if updates:
            merged={**self.local,**updates}
            if len(merged)+len(self.base)>COUNT:
                raise Invalid('count')
            # Make sure a subsequent full export will also be importable.
            all_rows=[normalize(r,self.families) for r in self.base.values()]+list(merged.values())
            dump(all_rows)
            dump(all_rows,'csv')
            atomic(self.path,dump(list(merged.values())))
            self.local=merged
        return dict(phase='added',count=len(updates),skipped=count-len(updates))

    def export(self,req):
        catalog=self.rows()
        keys=req.get('ids')
        if not isinstance(keys,list) or not keys or len(keys)>COUNT or not all(isinstance(k,str) and k in catalog for k in keys):
            raise Invalid('selection')
        return dump([normalize(catalog[k],self.families) for k in dict.fromkeys(keys)],req['format'])

    def transfer(self,req,path):
        try:
            if req['action']=='recipeImport':
                return self.add(read(path))
            if req['action']=='recipeExport':
                if Path(path).resolve()==self.path.resolve():
                    raise Invalid('storage')
                atomic(path,self.export(req))
                return dict(phase='saved',count=len(req['ids']))
            raise Invalid('format')
        except Invalid as exc:
            return dict(phase='error',field=exc.field,index=exc.index)
        except (ValueError,KeyError,OSError,OverflowError,TypeError,csv.Error,RecursionError):
            return dict(phase='error',field='file')
