# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate portable preferences and optional artwork before restoring them."""
import re
import base64
import hashlib
import json
from io import BytesIO
from pathlib import Path
import catalog
import library

FIELDS='kind ref name enabled hours icon colour priority shift profile alerts hide groups'.split()
PREFS='track_defaults show_news smart_epg series record_schedule starred preferred_country rank_language bindings groups_open providers_open size compact_size mini_size list_width guide_width maximized'.split()


def digest(data):
    raw=json.dumps(data,sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()


def picture(raw):
    import cairo
    if len(raw)>1024**2 or raw[:8]!=b'\x89PNG\r\n\x1a\n' or max(int.from_bytes(raw[i:i+4],'big') for i in (16,20))>256:
        raise ValueError('Invalid thumbnail')
    image=cairo.ImageSurface.create_from_png(BytesIO(raw))
    out=BytesIO()
    image.write_to_png(out)
    return out.getvalue()


def thumbnail(path):
    import cairo
    with open(path,'rb') as src:png=src.read(8)==b'\x89PNG\r\n\x1a\n'
    if not png:
        import gi
        gi.require_version('GdkPixbuf','2.0')
        from gi.repository import GdkPixbuf
        pix=GdkPixbuf.Pixbuf.new_from_file_at_scale(path,192,192,True)
        return pix.save_to_bufferv('png',[],[])[1]
    original=cairo.ImageSurface.create_from_png(path)
    w,h=original.get_width(),original.get_height()
    scale=min(1,192/max(w,h))
    target=cairo.ImageSurface(cairo.FORMAT_ARGB32,max(1,round(w*scale)),max(1,round(h*scale)))
    ctx=cairo.Context(target)
    ctx.scale(scale,scale)
    ctx.set_source_surface(original,0,0)
    ctx.paint()
    out=BytesIO()
    target.write_to_png(out)
    return out.getvalue()


def portable_key(key):
    return key in PREFS or bool(re.fullmatch(r'subtitle/[0-9a-f]{32}',key))


def collect(c,options):
    prefs={k:json.loads(v) for k,v in c.execute('select key,value from prefs') if portable_key(k)}
    for job in prefs.get('record_schedule',[]):
        job['art']=''
        if '://' in job['description']:job['description']=''
    feeds=[{k:f[k] for k in [*FIELDS,"retention","filters","external"] if k in f} for f in catalog.read(c)]
    logos={}
    if options.get('include_logos'):
        import cairo
        from gi.repository import GLib
        for key,path in c.execute('select k,path from artwork'):
            try:logos[key]=base64.b64encode(thumbnail(path)).decode()
            except (GLib.Error,OSError,cairo.Error):continue
    return dict(prefs=prefs,feeds=feeds,logos=logos)


def validate(extra):
    """Reject unexpected portable keys before any preference or artwork is restored."""
    def require(test):
        if not test:raise ValueError('Invalid portable settings')
    def number(x,a,b):return type(x)==int and a<=x<=b
    def string(x):return isinstance(x,str) and len(x)<=16000 and '\x00' not in x
    require(set(extra)=={'prefs','feeds','logos'})
    p=extra['prefs']
    require(all(portable_key(k) for k in p))
    for k,v in p.items():
        if k.startswith('subtitle/'):require(v is None or type(v) is bool)
        elif k=='track_defaults':
            from session_stats import languages
            require(isinstance(v,dict) and set(v)=={'enabled','audio','sub'} and type(v['enabled']) is bool)
            require(all(string(v[x]) and languages(v[x])==v[x] for x in ('audio','sub')))
        elif k.endswith('_size') or k=='size':require(len(v)==2 and all(number(x,1,30000) for x in v))
        elif k.endswith('_width'):require(number(v,0,30000))
        elif k.endswith('_open') or k in ('maximized','show_news','smart_epg'):require(type(v)==bool)
        elif k=='bindings':require(isinstance(v,dict) and all(string(x) and x for x in v.values()))
        elif k in ('rank_language','preferred_country'):require(string(v))
        elif k=='starred':require(isinstance(v,list) and all(string(x) for x in v))
        else:
            require(isinstance(v,list))
            for job in v:
                require(string(job['key']) and string(job['title']))
                require(number(job.get('priority',1),0,2) and number(job.get('attempt',0),0,5))
                if k=='series':
                    require(all(number(job[x],0,5400) for x in ('lead','tail')))
                else:
                    require(all(string(job[x]) for x in ('channel','art','description')) and not job['art'])
                    shifts=job.get('dst_shift',{})
                    require(isinstance(shifts,dict) and set(shifts)<={'start','end'}
                            and all(number(value,-86400,86400) for value in shifts.values()))
                    require(number(job['repeat'],0,2) and number(job['start'],0,32503680000))
                    require(number(job['end'],job['start']+1,32503680000) and string(job.get('episode','')))
    for f in extra['feeds']:
        require(set(FIELDS)<=set(f)<=set(FIELDS)|{'retention','filters','external'} and f['kind'] in ('channels','guide'))
        require(number(f.get('retention',-1),-1,365) and type(f.get('external',False)) is bool)
        filters=f.get('filters',{})
        require(isinstance(filters,dict) and set(filters)<={'ids','language','country','relevant'})
        require(type(filters.get('relevant',False)) is bool and all(string(filters.get(k,'')) for k in ('ids','language','country')))
        require(string(f['name']) and string(f['ref']) and type(f['enabled'])==type(f['alerts'])==bool)
        for k,hi in dict(hours=720,priority=999,colour=5,icon=7,profile=3,shift=1440).items():
            require(number(f[k],-1440 if k=='shift' else 0,hi))
        require(isinstance(f['hide'],list) and set(f['hide'])<=set(catalog.VIEWS))
        require(all(string(a) and string(b) for a,b in f['groups'].items()))
    for key,value in extra['logos'].items():
        require(string(key));picture(base64.b64decode(value,validate=True))


def apply(c,extra):
    prefs=extra['prefs']
    feeds=catalog.read(c)
    for source in extra['feeds']:
        for local in feeds:
            if (source['kind'],source['ref'])==(local['kind'],local['ref']):local.update(source)
    if feeds:c.execute("insert or replace into prefs values('catalog',?)",(json.dumps(feeds),))
    c.execute("delete from prefs where key in ('scope','auto_clean')")
    c.executemany('insert or replace into prefs values(?,?)',[(k,json.dumps(v)) for k,v in prefs.items()])
    for key,encoded in extra['logos'].items():
        content=picture(base64.b64decode(encoded,validate=True))
        folder=library.ROOT/'restored-art'
        folder.mkdir(mode=0o700,exist_ok=True)
        path=folder/(hashlib.sha256(content).hexdigest()+'.png')
        if not path.exists():
            with path.open('xb') as out:out.write(content)
        c.execute('insert or replace into artwork values(?,?)',(key,str(path)))
