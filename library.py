# SPDX-License-Identifier: GPL-3.0-or-later
"""Stream M3U and XMLTV imports into SQLite and read a page of channels with its guide."""
import os, sqlite3, hashlib, re, time, datetime, gzip, urllib.request, urllib.parse, contextlib, tempfile
from pathlib import Path
import xtream, insights, json
import xml.etree.ElementTree as ET

ROOT=Path(os.getenv("XDG_DATA_HOME") or Path.home()/".local/share")/"relay-iptv"
ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
DEFAULT=Path.home()/".iptv-guide"
SIZE=60
def db(name):
    return sqlite3.connect(ROOT/(name+'.db'),timeout=10)
def settings():
    """Open the writable user database and ensure all feature schemas exist. Caller closes it."""
    c=db('settings')
    c.executescript('create table if not exists fav(k text primary key);create table if not exists recent(k text primary key,t real);')
    c.executescript("""
        create table if not exists favsets(name text primary key,icon integer,colour integer);
        create table if not exists favitems(name text,k text,rank integer,primary key(name,k));
        create index if not exists favsort on favitems(name,rank);
        create table if not exists folded_channels(k text primary key,preferred text);
        create index if not exists folded_by_parent on folded_channels(preferred);
        create table if not exists version_exclusions(k text primary key,stem text);
        create table if not exists buffer_memory(k text primary key,base integer,target integer);
        create table if not exists seen_video(k text primary key,height integer,fps real,rate real,lang text);
        create table if not exists positions(k text primary key,n integer);
        create table if not exists numbers(k text primary key,n integer unique);
        create table if not exists artwork(k text primary key,path text);
        create table if not exists prefs(key text primary key,value text);
        create table if not exists hidden(g text primary key);
        create table if not exists collections(name text primary key);
        create table if not exists members(name text,k text,primary key(name,k));
        create table if not exists aliases(k text primary key,title text);
        create table if not exists labels(g text primary key,title text);
        create table if not exists ordering(kind text,item text,rank integer,primary key(kind,item));
        create table if not exists rules(scope text,term text,primary key(scope,term));
        create table if not exists excluded(k text primary key);
        create index if not exists by_channel on members(k);
    """)
    import playlist,epg
    c.executescript(epg.SCHEMA)
    c.executescript(playlist.SCHEMA)
    c.executescript(insights.SCHEMA)
    return c

@contextlib.contextmanager
def source(path):
    with contextlib.ExitStack() as stack:
        if path.startswith(('https://','http://')):
            f=stack.enter_context(urllib.request.urlopen(urllib.request.Request(path,headers={'User-Agent':'Relay/1.0'}),timeout=25))
        else:
            f=stack.enter_context(open(path,'rb'))
        if path.split('?')[0].endswith('.gz') or getattr(f,'headers',{}).get('Content-Encoding')=='gzip':
            f=stack.enter_context(gzip.GzipFile(fileobj=f))
        yield f

attrs=re.compile(r'([\w-]+)\s*=\s*"([^"]*)"')
def playlist(f,path):
    title=group=guide=logo=country=language=''
    for raw in f:
        line=raw.decode('utf-8-sig','replace').strip()
        if not line:continue
        if line.startswith('#EXTINF:'):
            meta={k.lower():v.strip() for k,v in attrs.findall(line)}
            title=attrs.sub('',line).partition(',')[2].strip() or meta.get('tvg-name','')
            group=meta.get('group-title','')
            guide=meta.get('tvg-id','')
            logo=meta.get('tvg-logo','')
            country=meta.get('tvg-country','')
            language=meta.get('tvg-language','')
        elif line.startswith('#EXTGRP:'):group=line[8:].strip()
        elif line.startswith('#EXT-X-TARGETDURATION'):raise ValueError()
        elif not line.startswith('#'):
            url=line if line.startswith(('http://','https://')) else urllib.parse.urljoin(path,line)
            if url.startswith(('http://','https://')):
                label=title if title and '://' not in title else 'Unnamed channel'
                key=hashlib.sha256(url.encode()).hexdigest()[:32]
                yield key,label,group or 'Ungrouped',guide,url,label.casefold(),logo,country,language
            title=group=guide=logo=country=language=''

def stamp(s):
    t=s[:14]
    zone=s[14:].strip() or '+0000'
    return int(datetime.datetime.strptime(t+zone,'%Y%m%d%H%M%S%z').timestamp())
def programmes(f,stations,languages=None):
    it=ET.iterparse(f,events=('start','end'))
    root=next(it)[1]
    for ev,node in it:
        if ev=='end' and node.tag=='channel' and node.get('id'):
            stations[node.get('id')]=node.findtext('display-name') or node.get('id')
            if languages is not None:
                languages[node.get('id')]=' '.join(n.get('lang','') for n in node.findall('display-name')).strip()
            node.clear();root.clear()
        if ev=='end' and node.tag=='programme':
            try:
                icon=node.find('icon')
                yield (node.attrib['channel'],stamp(node.attrib['start']),stamp(node.attrib['stop']),
                       node.findtext('title') or '',' · '.join(filter(None,(node.findtext('episode-num'),node.findtext('sub-title'),node.findtext('desc'))))[:8000],
                       node.findtext('category') or '',icon.get('src','') if icon is not None else '')
            except (ValueError,KeyError):pass
            node.clear()
            root.clear()

@contextlib.contextmanager
def records(kind,path,login,stations,languages=None):
    if path.startswith('xc:'):
        login=login or xtream.lookup(path)
        if kind=='channels':
            yield xtream.channels(login,source)
            return
        path=xtream.endpoint(login)
    with source(path) as f:
        yield playlist(f,path) if kind=='channels' else programmes(f,stations,languages)

def build(kind,path,report=lambda n:None,login=None,destination=None,filters=None,shift=0,protect=False,snapshot=False):
    """Stage a single source beside its destination and return the published row count."""
    assert kind in ('channels','guide')
    fd,tmp=tempfile.mkstemp(dir=ROOT)
    os.close(fd)
    try:
        with contextlib.closing(sqlite3.connect(tmp)) as c:
            c.executescript('pragma journal_mode=off; pragma synchronous=off; pragma temp_store=file;create table info(path text,total integer,loaded real);')
            channels=kind=='channels'
            c.execute('create table ch(k,name,g,id,url,fold,logo,country,language)' if channels else 'create table epg(id,start,stop,title,description,category,art)')
            import epg
            allowed=epg.choose_ids(filters) if filters and not channels else None
            count=0;stations={};languages={}
            with records(kind,path,login,stations,languages) as rows:
                sql='insert into ch values(?,?,?,?,?,?,?,?,?)' if channels else 'insert into epg values(?,?,?,?,?,?,?)'
                batch=[]
                for row in rows:
                    if not channels and (row[2]<=row[1] or not row[3].strip() or (allowed is not None and row[0] not in allowed)):continue
                    batch.append(row)
                    count+=1
                    if len(batch)==5000:
                        c.executemany(sql,batch);batch.clear();report(count)
                c.executemany(sql,batch)
            if not count:raise ValueError()
            if channels and snapshot:
                # Provider snapshots are streamed in row order during publication.
                # Only the merged library needs persistent search and key indexes.
                c.execute('create table groups as select g,count(*) n from ch group by g')
            elif channels:
                c.executescript('create index names_idx on ch(fold);create index groups_idx on ch(g);create index key_idx on ch(k);create table groups as select g,count(*) n from ch group by g order by g collate nocase;')
                prev=info('channels') if destination is None else None
                insights.compare(c,ROOT/'channels.db' if prev and prev[0]==path else None)
            else:
                c.executescript('create index timings on epg(id,start);create index upcoming on epg(start);create table stations(id text primary key,name text);')
                if protect and not c.execute('select 1 from epg where stop>? limit 1',(time.time()-shift*60,)).fetchone():
                    raise ValueError('Expired guide')
                c.executemany('insert or replace into stations values(?,?)',((k,v) for k,v in stations.items() if allowed is None or k in allowed))
                c.execute('insert or ignore into stations select distinct id,id from epg')
                c.execute('create table languages(id text primary key,lang text)')
                c.executemany('insert into languages values(?,?)',((k,v) for k,v in languages.items() if v and (allowed is None or k in allowed)))
            c.execute('insert into info values(?,?,?)',(path,count,time.time()))
            c.commit()
        os.replace(tmp,destination or ROOT/(kind+'.db'))
        return count
    finally:
        Path(tmp).unlink(missing_ok=True)

def info(kind):
    if not (ROOT/(kind+'.db')).exists():return None
    with contextlib.closing(db(kind)) as c:return c.execute('select * from info').fetchone()
def channel_source(c,columns):
    if not c.execute('select 1 from s.placements limit 1').fetchone():return ' from ch '
    # Keep the provider row ID for stable ordering and the raw group in main.ch.
    fields=','.join('raw.'+name for name in ('k','name','id','url','fold','logo','country','language','provider','variant') if name in columns)
    return f""" from (select raw.rowid as rowid,{fields},coalesce(m.destination,raw.g) as g
                from main.ch raw left join s.placements m on m.k=raw.k) ch """


def group_counts(c,scope=None):
    c.execute('attach database ? as s',(str(ROOT/'settings.db'),))
    columns={r[1] for r in c.execute('pragma table_info(ch)')}
    source=channel_source(c,columns)
    if scope and 'provider' in columns:
        return c.execute('select g,count(*)'+source+'where provider=? group by g order by g collate nocase',(scope,)).fetchall()
    if source==' from ch ':return c.execute('select * from groups').fetchall()
    return c.execute('select g,count(*)'+source+'group by g order by g collate nocase').fetchall()


def selection(c,mode,group,term):
    """Return field, source, ordering and binding fragments shared by browsing and export."""
    c.execute('attach database ? as s',(str(ROOT/'settings.db'),))
    c.create_function('folded',1,str.casefold,deterministic=True)
    columns={col[1] for col in c.execute('pragma table_info(ch)')}
    logo='ch.logo' if 'logo' in columns else "''"
    sql=channel_source(c,columns)
    if mode=='Recent':sql+='join s.recent r on ch.k=r.k '
    if mode=='Favourites':sql+='join s.fav f on ch.k=f.k '
    args=[];filters=[]
    from catalog import perspective
    perspective(c,columns,mode,filters,args)
    if mode=='Hidden':filters.append('ch.k in (select k from s.excluded)')
    if mode in ('Added','Changed'):
        if c.execute("select 1 from sqlite_master where name='changes'").fetchone():
            filters.append('ch.k in (select k from changes where kind=?)');args.append(mode)
        else:filters.append('0')
    if mode=='Filter':
        row=c.execute('select params from s.filters where name=?',(group,)).fetchone()
        if not row:filters.append('0')
        else:
            c.create_function('tag_matches',2,lambda v,t:int(match_tag(v,t)))
            insights.filter_terms(c,columns,json.loads(row[0]),filters,args)
    elif mode=='Stars':
        sql+='join s.favitems fm on fm.k=ch.k '
        filters.append('fm.name=?');args.append(group)
    elif mode=='Custom':
        filters.append('ch.k in (select k from s.members where name=?)');args.append(group)
    elif group is not None:filters.append('ch.g=?');args.append(group)
    if mode in ('All channels','Group','Duplicates','Filter'):
        # Skip per-channel checks on installations with no hide rules.
        if c.execute('select 1 from s.hidden limit 1').fetchone():
            filters.append('ch.g not in (select g from s.hidden)')
        if c.execute('select 1 from s.excluded limit 1').fetchone():
            filters.append('ch.k not in (select k from s.excluded)')
        rules=c.execute('select scope,term from s.rules').fetchall()
        group_rules=[(scope,t) for scope,t in rules if scope!='Channel']
        if group_rules:
            c.create_function('group_hidden',1,lambda g:int(group_hidden(g,group_rules)))
            filters.append('ch.g not in (select g from groups where group_hidden(g) union select destination from s.placements where group_hidden(destination))')
        for scope,t in rules:
            if scope=='Channel':
                filters.append('instr(ch.fold,?)=0');args.append(t.casefold())
            elif scope in ('Country','Language') and scope.lower() in columns:
                filters.append("tag_matches(ch."+scope.lower()+",?)=0");args.append(t.casefold())
                c.create_function('tag_matches',2,lambda value,word:int(match_tag(value,word)))
    aliases=term and c.execute('select 1 from s.aliases limit 1').fetchone()
    for word in term.casefold().split()[:12]:
        if not aliases:
            filters.append('instr(ch.fold,?)>0');args.append(word)
            continue
        filters.append('(instr(ch.fold,?)>0 or ch.k in (select k from s.aliases where instr(folded(title),?)>0))')
        args.extend((word,word))
    if mode=='Duplicates' and 'variant' in columns:
        filters.append("ch.variant!='' and ch.variant in (select variant from ch group by variant having count(distinct k)>1)")
    if filters:sql+='where '+' and '.join(filters)
    saved=c.execute("select value from s.prefs where key='options'").fetchone()
    opts=json.loads(saved[0]) if saved else {}
    ordering=['ch.rowid','coalesce((select title from s.aliases where k=ch.k),ch.name) collate nocase,ch.rowid',
        'coalesce((select n from s.numbers where k=ch.k),1000000),ch.rowid',
        'coalesce((select n from s.positions where k=ch.k),2147483647),ch.rowid']
    pin='exists(select 1 from s.fav where k=ch.k) desc,' if opts.get('pin') else ''
    order=' order by '+pin+ordering[opts.get('sort',0)]
    if mode=='Duplicates' and 'variant' in columns:order=' order by ch.variant,ch.name'
    elif mode=='Duplicates':
        sql+=(' and ' if filters else ' where ')+'ch.fold in (select ch.fold'+sql+' group by ch.fold having count(*)>1)'
        args=args+args
        order=' order by ch.fold,ch.rowid'
    if mode=='Stars':order=' order by fm.rank'
    if mode=='Recent':order=' order by r.t desc'
    fields="""select ch.k,coalesce((select title from s.aliases where k=ch.k),ch.name),
        coalesce((select title from s.labels where g=ch.g),ch.g),ch.id,ch.url,
        exists(select 1 from s.fav where k=ch.k),"""+logo
    return fields,sql,order,args

def match_tag(value,term):
    return term.casefold() in (value.casefold().strip(),*re.split(r'[^\w]+',value.casefold()))

def group_hidden(g,rules):
    for scope,word in rules:
        if scope=='Group' and word.casefold() in g.casefold():return True
        if scope in ('Country','Language') and match_tag(g,word):return True
    return False

def query(mode,group,term,page,token,window=None,span=7200):
    """Return (rows, total, zero-based page, shows) for a cancellable library request."""
    with contextlib.closing(db('channels')) as c:
        c.set_progress_handler(lambda: int(not token()),2000)
        fields,sql,order,args=selection(c,mode,group,term)
        # For selective searches read just the compact name index once, then
        # look up the matching page by rowid. Bound memory for common terms.
        ids=None
        if (term.strip() and sql.startswith(' from ch where instr(ch.fold,')
                and order==' order by ch.rowid'
                and c.execute("select 1 from sqlite_master where type='index' and name='names_idx'").fetchone()):
            scan=c.execute('select rowid'+sql.replace(' from ch ',' from ch indexed by names_idx ',1),args)
            ids=scan.fetchmany(SIZE+1)
            scan.close()
            if len(ids)>SIZE:ids=None
        if ids is not None:
            total=len(ids)
            args=[r[0] for r in ids]
            sql=' from ch where rowid in ('+','.join('?' for _ in ids)+')'
        elif sql==' from ch ':
            total=c.execute('select total from info').fetchone()[0]
        else:
            total=c.execute('select count(*)'+sql,args).fetchone()[0]
        page=max(0,min(page,(total-1)//SIZE))
        rows=c.execute(fields+sql+order+' limit ? offset ?',args+[SIZE,page*SIZE]).fetchall()
    shows={}
    if (ROOT/'guide.db').exists():
        now=int(time.time())
        with contextlib.closing(db('guide')) as c, contextlib.closing(db('settings')) as state:
            ids=[r[0] for r in rows]
            marks=','.join('?' for _ in ids)
            mapping={k:(name,mins*60) for k,name,mins in state.execute(
                f'select k,station,offset from matches where k in ({marks})',ids)}
            start=now if window is None else window
            end=start+(span if window is not None else 86400)
            import epg
            linked={r[0] for r in state.execute(f'select k from guide_links where k in ({marks})',ids)}
            cache={}
            for key,_,_,station,*_ in rows:
                original=station
                override,shift=mapping.get(key,('',0))
                station=override or station
                if not station:continue
                pair=(station,shift,key if key in linked else None)
                if pair not in cache:
                    cache[pair]=epg.resolve(c,state,key,original,start,end,window is None)
                entries=cache[pair]
                if window is not None:shows[key]=entries
                elif entries and entries[0][1]<=now:
                    shows[key]=entries[0]+(entries[1][0] if len(entries)>1 else '',)
    return rows,total,page,shows

def by_key(key):
    if not key or not info('channels'):return None
    with contextlib.closing(db('channels')) as c:
        fields,sql,_,args=selection(c,'Saved',None,'')
        return c.execute(fields+sql+" where ch.k=? limit 1",(key,)).fetchone()

def due(last_try, hours, now):
    if not hours or now-last_try<1800:return []
    ch=info('channels')
    if not ch or not ch[0].startswith('xc:'):return []
    return [(kind,data[0]) for kind in ('channels','guide')
            if (data:=info(kind)) and data[0]==ch[0] and now-data[2]>=hours*3600]
