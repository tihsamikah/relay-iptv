# SPDX-License-Identifier: GPL-3.0-or-later
"""Private feed snapshots and atomically published browsing databases."""
import hashlib
import copy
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
from epg import merge as merge_guides

ICONS=['◆','●','★','▶','☀','♥','▦','◉']
COLOURS=['#9983ff','#2886dc','#1aab86','#ed778b','#db9736','#ac69db']
VIEWS=['All channels','Group','Favourites','Filter','Recent','Custom','Stars']
LABELS=['All channels','Provider groups','Favourites','Filters','Recent','Custom groups','Favourite lists']


def new_feed(kind,path,index,hours=24):
    ref=provider.identity(path)
    prefix='Provider' if kind=='channels' else 'Guide'
    return dict(kind=kind,path=path,ref=ref,name=f'{prefix} {index+1}',enabled=True,
                hours=hours,icon=index%len(ICONS),colour=index%len(COLOURS),priority=index,
                retention=-1,shift=0,profile=0,alerts=False,hide=[],groups={},attempt=0,error='')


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


LOW_GUIDE=3*3600
EARLY_COOLDOWN=2*3600


def guide_horizon(feed):
    """Median last stop across stations with listings at import, before time correction."""
    path=cache(feed)
    if not path.exists():return None
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as c:
        loaded=c.execute('select loaded from info').fetchone()[0]
        ends=[r[0] for r in c.execute('select max(stop) as finish from epg group by id having max(stop)>? order by finish',
                                        (loaded-feed['shift']*60,))]
    # Lower median avoids a few long events masking an exhausted source.
    return loaded,ends[(len(ends)-1)//2] if ends else 0


def remaining(feed,horizons,now,loaded):
    sample=horizons.get(feed['ref'])
    if not sample or sample[0]!=loaded:return None
    return max(0,int(sample[1]+feed['shift']*60-now))


def next_refresh(f,loaded,horizons=None):
    """Return the next eligible epoch time, or None for a disabled or manual feed."""
    if not f['enabled'] or not f['hours']:return None
    guide=f['kind']=='guide'
    attempt=f.get('attempt',0)
    when=max(loaded+f['hours']*3600,attempt+(3600 if guide else 1800))
    sample=(horizons or {}).get(f['ref'])
    if guide and sample and sample[0]==loaded:
        early=max(sample[1]+f['shift']*60-LOW_GUIDE,max(loaded,attempt)+EARLY_COOLDOWN)
        when=min(when,early)
    return when


def due(feeds,now,horizons=None):
    jobs=[]
    for f in feeds:
        if not f['enabled'] or not f['hours']:continue
        if next_refresh(f,metadata(f)[1],horizons)<=now:
            jobs.append((f['kind'],f['path']))
    return jobs


def guide_status(f,horizons,now):
    def stamp(t):return time.strftime('%d %b %H:%M',time.localtime(t)) if t else '—'
    count,loaded=metadata(f)
    when=next_refresh(f,loaded,horizons)
    next_time=('Disabled' if not f['enabled'] else 'Manual' if when is None else
               'Due' if when<=now else stamp(when))
    failed=f.get('last_failure') or (f.get('attempt') if f.get('error') else None)
    previous=f.get('previous_count',0)
    warning=f'Listings down {100*(1-count/previous):.0f}% ({previous:,} → {count:,})' if previous and count<=previous*.7 else ''
    return f'Next {next_time}   ·   Last success {stamp(loaded)}   ·   Last failure {stamp(failed)}',warning


def source_map(keys):
    if not keys or not (lib.ROOT/'channels.db').exists():return {}
    with closing(lib.db('channels')) as c:
        if not any(x[1]=='provider' for x in c.execute('pragma table_info(ch)')):return {}
        return dict(c.execute('select k,provider from ch where k in ('+','.join('?' for _ in keys)+')',keys))


def publish(kind,feeds,days=0):
    """Merge enabled snapshots in priority order and replace one complete browsing database."""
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
    """Keep legacy keys for the primary source and namespace other providers by reference."""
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


def refresh(c,feeds,jobs,login,report,days=0):
    """Protect the last published files while importing a batch of (kind, path) jobs."""
    # A failed merge or settings commit must not promote a broken snapshot
    # on a later refresh. Hard links keep the previous files without copying.
    jobs=list(jobs)
    original=copy.deepcopy(feeds)
    paths=set()
    for kind,path in jobs:
        ref=provider.identity(path)
        feed=next((f for f in feeds if f['kind']==kind and f['ref']==ref),None)
        paths.update((cache(feed or new_feed(kind,path,0)),lib.ROOT/(kind+'.db')))
    with tempfile.TemporaryDirectory(dir=lib.ROOT) as folder:
        backups={p:Path(folder)/p.name for p in paths}
        for p,backup in backups.items():
            if p.exists():os.link(p,backup)
        try:
            return refresh_sources(c,feeds,jobs,login,report,days)
        except Exception:
            feeds[:]=original
            for p,backup in backups.items():
                if not backup.exists():p.unlink(missing_ok=True)
                elif not p.exists() or not p.samefile(backup):os.replace(backup,p)
            raise


def refresh_sources(c,feeds,jobs,login,report,days):
    """Retain previous snapshots for individual failures and publish successful sources."""
    changed=set();messages=[];failed=False
    for index,(kind,path) in enumerate(jobs,1):
        ref=provider.identity(path)
        feed=next((f for f in feeds if f['kind']==kind and f['ref']==ref),None)
        new=feed is None
        if new:feed=new_feed(kind,path,sum(f['kind']==kind for f in feeds),24 if path.startswith('xc:') else 0)
        if feed.get('error'):feed.setdefault('last_failure',feed.get('attempt',0))
        feed['attempt']=time.time()
        try:
            if kind=='guide':previous=metadata(feed)[0]
            stage=f"{index}/{len(jobs)}  ·  {feed['name']}"
            report(stage+'  ·  Reading…')
            n=lib.build(kind,path,lambda n:report(f"{stage}   ·   {n:,}"),login,destination=cache(feed),snapshot=kind=='channels',
                        filters=feed.get('filters',{}),shift=feed['shift'],protect=not new and kind=='guide' and cache(feed).exists())
            if kind=='guide':
                feed['previous_count']=previous
                if previous and n<=previous*.7:
                    messages.append(f"Check {feed['name']} · listings down {100*(1-n/previous):.0f}%")
                feed.pop('pending',None)
                feed['downloads']=feed.get('downloads',0)+1
            if new:feeds.append(feed)
            feed['error']='';changed.add(kind)
            messages.append(f"{feed['name']}   ·   {n:,} entries")
            if kind=='channels' and login and not lib.xtream.remember(login):
                messages.append('Login available for this session only')
        except Exception:
            failed=True
            if feed.get('pending'):feeds.remove(feed)
            feed['last_failure']=time.time()
            feed['error']='Refresh failed. Check source, connection or keyring.'
            messages.append(feed['name']+'   ·   '+feed['error'])
            if login and kind=='channels':break
    for kind in sorted(changed):
        report('Indexing '+kind+'…')
        publish(kind,feeds,days)
    save(c,feeds)
    if 'channels' in changed:
        import playlist
        try:
            count=playlist.apply_rules(c)
            if count:messages.append(f'{count:,} automatic playlist edits')
        except Exception:
            messages.append('Library updated. Automatic edits failed. Review saved rules.')
    return ('Refresh complete  ·  ' if changed and not failed
            else 'Refresh incomplete  ·  Previous data kept for failed sources.  ')+'   /   '.join(messages)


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
