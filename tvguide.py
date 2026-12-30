# SPDX-License-Identifier: GPL-3.0-or-later
"""Full-window schedule and explicit station assignments."""
from contextlib import closing
import time
from gi.repository import Gtk,GLib
from widgets import box,add,button,label,scroll,style,timeline,background,later
from station import clear,multiline,clock
from library import ROOT,db,query,SIZE,by_key
from versions import family
import insights
import epg


def choice(names,n=0):
    w=Gtk.DropDown.new_from_strings(names)
    w.set_selected(n)
    return w


def spin(low,high,step,value):
    w=Gtk.SpinButton.new_with_range(low,high,step)
    w.set_value(value)
    return w


def indicators(app,key,sid):
    reminders={(start,title) for start,title in app.state.execute('select start,title from reminders where station=?',(sid,))}
    jobs=[j for j in app.jobs if j['key']==key]
    def badges(title,a,b):
        rec=any(j['start']<b and j['end']>a and j['title']==title for j in jobs)
        return ('● REC  ' if rec else '')+('◷  ' if (a,title) in reminders else '')
    return badges


class Guide:
    def full_guide(self):
        Schedule(self)

    def listings(self,row,after=None,suggest=None):
        key,name,g,orig,*_=row
        d,p=self.dialog('Assign EPG',780,690)
        sid,shift=insights.remap(self.state,key,orig)
        link=self.state.execute('select ref,prefer from guide_links where k=?',(key,)).fetchone()
        refs=[''];names=['Automatic priority']
        for f in sorted(self.feeds,key=lambda f:f['priority']):
            if f['kind']=='guide' and f['enabled']:
                refs.append(f['ref']);names.append(f['name'])
        ref,prefer=link or ('',int(sid!=orig or bool(shift)))
        if suggest:sid,ref,shift,prefer=suggest
        if ref not in refs:refs.append(ref);names.append('Unavailable guide')
        source=choice(names,refs.index(ref))
        station=Gtk.Entry(text=sid,placeholder_text='XMLTV station ID',hexpand=True)
        offset=spin(-1440,1440,1,shift//60)
        priority=choice(['Fill gaps only','Prefer assignment'],prefer)
        find=Gtk.SearchEntry(placeholder_text='Search all guides by station name or ID',hexpand=True)
        hint=label('','muted',True);results=box(True,4)
        others=[k for k in family(self.state,key) if k!=key]
        share=Gtk.CheckButton(label=f'Share with {len(others)} confirmed versions after checking region and +1 times')
        share.set_visible(bool(others))
        def refresh(*_):
            clear(results)
            if not (ROOT/'guide.db').exists():hint.set_text('Add XMLTV in Providers to preview programmes.');return
            term=find.get_text().strip().casefold()
            with closing(db('guide')) as c:
                if term:
                    c.create_function('folded',1,str.casefold)
                    sql='select ref,id,name from origins' if epg.modern(c) else "select '',id,name from stations"
                    def pick(r,s):
                        source.set_selected(refs.index(r) if r in refs else 0)
                        station.set_text(s);find.set_text('');refresh()
                    for r,s,n in c.execute(sql+' where instr(folded(id),?) or instr(folded(name),?) order by folded(name)<>? limit 100',(term,term,term)):
                        b=button('',lambda r=r,s=s:pick(r,s),'flat')
                        b.set_child(label(f'{n}    ·    {s}    /    '+names[refs.index(r) if r in refs else 0],'',True))
                        results.append(b)
                    hint.set_text('Choose a station to preview it.' if results.get_first_child() else 'No station matches this search.')
                    return
                s=station.get_text().strip()
                now=int(time.time())
                entries=epg.source_rows(c,refs[source.get_selected()],s,now,now+86400,offset.get_value_as_int()*60)
                hint.set_text('Selected schedule  ·  next 24 hours in local time' if entries else 'No programmes in the next 24 hours. Try another station or guide.')
                for show in entries:
                    b=button('',lambda x=show:self.show_programme(s,x,row),'flat')
                    b.set_child(label(clock(show[1])+' – '+time.strftime('%H:%M',time.localtime(show[2]))+'    '+show[0],'',True))
                    results.append(b)
        def save(reset=False):
            s=station.get_text().strip()
            if not reset and (not s or find.get_text().strip()):
                hint.set_text('Select a station or enter an ID first.');return
            if not reset and refs[source.get_selected()] and not any(f['ref']==refs[source.get_selected()] and f['kind']=='guide' and f['enabled'] for f in self.feeds):
                hint.set_text('Choose an enabled source before saving.');return
            with self.state:
                for k in [key]+(others if share.get_active() and not reset else []):
                    target=row if k==key else by_key(k)
                    if not target:continue
                    epg.assign(self.state,k,'' if reset else s,offset.get_value_as_int(),refs[source.get_selected()],
                               priority.get_selected(),epg.identity(target[1],target[3]),k!=key)
            self.next_guide=self.series_due=0;self.update(self.page,True);d.close()
            if after:after()
        add(p,label(name+'    /    '+g,'live',True),find,add(box(False,8),source,station,button('Preview',refresh)),
            add(box(False,8),priority,label('Correction in minutes','muted',True),offset),share,hint,scroll(results),
            add(box(False,8),button('Reset to provider',lambda:save(True)),label('','',True),button('Cancel',d.close),button('Save assignment',save,'primary')))
        for w,signal in ((source,'notify::selected'),(find,'search-changed'),(station,'activate'),(offset,'value-changed')):
            w.connect(signal,refresh)
        refresh();d.present()


class Schedule:
    def __init__(self,app):
        self.app=app
        self.window,p=app.dialog('TV guide',1220,770)
        self.rev=0;self.page=0;self.anchor=None;self.closed=False
        self.mode=choice(['Current list','All channels','Favourites','What’s on now · Favourites'])
        self.search=Gtk.SearchEntry(placeholder_text='Search channels',hexpand=True)
        self.width=spin(140,440,10,app.read('epg_width',240))
        self.height=spin(54,130,4,app.read('epg_height',70))
        self.zoom=choice(['1 hour','2 hours','4 hours','8 hours'],app.read('epg_zoom',1))
        self.date=button('',self.jump)
        self.axis=box();self.axis.set_margin_end(28)
        self.rows=box(True,2);self.view=scroll(self.rows)
        self.status=label('','muted',True)
        self.prev=button('‹',lambda:self.load(self.page-1))
        self.next=button('›',lambda:self.load(self.page+1))
        self.nav=add(box(False,6),button('−1 day',lambda:self.move(-86400)),button('‹ 1 h',lambda:self.move(-3600)),
                     self.date,button('Now',lambda:self.move(0),'primary'),button('1 h ›',lambda:self.move(3600)),
                     button('+1 day',lambda:self.move(86400)),self.zoom)
        add(p,add(box(False,8),self.mode,self.search,button('Find programme',app.programme_search),
                  button('Coverage',app.guide_health),button('Close',self.window.close)),self.nav,
            add(box(False,8),label('Channel width','muted'),self.width,label('Row height','muted'),self.height,
                label('● REC  Recording      ◷  Reminder','muted',True)),self.axis,self.view,
            add(box(False,8),self.status,self.prev,self.next))
        self.mode.connect('notify::selected',lambda *_:self.load(0))
        self.search.connect('search-changed',lambda *_:self.load(0))
        for w,s in [(self.width,'value-changed'),(self.height,'value-changed'),(self.zoom,'notify::selected')]:
            w.connect(s,lambda *_:self.load(self.page,True))
        self.window.connect('close-request',self.close)
        self.window.connect('notify::is-active',lambda *_:self.load(self.page,True) if self.window.is_active() else None)
        self.timer=GLib.timeout_add_seconds(30,self.tick)
        self.window.present();self.load(0)

    def close(self,*_):
        self.closed=True;GLib.source_remove(self.timer)
        for k,v in [('epg_width',self.width.get_value_as_int()),('epg_height',self.height.get_value_as_int()),('epg_zoom',self.zoom.get_selected())]:
            self.app.write(k,v)
        return False

    def tick(self):
        if self.window.is_active():self.load(self.page,True)
        return not self.closed

    def move(self,seconds):
        self.anchor=self.start+seconds if seconds else None
        self.load(self.page,True)

    def jump(self):
        d,p=self.app.dialog('Go to date and time',360)
        cal=Gtk.Calendar()
        cal.select_day(GLib.DateTime.new_from_unix_local(self.start))
        t=time.localtime(self.start)
        hour=spin(0,23,1,t.tm_hour);minute=spin(0,59,1,t.tm_min)
        def go():
            date=cal.get_date()
            self.anchor=int(time.mktime((date.get_year(),date.get_month(),date.get_day_of_month(),hour.get_value_as_int(),minute.get_value_as_int(),0,0,0,-1)))
            d.close();self.load(self.page,True)
        add(p,cal,add(box(False,8),hour,label(':'),minute,button('Go',go,'primary')));d.present()

    def load(self,page,keep=False):
        if self.closed:return
        self.rev+=1;rev=self.rev
        index=self.mode.get_selected()
        mode,group=[(self.app.mode,self.app.group),('All channels',None),('Favourites',None),('Favourites',None)][index]
        now=index==3
        term=self.search.get_text().strip() or (self.app.search.get_text() if not index else '')
        span=3600*(2**self.zoom.get_selected())
        unit=span//4
        start=self.start=self.anchor or int(time.time()//unit)*unit
        self.date.set_label(clock(start))
        self.nav.set_visible(not now)
        def work():
            try:result=query(mode,group,term,page,lambda:rev==self.rev,None if now else start,span)
            except Exception:
                if rev==self.rev:later(self.status.set_text,'Could not read schedules. Refresh the guide.')
                return
            later(self.draw,rev,start,span,now,keep,*result)
        background(work)

    def draw(self,rev,start,span,now,keep,rows,total,page,shows):
        if rev!=self.rev or self.closed:return
        self.page=page
        clear(self.rows);clear(self.axis)
        width=self.width.get_value_as_int()
        def fixed(w):
            w.set_size_request(width,-1);w.set_hexpand(False);return w
        add(self.axis,fixed(label('  CHANNEL','cap',True)),label('ON NOW','cap',True) if now else timeline(start,span=span,light=self.app.prefs['theme']==2))
        for row in rows:
            key,name,g,orig,*_=row
            sid,_=insights.remap(self.app.state,key,orig)
            channel=fixed(button('',lambda r=row:self.watch(r),'flat'))
            channel.set_child(add(box(True,3),label(name,'channel',True),label(g,'muted',True)))
            channel.get_child().get_first_child().set_max_width_chars(1)
            channel.get_child().get_last_child().set_max_width_chars(1)
            channel.set_tooltip_text(name+' · Play channel')
            entries=shows.get(key,[])
            def detail(entry,r=row,s=sid):
                if entry:self.app.show_programme(s,entry,r)
                else:self.app.listings(r)
            marks=indicators(self.app,key,sid)
            if now:
                cell=button('',lambda e=entries[:6],fn=detail:fn(e),'flat')
                cell.set_hexpand(True)
                if entries:
                    title,a,b=entries[:3]
                    cell.set_child(add(box(True,3),label(marks(title,a,b)+title,'channel',True),
                        label(f'{clock(a)}   ·   {max(1,int((b-time.time())/60))} min left   ·   '+entries[4],'live',True)))
                else:cell.set_child(label('No current listing  ·  Assign EPG','muted',True))
            else:
                cell=timeline(start,entries,span,detail,self.app.starred,lambda show,r=row,s=sid:self.app.schedule_show(s,show,r),marks,light=self.app.prefs['theme']==2)
            line=style(add(box(),channel,cell),'epg-line')
            line.set_size_request(-1,self.height.get_value_as_int());self.rows.append(line)
        if not rows:self.rows.append(multiline('No matching favourites. Star channels in the library first.' if now else 'No channels in this view. Try another list or clear the search.'))
        self.status.set_text(f'{total:,} channels   ·   Page {page+1} of {max(1,(total+SIZE-1)//SIZE)}    ·    Select a programme for details or an empty slot to assign EPG.')
        self.prev.set_sensitive(page>0);self.next.set_sensitive((page+1)*SIZE<total)
        if not keep:self.view.get_vadjustment().set_value(0)

    def watch(self,row):
        self.window.close();self.app.play(row)
