"""Offline guide coverage and approval-only consolidation."""
from contextlib import closing
import time
from gi.repository import Gtk
from widgets import label,button,scroll,box,add,background,later,style
from library import ROOT,db,by_key
from station import clear,multiline
import insights

CRITERIA=['Reliability','Resolution','Frame rate','Provider priority','Bitrate','Language']


def coverage(now):
    if not (ROOT/'channels.db').exists():return 0,[]
    with closing(db('settings')) as state:
        overrides={k:(station,minutes*60) for k,station,minutes in state.execute('select * from matches')}
    stations={};names={}
    if (ROOT/'guide.db').exists():
        with closing(db('guide')) as guide:
            stations=dict(guide.execute('select id,max(stop) from epg group by id'))
            for sid,title in guide.execute('select id,name from stations'):
                if stations.get(sid,0)<=now:continue
                for stem in {insights.stem(title),insights.stem(sid)}:
                    if stem:names.setdefault(stem,set()).add(sid)
    missing=[];total=0
    with closing(db('channels')) as channels:
        for key,title,orig in channels.execute('select k,name,id from ch order by name collate nocase'):
            total+=1
            station,offset=overrides.get(key,('',0))
            if stations.get(station or orig,0)+offset>now:continue
            options=names.get(insights.stem(title),set())
            suggestion=next(iter(options)) if len(options)==1 and not station else ''
            missing.append((key,title,suggestion,offset//60))
    return total,missing


def versions_for(stem,feeds,criterion,language):
    rows=[]
    with closing(db('channels')) as c:
        c.execute('attach database ? as s',(str(ROOT/'settings.db'),))
        sql='''select distinct ch.k,ch.name,ch.provider,ch.language,v.height,v.fps,v.rate,v.lang,
               h.good,h.stalled,h.failures from ch left join s.seen_video v on v.k=ch.k
               left join s.health h on h.k=ch.k where variant=?'''
        for key,title,ref,tag,h,fps,bits,lang,good,stalled,failed in c.execute(sql,(stem,)):
            provider=feeds.get(ref,{'name':'Unknown','priority':999})
            samples=(good or 0)+(stalled or 0)
            stable=good/(samples+failed) if samples>=60 else -1
            height=h or {'UHD':2160,'FHD':1080,'HD':720,'SD':480}.get(insights.quality(title),0)
            languages=' '.join(filter(None,[lang,tag]))
            score=(stable,height,fps or 0,-provider['priority'],bits or 0,
                   int(bool(language) and language.casefold() in languages.casefold()))
            details=[provider['name'],f'{height}p'+('' if h else ' estimated') if height else '',
                     f'{fps:.1f} fps' if fps else '',f'{bits/1e6:.2f} Mb/s' if bits else '',languages,
                     f'{stable:.1%} reliable' if stable>=0 else 'Insufficient history']
            rows.append(((score[criterion],stable,height),key,title,'   ·   '.join(filter(None,details))))
    return sorted(rows,key=lambda x:x[0],reverse=True)


class Review:
    def guide_health(self):
        d,p=self.dialog('Guide coverage',720,620)
        count=label('Comparing listings…','channel',True)
        bar=Gtk.ProgressBar();items=box(True,6)
        mode=Gtk.DropDown.new_from_strings(['Missing listings','Suggested matches'])
        field=Gtk.SearchEntry(placeholder_text='Find a channel',hexpand=True)
        selected={};missing=[];checks=[]
        apply=button('Apply selected',lambda:commit(),'primary')
        def commit():
            if not selected:return
            with self.state:self.state.executemany('insert or replace into matches values(?,?,?)',[(k,*v) for k,v in selected.items()])
            self.next_guide=0;self.update(self.page,True);scan()
        def draw(*_,page=0):
            clear(items);checks.clear()
            term=field.get_text().casefold()
            rows=[r for r in missing if term in r[1].casefold() and (not mode.get_selected() or r[2])]
            if page:items.append(button('Previous',lambda:draw(page=page-1)))
            for k,title,sid,offset in rows[page*50:page*50+50]:
                line=add(box(False,8),label(title,'channel',True))
                if sid:
                    def mark(w,key=k,station=sid,mins=offset):
                        if w.get_active():selected[key]=(station,mins)
                        else:selected.pop(key,None)
                        apply.set_label(f'Apply selected ({len(selected)})')
                    check=Gtk.CheckButton(active=k in selected)
                    check.connect('toggled',mark);checks.append(check)
                    add(line,label(sid,'live',True),check)
                def manual(key=k):
                    row=by_key(key)
                    if row:self.listings(row)
                line.append(button('Match…',manual));items.append(line)
            if (page+1)*50<len(rows):items.append(button('More',lambda:draw(page=page+1)))
            if not rows:items.append(label('No channels in this view.','muted'))
        def ready(total,rows):
            missing[:]=rows;selected.clear()
            ratio=(total-len(rows))/total if total else 0
            count.set_text(f'{total-len(rows):,} of {total:,} covered   ·   {ratio:.1%}   ·   {len(rows):,} missing')
            bar.set_fraction(ratio);apply.set_label('Apply selected');draw()
        def scan():
            def run():
                try:later(ready,*coverage(time.time()))
                except Exception:later(count.set_text,'Refresh your playlist and guide to calculate coverage.')
            background(run)
        add(p,count,bar,multiline('Checks current or future listings for enabled channels. Suggestions require a unique name match.'),
            add(box(False,6),field,mode),scroll(items),add(box(False,8),button('Recheck',scan),
            button('Select page',lambda:[w.set_active(True) for w in checks]),apply))
        field.connect('search-changed',draw);mode.connect('notify::selected',draw)
        scan();d.present()

    def versions(self):
        d,p=self.dialog('Channel versions',740,625)
        field=Gtk.SearchEntry(placeholder_text='Find related channels',hexpand=True)
        sort=Gtk.DropDown.new_from_strings(CRITERIA);sort.set_selected(self.prefs['rank_by'])
        lang=Gtk.Entry(text=self.read('rank_language',''),placeholder_text='Language',width_chars=9)
        items=box(True,6);status=label('','muted',True)
        def details(stem):
            rows=versions_for(stem,self.playlists,sort.get_selected(),lang.get_text().strip())
            clear(items)
            items.append(button('‹  All sets',draw))
            folded=dict(self.state.execute('select * from folded_channels'))
            def save(preferred=None):
                with self.state:
                    for _,key,*_ in rows:
                        self.state.execute('delete from folded_channels where k=?',(key,))
                        if preferred and key!=preferred:
                            self.state.execute('insert into folded_channels values(?,?)',(key,preferred))
                self.update(self.page,True);details(stem)
            for idx,(score,key,title,detail) in enumerate(rows):
                tag='Preferred' if key in folded.values() else 'Grouped' if key in folded else ''
                if idx==0 and len(rows)>1 and score[0]>rows[1][0][0] and (sort.get_selected()!=0 or rows[1][0][0]>=0):tag+='  ·  Suggested'
                card=add(box(True,4),label(title,'channel',True),label(detail,'muted',True),label(tag.strip(' ·'),'live'))
                line=add(box(False,6),card,button('Prefer',lambda k=key:save(k)),button('Failover…',lambda k=key:self.alternatives(by_key(k))))
                items.append(style(line,'recordcard'))
            items.append(button('Show all versions separately',save))
            status.set_text('Prefer groups the other versions in combined browsing. Failover requires separate approval.')
        def draw(*_,page=0):
            clear(items)
            if not info_exists():status.set_text('Import a playlist first.');return
            with closing(db('channels')) as c:
                if not any(x[1]=='variant' for x in c.execute('pragma table_info(ch)')):
                    status.set_text('Wait for the source index to finish.');return
                rows=c.execute("""select variant,count(distinct k) from ch where variant!='' and instr(variant,?)
                               group by variant having count(distinct k)>1 order by variant limit 51 offset ?""",
                               (insights.stem(field.get_text()),page*50)).fetchall()
            status.set_text('Choose a set to review all versions. No automatic switches.' if rows else 'No matching versions.')
            if page:items.append(button('Previous',lambda:draw(page=page-1)))
            for stem,n in rows[:50]:
                b=button('',lambda s=stem:details(s),'flat')
                b.set_child(add(box(False,8),label(stem,'channel',True),label(f'{n} versions   ›','muted')))
                items.append(b)
            if len(rows)>50:items.append(button('More',lambda:draw(page=page+1)))
        def save_order(*_):
            self.prefs['rank_by']=sort.get_selected();self.write('rank_language',lang.get_text().strip());draw()
        def info_exists():return (ROOT/'channels.db').exists()
        add(p,add(box(False,8),field,sort,lang),status,scroll(items))
        field.connect('search-changed',draw);sort.connect('notify::selected',save_order);lang.connect('changed',save_order)
        draw();d.present()
