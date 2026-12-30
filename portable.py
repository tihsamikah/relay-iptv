# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable preferences and explicit, private M3U exports."""
import contextlib
import json
import os
from pathlib import Path
import re
import tempfile
import time

import library
import xtream
import bundle
import playlist

TABLES = dict(fav=1, hidden=1, collections=1, members=2, aliases=2, labels=2,
              ordering=3, rules=2, excluded=1)
EXTRA = dict(guide_links=5,placements=2,edit_rules=2,version_exclusions=2,folded_channels=2,favsets=3,favitems=3,positions=2,numbers=2,alternatives=3,matches=3,filters=2)
RANGES = {'threshold':(1,4),'font':(11,20),'interval':(30,120),'logo_size':(18,64),'row_height':(36,100),'buffer':(1,60), 'stall':(5,90), 'hours':(0,168), 'volume':(0,100),
          'sidebar_width':(100,20000)}
from tuning import LIMITS
RANGES.update(LIMITS)
FLAGS = {'smooth','fade_sound','stall_note','smart_order','banner','bottom_guide','media_keys','nav_recent','nav_fav','nav_sources','nav_tools','include_logos','black','freeze','audio_loss','tray','hide_close','only_favourites','large_hud','pin','disk_logos','show_restart','show_info','show_mini','show_volume','show_seek','expiry_alerts','adaptive','confirm_stop','measure','confirm_hide','failover','logos','muted','recover','hardware','remember','autoplay'}


@contextlib.contextmanager
def private_file(path):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as out:
            yield out
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def check(data):
    if data.get('format')!='relay-settings-1' or set(data['tables'])!=set(TABLES):
        raise ValueError('Unsupported backup')
    if data['options'].get('interval',30) not in (30,60,120):raise ValueError()
    extra=data.get('views',{})
    if set(extra)-set(EXTRA):raise ValueError()
    for table,rows in extra.items():
        for row in rows:
            if len(row)!=EXTRA[table] or not isinstance(row[0],str):raise ValueError()
            if table=='guide_links':
                if not all(isinstance(row[i],str) for i in (1,3)) or not all(row[i] in (0,1) for i in (2,4)):raise ValueError()
                continue
            if table=='edit_rules':
                if not isinstance(row[1],str):raise ValueError()
                playlist.validate(json.loads(row[1]))
            elif table=='placements':
                if not isinstance(row[1],str) or not 0<len(row[1])<=512 or '\0' in row[1]:raise ValueError()
            elif table in ('folded_channels','version_exclusions'):
                if not isinstance(row[1],str):raise ValueError()
            elif table=='favsets':
                if type(row[1])!=int or type(row[2])!=int or not 0<=row[1]<8 or not 0<=row[2]<6:raise ValueError()
            elif table=='favitems':
                if not isinstance(row[1],str) or type(row[2])!=int or not 0<=row[2]<2**31:raise ValueError()
            elif table in ('numbers','positions'):
                if type(row[1]) is not int or not 0<=row[1]<2**31:raise ValueError()
            elif table=='filters':
                params=json.loads(row[1])
                if set(params)!={'quality','include','exclude','country','language'}:raise ValueError()
                if not all(isinstance(v,str) for v in params.values()) or params['quality'] not in library.insights.QUALITIES:raise ValueError()
            elif not isinstance(row[1],str) or type(row[2])!=int or abs(row[2])>100000:raise ValueError()
    for key,value in data['options'].items():
        if key in FLAGS and type(value) is bool:continue
        if key in RANGES and type(value) is int and RANGES[key][0]<=value<=RANGES[key][1]:continue
        raise ValueError('Invalid setting')
    for table,n in TABLES.items():
        for row in data['tables'][table]:
            if not isinstance(row,(list,tuple)) or len(row)!=n:raise ValueError()
            if table=='ordering':
                if type(row[2]) is not int or row[0] not in ('Group','Custom'):raise ValueError()
                row=row[:2]
            if not all(isinstance(v,str) and 0<len(v)<=4096 and '\0' not in v for v in row):raise ValueError()
            if table=='rules' and row[0] not in ('Country','Language','Group','Channel'):raise ValueError()
    for key,policy in data['policies'].items():
        if not re.fullmatch(r'policy/(?:xc|playlist):[a-f0-9]{64}',key):raise ValueError()
        if set(policy)!={'delay','strict','limit'} or type(policy['strict']) is not bool:raise ValueError()
        if type(policy['delay']) is not int or not 0<=policy['delay']<=30:raise ValueError()
        if type(policy['limit']) is not int or not 1<=policy['limit']<=999:raise ValueError()
    if 'extras' in data:bundle.validate(data['extras'])
    return data


def backup(c,path):
    preferences=dict(c.execute("select key,value from prefs where key='options' or key like 'policy/%'"))
    opts=json.loads(preferences.pop('options','{}'))
    data={'format':'relay-settings-1','options':{k:v for k,v in opts.items() if k in FLAGS or k in RANGES},
          'policies':{k:json.loads(v) for k,v in preferences.items() if re.fullmatch(r'policy/(?:xc|playlist):[a-f0-9]{64}',k)},
          'views':{t:c.execute('select * from '+t).fetchall() for t in EXTRA},
          'tables':{t:c.execute('select * from '+t).fetchall() for t in TABLES}}
    data['extras']=bundle.collect(c,opts)
    check(data)
    data['sha256']=bundle.digest(data)
    if len(json.dumps(data).encode())>128*1024*1024:raise ValueError('Backup too large')
    with private_file(path) as out:json.dump(data,out,ensure_ascii=False)


def automatic(c,reason):
    folder=library.ROOT/'backups'
    folder.mkdir(exist_ok=True,mode=0o700)
    name=time.strftime('%Y%m%d-%H%M%S')+f'-{time.time_ns()%1000000000:09d}-{reason}.relay'
    backup(c,folder/name)
    return folder/name


def read_backup(path):
    if Path(path).stat().st_size>128*1024*1024:raise ValueError()
    data=json.loads(Path(path).read_text(encoding='utf8'))
    checksum=data.pop('sha256',None)
    if ('extras' in data or checksum) and checksum!=bundle.digest(data):raise ValueError('Invalid checksum')
    return check(data)


def scheduled(c,folder,keep):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    target=folder/f'relay-scheduled-{time.time_ns()}.relay'
    with c:
        c.execute('begin')
        backup(c,target)
    read_backup(target)
    files=sorted(p for p in folder.glob('relay-scheduled-*.relay')
                 if re.fullmatch(r'relay-scheduled-[0-9]{19}\.relay',p.name) and not p.is_symlink())
    for old in files[:-keep]:old.unlink()
    return target


def restore(c,data):
    """Restore validated settings and return the location of the pre-restore backup."""
    check(data)
    previous=automatic(c,'before-restore')
    with c:
        for t,n in TABLES.items():
            c.execute('delete from '+t)
            c.executemany('insert into '+t+' values('+','.join('?'*n)+')',data['tables'][t])
        for t,n in EXTRA.items():
            c.execute('delete from '+t)
            c.executemany('insert into '+t+' values('+','.join('?'*n)+')',data.get('views',{}).get(t,[]))
        c.execute("delete from prefs where key in ('options','session') or key like 'policy/%'")
        c.executemany('insert into prefs values(?,?)',[(k,json.dumps(v)) for k,v in
                       {'options':data['options'],**data['policies']}.items()])
        c.execute('delete from edit_history')
        if 'extras' in data:bundle.apply(c,data['extras'])
    return previous


def clean(value):
    return ' '.join(value.replace('"',"'").splitlines()).strip()


def export(path,mode,group,term):
    """Write playable URLs, including resolved Xtream credentials. Treat this file as secret."""
    if not library.info('channels'):raise ValueError('No channel source')
    count=0
    with contextlib.closing(library.db('channels')) as c, private_file(path) as out:
        fields,sql,order,args=library.selection(c,mode,group,term)
        if mode=='All channels' and order==' order by ch.rowid':
            order=""" order by coalesce((select rank from s.ordering where kind='Group'
                     and item=ch.g),2147483647),ch.g collate nocase,ch.rowid"""
        out.write('#EXTM3U\n')
        for _,name,g,epg,url,_,logo in c.execute(fields+sql+order,args):
            if url.startswith('xc:'):
                ref,sid=url.split('/')
                url=xtream.stream_url(xtream.lookup(ref),sid)
            if not url.startswith(('http://','https://')) or '\r' in url or '\n' in url:raise ValueError()
            title=group if mode=='Custom' else g
            out.write(f'#EXTINF:-1 tvg-id="{clean(epg)}" tvg-logo="{clean(logo)}" group-title="{clean(title)}",{clean(name)}\n{url}\n')
            count+=1
        if not count:raise ValueError()
    return count


if __name__=='__main__':
    if (library.ROOT/'settings.db').exists():
        with contextlib.closing(library.settings()) as c:automatic(c,'before-upgrade')
