# SPDX-License-Identifier: GPL-3.0-or-later
"""Source-aware XMLTV schedules. All times are UTC epoch seconds."""
from bisect import bisect_right
from contextlib import closing
from collections import defaultdict
from itertools import groupby
import re
import time
import library as lib
import insights
import playlist

SCHEMA="""create table if not exists guide_links(
    k text primary key,ref text,prefer integer,identity text,shared integer);"""


def fill(primary,secondary):
    """Subtract already covered half-open intervals, preserving all metadata."""
    busy=[]
    for _,a,b,*_ in primary:
        if busy and a<=busy[-1][1]:busy[-1]=(busy[-1][0],max(b,busy[-1][1]))
        else:busy.append((a,b))
    ends=[b for a,b in busy]
    for title,a,b,*rest in secondary:
        i=bisect_right(ends,a)
        while i<len(busy) and busy[i][0]<b:
            left,right=busy[i]
            if a<left:yield (title,a,left,*rest)
            a=max(a,right)
            i+=1
        if a<b:yield (title,a,b,*rest)


def merge(c,active,days):
    """Build the schedule in priority order. Apply each source shift in minutes before gap filling."""
    import catalog
    c.executescript('''create table epg(id,start,stop,title,description,category,art,feed);
        create table stations(id text primary key,name text);
        create table origins(ref,id,name,primary key(ref,id));
        create table language_tags(id,lang);
        create index timings on epg(id,start);''')
    multi=len(active)>1
    # A manual assignment may need a programme hidden by source priority.
    # One source needs no extra copy because nothing can override it.
    if multi:c.execute('create table raw as select * from epg where 0')
    else:c.execute('create view raw as select * from epg')
    now=int(time.time())
    for index,f in enumerate(active):
        path=catalog.cache(f)
        if not path.exists():raise ValueError('Missing XMLTV')
        c.execute('attach database ? as feed',(str(path),))
        offset=f['shift']*60
        retention=f.get('retention',-1)
        if retention<0:retention=days
        cutoff=now-retention*86400 if retention else -2**60
        ref=f['ref']
        stations='select id,name from feed.stations' if c.execute("select 1 from feed.sqlite_master where name='stations'").fetchone() else 'select distinct id,id as name from feed.epg'
        c.execute('insert or ignore into stations '+stations)
        c.execute('insert or ignore into origins select ?,id,name from ('+stations+')',(ref,))
        if c.execute("select 1 from feed.sqlite_master where name='languages'").fetchone():
            c.execute('insert into language_tags select id,lang from feed.languages')
        extended=any(x[1]=='description' for x in c.execute('pragma feed.table_info(epg)'))
        extra="description,category,art" if extended else "'','',''"
        sql=f"select id,start+?,stop+?,title,{extra},? from feed.epg where stop+?>? and stop>start and trim(title)<>''"
        args=(offset,offset,ref,offset,cutoff)
        if multi:c.execute('insert into raw '+sql,args)
        if not index:c.execute('insert into main.epg '+sql,args)
        else:
            rows=c.execute(sql+' order by id,start',args)
            for sid,batch in groupby(rows,lambda r:r[0]):
                primary=c.execute('select title,start,stop from main.epg where id=? order by start',(sid,))
                others=((r[3],r[1],r[2],*r[4:]) for r in batch)
                c.executemany('insert into main.epg values(?,?,?,?,?,?,?,?)',
                              ((sid,a,b,title,*rest) for title,a,b,*rest in fill(primary,others)))
        c.commit();c.execute('detach database feed')
    if multi:c.execute('create index raw_times on raw(feed,id,start)')
    c.executescript('create index upcoming on epg(start);create index series_name on epg(title collate nocase);')


def modern(c):
    return bool(c.execute("select 1 from sqlite_master where name='origins'").fetchone())


def source_rows(c,ref,sid,start,end,shift=0):
    if not ref or not modern(c):return insights.guide_rows(c,sid,start,end,shift)
    return c.execute('''select title,start+?,stop+?,description,category,art from raw
        where feed=? and id=? and start<? and stop>? order by start''',
        (shift,shift,ref,sid,end-shift,start-shift)).fetchall()


def resolve(c,state,key,orig,start,end,short=False):
    """Return programme rows overlapping [start, end) after applying the channel assignment."""
    sid,offset=insights.remap(state,key,orig)
    link=state.execute('select ref,prefer from guide_links where k=?',(key,)).fetchone()
    if not link:return insights.guide_rows(c,sid,start,end,offset,now_next=short) if sid else []
    ref,prefer=link
    # Include boundaries outside the viewport so clicking a show gives stable times.
    extra=source_rows(c,ref,sid,start,end,offset)
    if orig==sid and (not ref or not modern(c)):return extra
    left=min([start]+[r[1] for r in extra]);right=max([end]+[r[2] for r in extra])
    if orig==sid:
        # Do not fill a corrected station's gaps with its uncorrected copy.
        base=c.execute('''select title,start,stop,description,category,art from epg
            where id=? and feed<>? and start<? and stop>? order by start''',(orig,ref,right,left)).fetchall()
    else:base=insights.guide_rows(c,orig,left,right) if orig else []
    if prefer and base:
        extra=source_rows(c,ref,sid,min(left,base[0][1]),max(right,base[-1][2]),offset)
    first,other=(extra,base) if prefer else (base,extra)
    rows=sorted([*first,*fill(first,other)],key=lambda r:r[1])
    return [r for r in rows if r[1]<end and r[2]>start]


def assign(c,key,sid,minutes,ref,prefer,identity,shared=False):
    c.execute('delete from matches where k=?',(key,))
    c.execute('delete from guide_links where k=?',(key,))
    if sid:
        c.execute('insert into matches values(?,?,?)',(key,sid,minutes))
        c.execute('insert into guide_links values(?,?,?,?,?)',(key,ref,int(prefer),identity,int(shared)))


def stem(name):
    return insights.stem(playlist.clean_name(name,('prefix','quality','codec')))


def choose_ids(filters):
    explicit={s.strip() for s in filters.get('ids','').split(',') if s.strip()}
    country=filters.get('country','').strip().casefold()
    language=filters.get('language','').strip().casefold()
    if not (country or language or filters.get('relevant')):return explicit or None
    if not (lib.ROOT/'channels.db').exists():raise ValueError('Import a playlist first.')
    with closing(lib.db('channels')) as c,closing(lib.db('settings')) as state:
        aliases=dict(state.execute('select k,station from matches'))
        ids=set()
        for k,sid,g,cc,lang in c.execute('select k,id,g,country,language from ch'):
            codes=re.findall(r'\w+',(cc or g).casefold())
            if country and country not in codes and not (country in ('uk','gb') and {'uk','gb'}.intersection(codes)):continue
            if language and language not in re.findall(r'\w+',lang.casefold()):continue
            ids.update((sid,aliases.get(k,'')))
    ids.discard('')
    return ids & explicit if explicit else ids


def identity(title,sid):
    return sid.casefold()+'|'+stem(title)


def first_gap(intervals,now,hours=6):
    """Return the first gap of five minutes or longer in sorted programme intervals."""
    cursor=now
    end=now+hours*3600
    for start,stop in intervals:
        if min(start,end)-cursor>=300:return cursor
        cursor=max(cursor,stop)
        if cursor>=end:return None
    return cursor if end-cursor>=300 else None


def coverage(now):
    """Build station indexes once. Never open a provider connection during matching."""
    import catalog
    if not (lib.ROOT/'channels.db').exists():return []
    with closing(lib.db('settings')) as c:
        import json
        prefs=dict(c.execute("select key,value from prefs where key in ('preferred_country','rank_language')"))
        defaults=[json.loads(prefs.get(k,'""')) for k in ('preferred_country','rank_language')]
        feeds=catalog.read(c)
        refs=[f['ref'] for f in feeds if f['kind']=='guide']
        external_refs={f['ref'] for f in feeds if f.get('external') or (f['kind']=='guide' and f['ref']!=refs[0] and not f['ref'].startswith('xc:'))}
        overrides={k:(sid,minutes) for k,sid,minutes in c.execute('select * from matches')}
        links={k:(ref,prefer,ident,shared) for k,ref,prefer,ident,shared in c.execute('select * from guide_links')}
        families=dict(c.execute('select k,preferred from folded_channels'))
        stars={k for k, in c.execute('select k from fav union select k from favitems')}
        aliases=dict(c.execute('select k,title from aliases'))
    expiry={};owners=defaultdict(set);names=defaultdict(set);tags={};raw={}
    if (lib.ROOT/'guide.db').exists():
        with closing(lib.db('guide')) as c:
            has=modern(c)
            grouped='select id,feed,max(stop) from epg group by id,feed' if has else "select id,'',max(stop) from epg group by id"
            for sid,ref,end in c.execute(grouped):
                expiry[sid]=max(expiry.get(sid,0),end)
                if end>now:owners[sid].add(ref)
            if has:
                raw={(ref,sid):end for ref,sid,end in c.execute('select feed,id,max(stop) from raw group by feed,id')}
            for sid,n in c.execute('select id,name from stations'):
                if expiry.get(sid,0)<=now:continue
                tags[sid]=set(re.findall(r'\w+',(n+' '+sid).casefold()))
                for token in (stem(n),stem(sid.split('.')[0]),sid.casefold()):
                    if token:names[token].add(sid)
            if has:
                for sid,lang in c.execute('select id,lang from language_tags'):
                    if sid in tags:tags[sid].update(re.findall(r'\w+',lang.casefold()))
    # Query each ordinary station once. Resolve custom assignments through the
    # same merge path as the guide, including offsets and gap filling.
    current_only=set()
    gaps={};custom_gaps={}
    if expiry:
        with closing(lib.db('guide')) as guide:
            rows=guide.execute('select id,start,stop from epg where stop>? and start<? order by id,start',(now,now+21600))
            for sid,group in groupby(rows,lambda r:r[0]):
                gaps[sid]=first_gap(((r[1],r[2]) for r in group),now)
            current_only={sid for sid, in guide.execute(
                'select id from epg where stop>? group by id having max(start)<=?',(now,now))}

    prior=defaultdict(set)
    for k,(ref,prefer,ident,shared) in links.items():
        if k in overrides and ident:
            s,m=overrides[k]
            if raw.get((ref,s),0) + m*60>now or (not ref and expiry.get(s,0)+m*60>now):
                prior[ident].add((s,ref,m*60,prefer))
    rows=[]
    with closing(lib.db('channels')) as c:
        c.execute('attach database ? as s',(str(lib.ROOT/'settings.db'),))
        columns={r[1] for r in c.execute('pragma table_info(ch)')}
        fields=','.join('ch.'+x if x in columns else "''" for x in ('provider','country','language'))
        data=c.execute('select ch.k,ch.name,ch.id,ch.g,'+fields+lib.channel_source(c,columns)+'order by ch.name collate nocase').fetchall()
    corrected=set()
    if expiry and (overrides or links):
        with closing(lib.db('guide')) as guide,closing(lib.db('settings')) as state:
            for key,_,orig,*_ in data:
                if key not in overrides and key not in links:continue
                entries=resolve(guide,state,key,orig,now,now+366*86400,True)
                if entries and entries[0][1]<=now and len(entries)==1:corrected.add(key)
                visible=resolve(guide,state,key,orig,now,now+21600)
                custom_gaps[key]=first_gap(((r[1],r[2]) for r in visible),now)
    siblings=defaultdict(set)
    for k,title,sid,g,provider,country,lang in data:
        target=overrides.get(k,(sid,0))[0]
        if expiry.get(target,0)>now:siblings[families.get(k,k)].add(target)
    for k,title,orig,g,provider,country,lang in data:
        name=aliases.get(k,title)
        sid,m=overrides.get(k,(orig,0))
        ref,prefer,_,shared=links.get(k,('',1,'',0))
        until=raw.get((ref,sid),0) if ref and raw else expiry.get(sid,0)
        base=expiry.get(orig,0) if k in links and sid!=orig else 0
        status='Expired' if until or base else 'Missing'
        suggestion=None;confidence=''
        country=country or (re.match(r'^([a-zA-Z]{2,3})\s*[|:]',title) or ['',''])[1].upper()
        if max(until+m*60,base)>now:
            external=bool((ref in external_refs and until+m*60>now) or
                          bool(owners.get(sid,set()) & external_refs))
            status='Shared' if shared else 'External' if external else 'Provider'
        else:
            token=stem(title)
            choices=names.get(token,set())|names.get(stem(name),set())|names.get(orig.casefold(),set())
            related=siblings.get(families.get(k,k),set())
            known=prior.get(identity(name,orig),set())
            if len(known)==1:
                suggestion=next(iter(known));confidence='Prior approval'
            elif choices or related:
                hints=set(re.findall(r'\w+',(' '.join([country or defaults[0],lang or defaults[1],g])).casefold()))
                def score(s):
                    return (s.casefold()==orig.casefold(),s in related,len(tags.get(s,set())&hints))
                ranked=sorted(choices|related,key=lambda s:(score(s),s),reverse=True)
                best=ranked[0]
                suggestion=(best,'',m*60,0)
                region=best.rsplit('.',1)[-1].casefold()
                mismatched=country and len(region)==2 and region!=country.casefold().replace('uk','gb')
                uncertain=(len(ranked)>1 or best in related or '+' in title+name+best or mismatched or
                           k in overrides or token.isdigit() or len(token)<3 or
                           bool(re.search(r'\b(north|south|east|west|regional|local)\b',title,re.I)))
                confidence='Review' if uncertain else 'Strong'
        last=(k in corrected if k in overrides or k in links else sid in current_only)
        rows.append((k,name,provider,country,g,k in stars,status,confidence,suggestion,orig,custom_gaps.get(k,gaps.get(sid,now)),last))
    return rows
