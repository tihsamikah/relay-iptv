"""Private feed snapshots and atomically published browsing databases."""
import hashlib
import json
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
import library as lib
import provider
import insights

ICONS=['◆','●','★','▶','☀','♥','▦','◉']
COLOURS=['#9983ff','#2886dc','#1aab86','#ed778b','#db9736','#ac69db']
VIEWS=['All channels','Group','Favourites','Filter','Recent','Custom','Stars']
LABELS=['All channels','Provider groups','Favourites','Filters','Recent','Custom groups','Favourite lists']


def new_feed(kind,path,index,hours=24):
    ref=provider.identity(path)
    prefix='Provider' if kind=='channels' else 'Guide'
    return dict(kind=kind,path=path,ref=ref,name=f'{prefix} {index+1}',enabled=True,
                hours=hours,icon=index%len(ICONS),colour=index%len(COLOURS),priority=index,
                shift=0,profile=0,alerts=False,hide=[],groups={},attempt=0,error='')


def cache(f):
    stamp=hashlib.sha256(f['ref'].encode()).hexdigest()
    return lib.ROOT/('feed-'+f['kind']+'-'+stamp+'.db')


def metadata(feed):
    path=cache(feed)
    if not path.exists():return 0,0
    with closing(sqlite3.connect(path)) as c:
        return c.execute('select total,loaded from info').fetchone()


def save(c,feeds):
    with c:c.execute("insert or replace into prefs values('catalog',?)",(json.dumps(feeds),))


def read(c):
    r=c.execute("select value from prefs where key='catalog'").fetchone()
    return json.loads(r[0]) if r else []


def bootstrap(c,prefs):
    """Keep legacy IDs and the original database as the primary snapshot."""
    existing=read(c)
    if existing:return existing
    feeds=[]
    for kind in ('channels','guide'):
        data=lib.info(kind)
        if not data:continue
        f=new_feed(kind,data[0],0,prefs['hours'] if data[0].startswith('xc:') else 0)
        f['alerts']=prefs['expiry_alerts']
        f['name']='Primary provider' if kind=='channels' else 'Primary guide'
        path=cache(f)
        if not path.exists():os.link(lib.ROOT/(kind+'.db'),path)
        feeds.append(f)
    if feeds:save(c,feeds)
    return feeds


def due(feeds,now):
    return [(f['kind'],f['path']) for f in feeds if f['enabled'] and f['hours']
            and now-f.get('attempt',0)>1800 and now-metadata(f)[1]>=f['hours']*3600]


def source_map(keys):
    if not keys or not (lib.ROOT/'channels.db').exists():return {}
    with closing(lib.db('channels')) as c:
        if not any(x[1]=='provider' for x in c.execute('pragma table_info(ch)')):return {}
        return dict(c.execute('select k,provider from ch where k in ('+','.join('?' for _ in keys)+')',keys))


def publish(kind,feeds,days=0):
    selected=[f for f in feeds if f['kind']==kind]
    if not selected:return
    active=sorted([f for f in selected if f['enabled']],key=lambda x:x['priority'])
    fd,tmp=tempfile.mkstemp(dir=lib.ROOT);os.close(fd)
    dest=lib.ROOT/(kind+'.db')
    try:
        with closing(sqlite3.connect(tmp)) as c:
            c.executescript('pragma journal_mode=off; pragma synchronous=off; create table info(path,total,loaded);')
            if kind=='channels':merge_channels(c,active,selected[0]['ref'],dest)
            else:merge_guides(c,active,days)
            first=(active or selected)[0]
            count=c.execute('select count(*) from '+('ch' if kind=='channels' else 'epg')).fetchone()[0]
            c.execute('insert into info values(?,?,?)',(first['path'],count,metadata(first)[1]))
            c.commit()
        os.replace(tmp,dest)
    finally:Path(tmp).unlink(missing_ok=True)


def merge_channels(c,active,primary,previous):
    c.execute('create table ch(k,name,g,id,url,fold,logo,country,language,provider,variant)')
    c.create_function('variant',1,insights.stem,deterministic=True)
    for f in active:
        if not cache(f).exists():raise ValueError('Missing playlist')
        c.execute('attach database ? as feed',(str(cache(f)),))
        ref=f['ref']
        c.create_function('stable',1,lambda k:k if ref==primary else hashlib.sha256((ref+':'+k).encode()).hexdigest()[:32])
        c.create_function('category',1,lambda g:f['groups'].get(g,g))
        cols={x[1] for x in c.execute('pragma feed.table_info(ch)')}
        extra=','.join(k if k in cols else "''" for k in ['logo','country','language'])
        c.execute(f'''insert into ch select stable(k),name,category(g),id,url,fold,{extra},?,variant(name)
                      from feed.ch order by rowid''',(ref,))
        c.commit();c.execute('detach database feed')
    c.executescript('''create index names_idx on ch(fold);create index key_idx on ch(k);
        create index provider_idx on ch(provider);create index variants_idx on ch(variant);
        create index groups_idx on ch(g);create index guide_match_idx on ch(id);
        create table groups as select g,count(*) n from ch group by g order by g collate nocase;''')
    insights.compare(c,previous if previous.exists() else None)


def merge_guides(c,active,days):
    c.executescript('''create table epg(id,start,stop,title,description,category,art,feed);
        create table stations(id text primary key,name text);create index timings on epg(id,start);''')
    cutoff=int(time.time())-days*86400 if days else -2**60
    for index,f in enumerate(active):
        if not cache(f).exists():raise ValueError('Missing XMLTV')
        c.execute('attach database ? as feed',(str(cache(f)),))
        offset=f['shift']*60
        if c.execute("select 1 from feed.sqlite_master where name='stations'").fetchone():
            c.execute('insert or ignore into stations select id,name from feed.stations')
        extended=any(x[1]=='description' for x in c.execute('pragma feed.table_info(epg)'))
        extra="description,category,art" if extended else "'','',''"
        # For each station keep the highest-priority guide with current/future data.
        condition=''
        args=[offset,offset,f['ref'],offset,cutoff]
        if index:
            c.execute('create temp table used(id primary key)')
            c.execute('insert or ignore into used select id from epg where stop>?',(int(time.time()),))
            condition='and p.id not in (select id from used)'
        c.execute(f'''insert into main.epg select id,start+?,stop+?,title,{extra},?
                      from feed.epg p where stop+?>? {condition}''',args)
        if index:c.execute('drop table used')
        c.commit();c.execute('detach database feed')
    c.executescript('create index upcoming on epg(start);create index series_name on epg(title collate nocase,start);')


def refresh(c,feeds,jobs,login,report,days=0):
    changed=set();messages=[]
    for kind,path in jobs:
        ref=provider.identity(path)
        feed=next((f for f in feeds if f['kind']==kind and f['ref']==ref),None)
        new=feed is None
        if new:feed=new_feed(kind,path,sum(f['kind']==kind for f in feeds),24 if path.startswith('xc:') else 0)
        feed['attempt']=time.time()
        try:
            n=lib.build(kind,path,lambda n:report(f"{feed['name']}   ·   {n:,}"),login,destination=cache(feed))
            if new:feeds.append(feed)
            feed['error']='';changed.add(kind)
            messages.append(f"{feed['name']}   ·   {n:,} entries")
            if kind=='channels' and login and not lib.xtream.remember(login):
                messages.append('Login available for this session only')
        except Exception:
            feed['error']='Refresh failed. Check source, connection or keyring.'
            messages.append(feed['name']+'   ·   '+feed['error'])
            if login and kind=='channels':break
    for kind in sorted(changed):publish(kind,feeds,days)
    save(c,feeds)
    if 'channels' in changed:
        import playlist
        try:
            count=playlist.apply_rules(c)
            if count:messages.append(f'{count:,} automatic playlist edits')
        except Exception:
            messages.append('Library updated. Automatic edits failed. Review saved rules.')
    return '   /   '.join(messages)


def perspective(c,columns,mode,filters,args):
    if 'provider' not in columns or mode=='Saved':return
    opts=dict(c.execute("select key,value from s.prefs where key in ('catalog','scope')"))
    scope=json.loads(opts.get('scope','null'))
    providers=[f for f in json.loads(opts.get('catalog','[]')) if f['kind']=='channels' and f['enabled']]
    if scope and any(f['ref']==scope for f in providers):
        filters.append('ch.provider=?');args.append(scope)
    else:
        for f in providers:
            if mode in f['hide']:
                filters.append('ch.provider<>?');args.append(f['ref'])
    if mode in ('All channels','Group','Filter') and not scope:
        if c.execute('select 1 from s.folded_channels limit 1').fetchone():
            filters.append('''ch.k not in (select fc.k from s.folded_channels fc where fc.k is not null
                           and exists(select 1 from ch preferred where preferred.k=fc.preferred))''')
