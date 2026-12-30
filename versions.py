# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline ranking and transactional edits for equivalent streams."""
from contextlib import closing
from dataclasses import dataclass
import library
import insights

CRITERIA=['Reliability','Resolution','Frame rate','Provider priority','Bitrate','Language','Balanced']
FREE="""ch.k not in (select k from s.version_exclusions)
    and ch.k not in (select k from s.folded_channels)
    and ch.k not in (select preferred from s.folded_channels)"""


def connect():
    c=library.db('channels')
    c.execute('attach database ? as s',(str(library.ROOT/'settings.db'),))
    return c


def sets(mode,term,page):
    with closing(connect()) as c:
        if not any(x[1]=='variant' for x in c.execute('pragma table_info(ch)')):return []
        if mode==0:
            sql=f"""select variant,variant,count(distinct ch.k) from ch where variant!=''
                and instr(variant,?) and {FREE} group by variant having count(distinct ch.k)>1"""
            term=insights.stem(term)
        elif mode==1:
            sql="""select ch.k,ch.name,count(distinct f.k)+1 from ch join s.folded_channels f
                on f.preferred=ch.k where instr(ch.fold,?) group by ch.k"""
        else:
            sql="""select distinct ch.k,ch.name,1 from ch join s.version_exclusions x
                on x.k=ch.k where instr(ch.fold,?)"""
        return c.execute(sql+' order by 2,1 limit 51 offset ?',(term.casefold(),page*50)).fetchall()


def family(c,key):
    parent=c.execute('select preferred from folded_channels where k=?',(key,)).fetchone()
    root=parent[0] if parent else key
    return [root]+[k for k, in c.execute('select k from folded_channels where preferred=?',(root,))]


def versions_for(stem,feeds,criterion,language,keys=None):
    rows=[]
    with closing(connect()) as c:
        if keys is None:condition,args='variant=? and '+FREE,[stem]
        else:condition,args='ch.k in ('+','.join('?' for _ in keys)+')',list(keys)
        sql="""select ch.k,ch.name,ch.provider,ch.language,v.height,v.fps,v.rate,v.lang,
               h.good,h.stalled,h.failures from ch left join s.seen_video v on v.k=ch.k
               left join s.health h on h.k=ch.k where """+condition+' group by ch.k order by ch.k'
        for key,title,ref,tag,h,fps,bits,lang,good,stalled,failed in c.execute(sql,args):
            provider=feeds.get(ref,{'name':'Unknown','priority':999})
            samples=(good or 0)+(stalled or 0)
            stable=good/(samples+failed) if samples>=60 else -1
            height=h or {'UHD':2160,'FHD':1080,'HD':720,'SD':480}.get(insights.quality(title),0)
            languages=' '.join(filter(None,[lang,tag]))
            quality=min(height/2160,1)*(.2 if h else .1)+min((fps or 0)/60,1)*.1
            balanced=.7*stable+quality if stable>=0 else -1
            score=(stable,height,fps or 0,-provider['priority'],bits or 0,
                   int(bool(language) and language.casefold() in languages.casefold()),balanced)
            details=[provider['name'],f'{height}p'+(' measured' if h else ' estimated') if height else 'Resolution unknown',
                     f'{fps:.1f} fps' if fps else 'FPS unknown',f'{bits/1e6:.2f} Mb/s' if bits else '',languages,
                     f'{stable:.1%} reliable · {samples}s sampled' if stable>=0 else 'Insufficient history']
            rows.append(((score[criterion],stable,height),key,title,'   ·   '.join(filter(None,details))))
    return sorted(rows,key=lambda x:x[0],reverse=True)


def recommended(rows,criterion):
    return (len(rows)>1 and rows[0][0][0]>rows[1][0][0]
            and (criterion not in (0,6) or rows[1][0][0]>=0))


def snapshot(c,keys):
    marks=','.join('?' for _ in keys)
    return {t:set(c.execute(f'select * from {t} where k in ({marks})',tuple(keys)))
            for t in ('folded_channels','version_exclusions','alternatives','matches','guide_links')}


@dataclass
class Edit:
    keys: set
    before: dict
    after: dict

    def undo(self,c):
        if snapshot(c,self.keys)!=self.after:raise ValueError('Channel settings have changed. Review them first.')
        with c:
            for t,rows in self.before.items():
                if rows==self.after[t]:continue
                c.executemany('delete from '+t+' where k=?',[(k,) for k in self.keys])
                for row in rows:
                    c.execute('insert into '+t+' values('+','.join('?' for _ in row)+')',row)


def apply(c,groups,*,exclude=(),restore=(),fallbacks=None,share=None):
    """Each group lists its preferred key first. Only explicit options edit EPG or playback."""
    keys=set(exclude)|set(restore)
    for group in groups:
        if not group or keys.intersection(group) or len(set(group))!=len(group):
            raise ValueError('Overlapping sets. Review your selection.')
        keys.update(group)
    if not keys:raise ValueError('Nothing selected.')
    before=snapshot(c,keys)
    for key in keys:
        if not set(family(c,key))<=keys:raise ValueError('Open the existing group before moving a version.')
    with c:
        c.executemany('delete from folded_channels where k=?',[(k,) for k in keys])
        c.executemany('delete from version_exclusions where k=?',[(k,) for k in keys])
        c.executemany("insert into version_exclusions values(?,'manual')",[(k,) for k in exclude])
        for group in groups:
            c.executemany('insert into folded_channels values(?,?)',[(k,group[0]) for k in group[1:]])
        if fallbacks is not None:
            root=groups[0][0]
            if root in fallbacks or len(set(fallbacks))!=len(fallbacks):raise ValueError('Check the fallback order.')
            c.execute('delete from alternatives where k=?',(root,))
            c.executemany('insert into alternatives values(?,?,?)',[(root,k,i) for i,k in enumerate(fallbacks)])
        if share:
            station,minutes=share
            if not station:raise ValueError('No guide assignment to share.')
            c.executemany('insert or replace into matches values(?,?,?)',[(k,station,minutes) for k in groups[0][1:]])
            link=c.execute('select ref,prefer,identity from guide_links where k=?',(groups[0][0],)).fetchone() or ('',1,'')
            c.executemany('insert or replace into guide_links values(?,?,?,?,1)',[(k,*link) for k in groups[0][1:]])
    return Edit(keys,before,snapshot(c,keys))
