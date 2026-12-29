import os, sqlite3, hashlib, re, time, datetime, gzip, urllib.request, urllib.parse, contextlib, tempfile
from pathlib import Path
import xtream
import xml.etree.ElementTree as ET

ROOT=Path(os.getenv("XDG_DATA_HOME") or Path.home()/".local/share")/"relay-iptv"
ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
DEFAULT=Path.home()/".iptv-guide"
SIZE=60
def db(name):
    return sqlite3.connect(ROOT/(name+'.db'),timeout=10)
def settings():
    c=db('settings')
    c.executescript('create table if not exists fav(k text primary key);create table if not exists recent(k text primary key,t real);')
    c.executescript("""
        create table if not exists prefs(key text primary key,value text);
        create table if not exists hidden(g text primary key);
        create table if not exists collections(name text primary key);
        create table if not exists members(name text,k text,primary key(name,k));
        create index if not exists by_channel on members(k);
    """)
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
    title=group=guide=logo=''
    for raw in f:
        line=raw.decode('utf-8-sig','replace').strip()
        if not line:continue
        if line.startswith('#EXTINF:'):
            meta={k.lower():v.strip() for k,v in attrs.findall(line)}
            title=attrs.sub('',line).partition(',')[2].strip() or meta.get('tvg-name','')
            group=meta.get('group-title','')
            guide=meta.get('tvg-id','')
            logo=meta.get('tvg-logo','')
        elif line.startswith('#EXTGRP:'):group=line[8:].strip()
        elif line.startswith('#EXT-X-TARGETDURATION'):raise ValueError()
        elif not line.startswith('#'):
            url=line if line.startswith(('http://','https://')) else urllib.parse.urljoin(path,line)
            if url.startswith(('http://','https://')):
                label=title if title and '://' not in title else 'Unnamed channel'
                key=hashlib.sha256(url.encode()).hexdigest()[:32]
                yield key,label,group or 'Ungrouped',guide,url,label.casefold(),logo
            title=group=guide=logo=''

def stamp(s):
    t=s[:14]
    zone=s[14:].strip() or '+0000'
    return int(datetime.datetime.strptime(t+zone,'%Y%m%d%H%M%S%z').timestamp())
def programmes(f):
    it=ET.iterparse(f,events=('start','end'))
    root=next(it)[1]
    for ev,node in it:
        if ev=='end' and node.tag=='programme':
            try:
                yield node.attrib['channel'],stamp(node.attrib['start']),stamp(node.attrib['stop']),node.findtext('title') or ''
            except (ValueError,KeyError):pass
            node.clear()
            root.clear()

@contextlib.contextmanager
def records(kind,path,login):
    if path.startswith('xc:'):
        login=login or xtream.lookup(path)
        if kind=='channels':
            yield xtream.channels(login,source)
            return
        path=xtream.endpoint(login)
    with source(path) as f:
        yield playlist(f,path) if kind=='channels' else programmes(f)

def build(kind,path,report=lambda n:None,login=None):
    assert kind in ('channels','guide')
    fd,tmp=tempfile.mkstemp(dir=ROOT)
    os.close(fd)
    try:
        with contextlib.closing(sqlite3.connect(tmp)) as c:
            c.executescript('pragma journal_mode=off; pragma synchronous=off; pragma temp_store=file;create table info(path text,total integer,loaded real);')
            channels=kind=='channels'
            c.execute('create table ch(k,name,g,id,url,fold,logo)' if channels else 'create table epg(id,start,stop,title)')
            count=0
            with records(kind,path,login) as rows:
                sql='insert into ch values(?,?,?,?,?,?,?)' if channels else 'insert into epg values(?,?,?,?)'
                batch=[]
                for row in rows:
                    batch.append(row)
                    count+=1
                    if len(batch)==5000:
                        c.executemany(sql,batch);batch.clear();report(count)
                c.executemany(sql,batch)
            if not count:raise ValueError()
            if channels:
                c.executescript('create index groups_idx on ch(g);create index key_idx on ch(k);create table groups as select g,count(*) n from ch group by g order by g collate nocase;')
            else:c.execute('create index timings on epg(id,start)')
            c.execute('insert into info values(?,?,?)',(path,count,time.time()))
            c.commit()
        os.replace(tmp,ROOT/(kind+'.db'))
        return count
    finally:
        Path(tmp).unlink(missing_ok=True)

def info(kind):
    if not (ROOT/(kind+'.db')).exists():return None
    with contextlib.closing(db(kind)) as c:return c.execute('select * from info').fetchone()
def query(mode,group,term,page,token,window=None):
    with contextlib.closing(db('channels')) as c:
        c.set_progress_handler(lambda: int(not token()),2000)
        c.execute('attach database ? as s',(str(ROOT/'settings.db'),))
        sql=' from ch '
        if mode=='Recent':sql+='join s.recent r using(k) '
        if mode=='Favourites':sql+='join s.fav f using(k) '
        args=[];filters=[]
        if mode=='Custom':
            filters.append('ch.k in (select k from s.members where name=?)');args.append(group)
        elif group is not None:filters.append('g=?');args.append(group)
        if mode=='All channels' and c.execute('select 1 from s.hidden limit 1').fetchone():
            filters.append('g not in (select g from s.hidden)')
        for word in term.casefold().split()[:12]:
            filters.append('instr(fold,?)>0');args.append(word)
        if filters:sql+='where '+' and '.join(filters)
        total=c.execute('select count(*)'+sql,args).fetchone()[0]
        if mode=='Recent':sql+=' order by r.t desc'
        page=max(0,min(page,(total-1)//SIZE))
        logo='logo' if any(col[1]=='logo' for col in c.execute('pragma table_info(ch)')) else "''"
        rows=c.execute('select ch.k,name,g,id,url,exists(select 1 from s.fav where k=ch.k),'+logo+sql+' limit ? offset ?',args+[SIZE,page*SIZE]).fetchall()
    shows={}
    if (ROOT/'guide.db').exists():
        now=int(time.time())
        with contextlib.closing(db('guide')) as c:
            for i in {r[3] for r in rows if r[3]}:
                if window is not None:
                    shows[i]=c.execute('select title,start,stop from epg where id=? and start<? and stop>? order by start',(i,window+7200,window)).fetchall()
                else:shows[i]=c.execute('select title,start,stop from epg where id=? and start<=? and stop>? order by start desc limit 1',(i,now,now)).fetchone()
    return rows,total,page,shows

def by_key(key):
    if not key or not info('channels'):return None
    with contextlib.closing(db('channels')) as c:
        return c.execute("select k,name,g,id,url,0,'' from ch where k=? limit 1",(key,)).fetchone()

def due(last_try, hours, now):
    if not hours or now-last_try<1800:return []
    ch=info('channels')
    if not ch or not ch[0].startswith('xc:'):return []
    return [(kind,data[0]) for kind in ('channels','guide')
            if (data:=info(kind)) and data[0]==ch[0] and now-data[2]>=hours*3600]
