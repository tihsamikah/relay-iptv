# SPDX-License-Identifier: GPL-3.0-or-later
"""Local playlist edits. The provider snapshots remain read-only."""
from contextlib import closing
from dataclasses import dataclass,field
import json
import re
import time
import uuid
import zlib
from gi.repository import GLib
import library

SCHEMA="""
create table if not exists placements(k text primary key,destination text not null);
create table if not exists edit_rules(id text primary key,spec text not null);
create table if not exists edit_history(seq integer primary key,description text,payload blob,done integer);
"""
TABLES={'aliases':'k','labels':'g','hidden':'g','excluded':'k','placements':'k','edit_rules':'id'}
ACTIONS=['Clean names','Find and replace','Rename','Hide','Show','Move to group','Restore original names','Restore original groups']
CODES=['clean','replace','rename','hide','show','move','reset','return']
PREFIX=re.compile(r'^\s*(?:\[[^\]]{1,24}\]|\([^)]{1,12}\)|[^|:]{1,24}[|:])\s*')
QUALITY=r'(?:SD|HD|FHD|FULL[ -]?HD|UHD|[48]K|(?:480|576|720|1080|2160)[pi]?(?:[256]0)?|(?:25|30|50|60)\s*FPS)'
CODEC=r'(?:HEVC|AVC|H[. ]?26[45]|X26[45]|AV1|MPEG[ -]?[24])'


def clean_name(text,options):
    if 'prefix' in options:text=PREFIX.sub('',text,count=1)
    parts=[part for key,part in [('quality',QUALITY),('codec',CODEC)] if key in options]
    if parts:
        suffix=r'(?:[\s|_/-]+|(?=[\[(]))[\[(]?(?:'+'|'.join(parts)+r')[\])]?\s*$'
        while True:
            stripped=re.sub(suffix,'',text,flags=re.I)
            if stripped==text:break
            text=stripped
    text=' '.join(text.split())
    if 'case' in options:
        text=' '.join(word if word.upper() in ('BBC','ITV','UK','USA','ABC','NBC','CBS','CNN','ESPN','TV','MTV','HBO','HD','UHD','FHD','SD','HEVC','NFL','NBA','TNT','FOX') else word.title() for word in text.split())
    return text


def transformer(rule):
    action=rule['action']
    find=rule['find']
    value=rule['value']
    if action=='replace':
        if not find:raise ValueError('Enter some text to find.')
        if rule['regex']:
            expr=GLib.Regex.new('(*LIMIT_MATCH=50000)(*LIMIT_DEPTH=150)'+find,0,0)
            return lambda text:expr.replace(text,-1,0,value,0)
        return lambda text:text.replace(find,value)
    if action=='clean':
        if not rule['options']:raise ValueError('Choose at least one cleanup option.')
        return lambda text:clean_name(text,rule['options'])
    if action=='rename':
        if not value.strip():raise ValueError('Enter a new name.')
        return lambda text:value
    if action=='move' and not value.strip():raise ValueError('Enter a destination group.')
    return None


def spec(action,find='',value='',regex=False,options=(),provider='',group='',term=''):
    return dict(action=action,find=find,value=value,regex=regex,options=list(options),
                provider=provider,group=group,term=term)


def validate(rule):
    if set(rule)!=set(spec('')) or rule['action'] not in CODES:raise ValueError('Unknown edit.')
    if type(rule['regex']) is not bool or not isinstance(rule['options'],list) or not set(rule['options'])<={'prefix','quality','codec','case'}:
        raise ValueError('Invalid options.')
    for field in ('find','value','group','provider','term'):
        v=rule[field]
        if not isinstance(v,str) or len(v)>512 or '\0' in v:raise ValueError('Shorten the text to 512 characters.')
    if rule['provider'] and not re.fullmatch(r'(?:xc|playlist):[a-f0-9]{64}',rule['provider']):
        raise ValueError('Invalid provider.')
    try:return transformer(rule)
    except GLib.Error as exc:raise ValueError('Check the regular expression.') from exc


@dataclass(frozen=True,slots=True)
class Item:
    key:str
    original:str
    alias:str|None=None
    source:str=''
    destination:str|None=None
    provider:str=''
    hidden:bool=False
    count:int=0

    @property
    def name(self):return self.alias or self.original
    @property
    def group(self):return self.destination or self.source


def load():
    with closing(library.db('channels')) as c:
        c.execute('attach database ? as s',(str(library.ROOT/'settings.db'),))
        provider='ch.provider' if any(r[1]=='provider' for r in c.execute('pragma table_info(ch)')) else "''"
        rows=c.execute(f"""select ch.k,ch.name,a.title,ch.g,p.destination,{provider},x.k is not null
            from ch left join s.aliases a on ch.k=a.k left join s.placements p on p.k=ch.k
            left join s.excluded x on x.k=ch.k order by ch.rowid""")
        items={}
        counts={}
        for r in rows:
            if r[0] in items:continue
            item=Item(*r)
            items[item.key]=item
            counts[item.group]=counts.get(item.group,0)+1
        labels=dict(c.execute('select * from s.labels'))
        hidden={g for g, in c.execute('select g from s.hidden')}
        groups={g:Item(g,g,labels.get(g),hidden=g in hidden,count=n) for g,n in sorted(counts.items(),key=lambda v:v[0].casefold())}
        return items,groups


def matches(item,provider,group,term):
    if provider and item.provider!=provider:return False
    if group and item.group!=group:return False
    return not term or term.casefold() in item.original.casefold() or term.casefold() in item.name.casefold()


@dataclass(frozen=True,slots=True)
class InvalidName:
    item:Item
    proposed:str
    reason:str


def name_error(name):
    if not name:return 'Empty name'
    if '\0' in name:return 'Contains a null character'
    if len(name)>4096:return f'{len(name):,} characters (limit 4,096)'
    return ''


@dataclass
class Plan:
    title:str
    changes:list
    preview:list
    errors:list=field(default_factory=list)
    unchanged:int=0
    valid:int=0

    @property
    def processed(self):return self.valid+self.unchanged+len(self.errors)


def preview(items,groups,keys,group_mode,rule,save=False):
    """Compute proposed edits and row-level validation errors before modifying user state."""
    action=rule['action']
    transform=validate(rule)
    if save and (group_mode or action not in ('clean','replace','hide','move')):
        raise ValueError('This action cannot be saved as a rule.')
    changes=[];examples=[];errors=[];unchanged=0
    moving=action in ('move','return')
    selected=(item for item in items.values() if item.group in keys) if group_mode and moving else (
        (groups if group_mode else items)[key] for key in keys)
    for item in selected:
        if moving:
            table='placements'
            before=item.destination
            after=rule['value'].strip() if action=='move' else None
            if after==item.source:after=None
            old,new=item.group,after or item.source
        elif action in ('hide','show'):
            table='hidden' if group_mode else 'excluded'
            before=True if item.hidden else None
            after=True if action=='hide' else None
            old,new=('Hidden','Shown') if before else ('Shown','Hidden')
        else:
            table='labels' if group_mode else 'aliases'
            before=item.alias
            old=item.name
            try:new=item.original if action=='reset' else transform(old).strip()
            except GLib.Error as exc:raise ValueError('Check the pattern, replacement or regex complexity.') from exc
            reason=name_error(new)
            if reason:
                errors.append(InvalidName(item,new,reason))
                continue
            after=None if new==item.original else new
        if before==after:
            unchanged+=1
            continue
        changes.append((table,item.key,before,after))
        examples.append((item.original,old,new))
    valid=len(changes)
    if save and (valid or not errors):
        changes.append(('edit_rules',f'{time.time_ns():020d}-{uuid.uuid4().hex}',None,json.dumps(rule)))
        examples.append(('Future imports','New rule',describe(rule)))
    return Plan(ACTIONS[CODES.index(action)],changes,errors+examples,errors,unchanged,valid)


def describe(rule):
    a=rule['action']
    text=ACTIONS[CODES.index(a)]
    if a=='clean':text+=' · '+', '.join(rule['options'])
    if a=='replace':text+=f" · {rule['find']} → {rule['value']}"+(' (regex)' if rule['regex'] else '')
    if a=='move':text+=' · '+rule['value']
    return text


def write(c,changes,reverse=False):
    # Check only touched fields. A later quick edit must never be overwritten by undo.
    batches={}
    for t,key,old,new in changes:
        batches.setdefault(t,[]).append((key,new,old) if reverse else (key,old,new))
    for t,rows in batches.items():
        col=TABLES[t]
        current={r[0]:r[1] if len(r)>1 else True for r in c.execute('select * from '+t)}
        if any(current.get(k)!=old for k,old,new in rows):
            raise ValueError('A later edit conflicts with this change. Refresh the editor and review it.')
        c.executemany(f'delete from {t} where {col}=?',[(k,) for k,_,_ in rows])
        if t in ('excluded','hidden'):
            c.executemany('insert into '+t+' values(?)',[(k,) for k,_,v in rows if v])
        else:
            c.executemany('insert into '+t+' values(?,?)',[(k,v) for k,_,v in rows if v is not None])


def commit(c,plan):
    if not plan.changes:raise ValueError('No changes to apply.')
    payload=zlib.compress(json.dumps(plan.changes).encode(),1)
    with c:
        c.execute('begin immediate')
        write(c,plan.changes)
        c.execute('delete from edit_history where done=0')
        c.execute('insert into edit_history(description,payload,done) values(?,?,1)',(plan.title,payload))
        c.execute('delete from edit_history where seq not in (select seq from edit_history order by seq desc limit 20)')


def history(c,undo):
    order='desc' if undo else 'asc'
    with c:
        c.execute('begin immediate')
        row=c.execute('select seq,payload from edit_history where done=? order by seq '+order+' limit 1',(int(undo),)).fetchone()
        if not row:raise ValueError('No more changes in this direction.')
        write(c,json.loads(zlib.decompress(row[1])),reverse=undo)
        c.execute('update edit_history set done=1-done where seq=?',(row[0],))


def apply_rules(c):
    """Run saved edits only for new stream IDs reported by a channel refresh."""
    rules=[json.loads(s) for s, in c.execute('select spec from edit_rules order by id')]
    if not rules:return 0
    compiled=[(r,validate(r)) for r in rules]
    changes=[]
    with closing(library.db('channels')) as source:
        source.execute('attach database ? as s',(str(library.ROOT/'settings.db'),))
        rows=source.execute("""select ch.k,ch.name,ch.g,ch.provider,a.title,p.destination,x.k
            from changes d join ch on ch.k=d.k left join s.aliases a on a.k=ch.k
            left join s.placements p on p.k=ch.k left join s.excluded x on x.k=ch.k
            where d.kind='Added' group by ch.k""")
        for key,name,group,provider,alias,placement,hidden in rows:
            item=Item(key,name,source=group,provider=provider)
            title,destination,hide=name,None,False
            for rule,fn in compiled:
                if not matches(item,rule['provider'],rule['group'],rule['term']):continue
                if fn and not alias:
                    candidate=fn(title).strip()
                    if not name_error(candidate):title=candidate
                elif rule['action']=='move' and not placement:destination=rule['value'].strip()
                elif rule['action']=='hide':hide=True
            if title!=name:changes.append(('aliases',key,None,title))
            if destination and destination!=group:changes.append(('placements',key,None,destination))
            if hide and not hidden:changes.append(('excluded',key,None,True))
    if changes:commit(c,Plan('Refresh rules',changes,[]))
    return len(changes)
