# SPDX-License-Identifier: GPL-3.0-or-later
"""Local measurements, channel matching, filters and playlist comparisons."""
import re

SCHEMA="""
create table if not exists alternatives(k text,alt text,priority integer,primary key(k,alt));
create table if not exists matches(k text primary key,station text,offset integer);
create table if not exists filters(name text primary key,params text);
create table if not exists health(k text primary key,good integer,stalled integer,failures integer,bits real,samples integer);
create table if not exists reminders(station text,start integer,title text,primary key(station,start,title));
"""
RESOLUTION=re.compile(r'(?<![a-z0-9])(full[ -]?hd|uhd|4k|2160p?|fhd|1080[pi]?|hd|720p?|sd|480p?|576p?)(?![a-z0-9])',re.I)
QUALITIES=('Any','UHD','FHD','HD','SD')

def quality(name):
    m=RESOLUTION.search(name)
    if not m:return ''
    value=m.group().lower()
    if value.startswith(('uhd','4k','2160')):return 'UHD'
    if value.startswith(('f','1080')):return 'FHD'
    return 'HD' if value.startswith(('hd','720')) else 'SD'

def stem(name):
    return ' '.join(re.findall(r'[^\W_]+',RESOLUTION.sub(' ',name.casefold())))

def suggestions(c,key):
    origin=c.execute('select name from ch where k=? limit 1',(key,)).fetchone()
    if not origin:return []
    target=stem(origin[0])
    if not target:return []
    matches={}
    for k,name,g in c.execute('select k,name,g from ch where k<>? and instr(fold,?)',(key,target.split()[0])):
        if stem(name)==target:matches[k]=(k,name,g)
    return sorted(matches.values(),key=lambda row:(QUALITIES.index(quality(row[1])) if quality(row[1]) else 9,row[1]))[:50]

def filter_terms(c,fields,options,conditions,args):
    if not options:return
    c.create_function('quality',1,quality,deterministic=True)
    if options.get('quality') in QUALITIES[1:]:
        conditions.append('quality(ch.name)=?');args.append(options['quality'])
    for key in ('country','language'):
        word=options.get(key,'').strip().casefold()
        if word:
            col='ch.'+key if key in fields else "''"
            conditions.append(f'(tag_matches({col},?) or tag_matches(ch.g,?))')
            args.extend((word,word))
    for key in ('include','exclude'):
        for word in options.get(key,'').casefold().split()[:16]:
            conditions.append("instr(ch.fold||' '||folded(ch.g),?)"+('>0' if key=='include' else '=0'))
            args.append(word)

def compare(c,previous):
    c.execute('create table changes(kind text,k text,name text,g text)')
    if not previous:return
    c.execute('attach database ? as old',(str(previous),))
    old_logo=any(r[1]=='logo' for r in c.execute('pragma old.table_info(ch)'))
    for which,a,b in [('Added','main','old'),('Removed','old','main')]:
        c.execute(f"""insert into changes select ?,k,name,g from {a}.ch x
            where not exists(select 1 from {b}.ch y where y.k=x.k) group by k""",(which,))
    c.execute("""insert into changes select 'Changed',x.k,x.name,x.g from main.ch x join old.ch y on x.k=y.k
                 where x.name!=y.name or x.g!=y.g or x.id!=y.id"""+
              (' or x.logo!=y.logo' if old_logo else '')+' group by x.k')
    for kind,a,b in [('New groups','main','old'),('Lost groups','old','main')]:
        c.execute(f"insert into changes select ?,null,g,'' from {a}.groups where g not in (select g from {b}.groups)",(kind,))
    c.execute('create index change_kind on changes(kind,k)')

def summary(c):
    if not c.execute("select 1 from sqlite_master where name='changes'").fetchone():return {}
    return dict(c.execute('select kind,count(*) from changes group by kind'))

def sample(c,key,good=0,stalled=0,failures=0,rate=0):
    rate=max(0,rate) if good else 0
    with c:
        c.execute("""insert into health values(?,?,?,?,?,?) on conflict(k) do update set
          good=good+excluded.good,stalled=stalled+excluded.stalled,failures=failures+excluded.failures,
          bits=bits+excluded.bits,samples=samples+excluded.samples""",(key,good,stalled,failures,rate,int(rate>0)))

def describe(row):
    if not row:return 'No measurements yet'
    good,stalled,failures,bits,n=row
    score=f'{100*good/(good+stalled):.1f}% playing' if good+stalled else 'No playback samples'
    rate=f'{bits/n/1e6:.2f} Mb/s' if n else '—'
    return f'{score}   ·   {failures} interruptions   ·   {rate}   ·   {good+stalled}s sampled'

def remap(c,key,station):
    r=c.execute('select station,offset from matches where k=?',(key,)).fetchone()
    return (r[0] or station,r[1]*60) if r else (station,0)

def guide_rows(c,station,start,end,shift=0,*,now_next=False):
    extra='description,category,art' if any(r[1]=='description' for r in c.execute('pragma table_info(epg)')) else "'','',''"
    return c.execute(f'select title,start+?,stop+?,{extra} from epg where id=? and start<? and stop>? order by start'+(' limit 2' if now_next else ''),
                     (shift,shift,station,end-shift,start-shift)).fetchall()

def find_programmes(c,word,now,limit=100):
    extra='description,category,art' if any(r[1]=='description' for r in c.execute('pragma table_info(epg)')) else "'','',''"
    c.create_function('folded',1,str.casefold)
    return c.execute(f"""select id,title,start,stop,{extra} from epg
        where stop>? and instr(folded(title),?) order by start limit ?""",(now,word.strip().casefold(),limit)).fetchall()


def discover(c,word,now,mode,favourites,offset=0):
    extended=any(r[1]=='description' for r in c.execute('pragma table_info(epg)'))
    extra='description,category,art' if extended else "'','',''"
    condition=['stop>?','stop>? and start<=?','start>? and start<=?','stop>?','stop>?'][mode]
    args=[now]
    if mode in (1,2):args.append(now+(3600 if mode==2 else 0))
    c.create_function('folded',1,lambda x:(x or '').casefold())
    if mode==3:
        sport=['sport','football','soccer','cricket','tennis','rugby','basketball','motorsport','hockey','baseball','formula 1','golf']
        c.create_function('sport',1,lambda x:any(t in x.casefold() for t in sport))
        condition+=" and sport(title || ' ' || category)" if extended else ' and sport(title)'
    if mode==4:
        if not favourites:return []
        c.create_function('starred',1,lambda x:x.casefold() in favourites)
        condition+=' and starred(title)'
    if word.strip():
        field="title || ' ' || description" if extended else 'title'
        condition+=f' and instr(folded({field}),?)';args.append(word.strip().casefold())
    return c.execute(f'select id,title,start,stop,{extra} from epg where {condition} order by start,rowid limit 61 offset ?',args+[offset]).fetchall()

SCHEMA+="""
create table if not exists quality(k text,t integer,good integer,stalled integer,
 failures integer,bits real,samples integer,episodes integer,drops integer,primary key(k,t));
create index if not exists quality_time on quality(t);
"""
