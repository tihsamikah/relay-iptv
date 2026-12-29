"""Programme details, reminders, per-channel matching and recovery."""
import contextlib
import time
import subprocess
from gi.repository import Gtk,GLib
import insights
from library import db,ROOT,by_key,query
from widgets import add,box,label,button,scroll,background,later,style


def clock(t):
    return time.strftime('%a %d %b  %H:%M',time.localtime(t))


def clear(panel):
    while w:=panel.get_first_child():panel.remove(w)


def multiline(text):
    w=Gtk.Label(label=text,wrap=True,xalign=0,max_width_chars=62,selectable=True)
    return w


class Station:
    def announce(self,title,body):
        self.notice.set_text(body)
        try:
            subprocess.Popen(['notify-send','-a','Relay IPTV','-t','6500','--',title,body],
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError:pass

    def remind(self):
        now=int(time.time())
        due=self.state.execute('select station,start,title from reminders where start<=?',(now+60,)).fetchall()
        for station,start,title in due:
            if start>now-120:self.announce('Programme reminder',f'{clock(start)}  ·  {title}  ·  {station}')
        if due:
            with self.state:self.state.execute('delete from reminders where start<=?',(now+60,))
        return True

    def show_programme(self,station,show):
        title,start,end,description,category,art=show
        d,p=self.dialog('Programme details',510)
        add(p,multiline(title),label(clock(start)+' – '+time.strftime('%H:%M',time.localtime(end)),'live'),
            label(station+'   ·   '+category,'muted',True))
        if art and self.prefs['logos']:p.append(self.logos.image(art,title,140))
        details=scroll(multiline(description or 'No description supplied.'))
        details.set_min_content_height(145);p.append(details)
        if start>time.time():
            key=(station,start,title)
            def redraw():
                saved=self.state.execute('select 1 from reminders where station=? and start=? and title=?',key).fetchone()
                reminder.set_label('Cancel reminder' if saved else 'Remind me one minute before')
                return saved
            def toggle():
                with self.state:
                    self.state.execute('delete from reminders where station=? and start=? and title=?' if redraw()
                                       else 'insert into reminders values(?,?,?)',key)
                redraw()
            reminder=button('',toggle,'primary')
            redraw();add(p,reminder,label('Keep Relay open to receive KDE notifications.','muted'))
        p.append(button('Close',d.close));d.present()

    def programme_search(self):
        d,p=self.dialog('Search the guide',610,570)
        field=Gtk.SearchEntry(placeholder_text='Search titles across all guide stations')
        results=box(True,4)
        status=label('','muted',True)
        generation=0
        def render(seq,rows):
            if seq!=generation:return
            clear(results)
            status.set_text(f'{len(rows)} results   ·   First 100 upcoming listings in guide time' if rows else 'No matching programmes. Try refreshing the guide.')
            for station,*show in rows:
                b=button('',lambda s=station,x=show:self.show_programme(s,x),'flat')
                b.set_child(add(box(True,3),label(show[0],'channel',True),label(clock(show[1])+'   ·   '+station+'   '+show[4],'muted',True)))
                results.append(b)
        def search(*_):
            nonlocal generation
            generation+=1;seq=generation;word=field.get_text()
            status.set_text('Searching…')
            def run():
                rows=[]
                if (ROOT/'guide.db').exists():
                    with contextlib.closing(db('guide')) as c:rows=insights.find_programmes(c,word,int(time.time()))
                later(render,seq,rows)
            background(run)
        field.connect('search-changed',search)
        add(p,field,status,scroll(results));search();d.present()

    def listings(self,row):
        key,name,_,orig,*_=row
        d,p=self.dialog('Channel guide',560,565)
        station,shift=insights.remap(self.state,key,orig)
        selected=Gtk.Entry(text=station,placeholder_text='XMLTV station ID',hexpand=True)
        offset=Gtk.SpinButton.new_with_range(-1440,1440,1);offset.set_value(shift//60)
        find=Gtk.SearchEntry(placeholder_text='Find a station by name or ID')
        results=box(True,3);hint=label('','muted',True)
        def refresh(*_):
            clear(results)
            if not (ROOT/'guide.db').exists():hint.set_text('Add an XMLTV source to enable listings.');return
            with contextlib.closing(db('guide')) as c:
                term=find.get_text().strip().casefold()
                if term:
                    c.create_function('folded',1,str.casefold)
                    has=c.execute("select 1 from sqlite_master where name='stations'").fetchone()
                    sql='select id,name from stations' if has else 'select distinct id,id as name from epg'
                    rows=c.execute(sql+" where instr(folded(id),?) or instr(folded(name),?) limit 80",(term,term))
                    hint.set_text('Choose a matching station, then save.')
                    def pick(st):
                        selected.set_text(st);find.set_text('');refresh()
                    for sid,display in rows:
                        b=button('',lambda st=sid:pick(st),'flat')
                        b.set_child(label(display+'   ·   '+sid,'',True));results.append(b)
                    return
                sid=selected.get_text().strip() or orig
                now=int(time.time())
                entries=insights.guide_rows(c,sid,now,now+86400,offset.get_value_as_int()*60) if sid else []
                hint.set_text('Now and next   ·   Select a listing for details' if entries else 'No listings. Search for a station above or refresh XMLTV.')
                for show in entries:
                    b=button('',lambda x=show:self.show_programme(sid,x),'flat')
                    b.set_child(label(clock(show[1])+'   '+show[0],'',True));results.append(b)
        def save():
            sid=selected.get_text().strip() or orig
            minutes=offset.get_value_as_int()
            with self.state:
                self.state.execute('delete from matches where k=?',(key,))
                if sid and (sid!=orig or minutes):self.state.execute('insert into matches values(?,?,?)',(key,sid,minutes))
            self.next_guide=0;self.update(self.page,True);d.close()
        def reset():
            selected.set_text(orig);offset.set_value(0);find.set_text('');refresh()
        add(p,label(name,'live',True),find,add(box(False,8),selected,label('Shift (min)','muted'),offset),
            hint,scroll(results),add(box(False,8),button('Provider default',reset),label('','',True),button('Cancel',d.close),button('Save match',save,'primary')))
        find.connect('search-changed',refresh);offset.connect('value-changed',refresh);selected.connect('activate',refresh)
        refresh();d.present()

    def record_playback(self,event,rate=0):
        if not self.playing or getattr(self,"resolving",False):return False
        key=self.playing[0]
        if self.prefs['measure']:
            insights.sample(self.state,key,int(event=='playing'),int(event=='stalled'),int(event=='failure'),rate)
        if event!='failure':return False
        self.event('Stream interrupted')
        self.breaks=[t for t in self.breaks if time.monotonic()-t<300]+[time.monotonic()]
        if len(self.breaks)<self.prefs['threshold'] or not self.prefs['failover']:return False
        for (alt,) in self.state.execute('select alt from alternatives where k=? order by priority',(self.primary,)):
            if alt in self.tried:continue
            candidate=by_key(alt)
            if not candidate:continue
            self.tried.add(alt);self.breaks=[]
            self.announce('Switching stream','Trying alternative  ·  '+candidate[1])
            self.play(candidate,fallback=True)
            return True
        return False

    def health_text(self,k):
        return insights.describe(self.state.execute('select good,stalled,failures,bits,samples from health where k=?',(k,)).fetchone())

    def health_dialog(self):
        if not self.loaded:return
        d,p=self.dialog('Channel health',640,525)
        add(p,label('Playback samples only   ·   Paused time and initial buffering are excluded.','muted'),
            label('Interruptions count disconnects or freezes that reach the timeout.','muted'))
        items=box(True,4);p.append(scroll(items))
        def draw(page=0):
            clear(items)
            records=self.state.execute('select * from health order by good+stalled desc limit 51 offset ?',(page*50,)).fetchall()
            if not records:items.append(label('No measurements yet. Watch a channel to start.','muted'))
            if page:items.append(button('Previous',lambda:draw(page-1)))
            with contextlib.closing(db('channels')) as c:
                for k,*metrics in records[:50]:
                    row=c.execute('select name from ch where k=? limit 1',(k,)).fetchone()
                    if not row:continue
                    b=button('',lambda key=k:self.alternatives(by_key(key)),'flat')
                    b.set_child(add(box(True,2),label(row[0],'channel',True),label(insights.describe(metrics),'muted',True)))
                    items.append(b)
            if len(records)>50:items.append(button('More',lambda:draw(page+1)))
        draw();d.present()

    def alternatives(self,row):
        if not row:return
        key,name=row[:2]
        d,p=self.dialog('Alternative streams',610,600)
        chosen=[r[0] for r in self.state.execute('select alt from alternatives where k=? order by priority',(key,))]
        field=Gtk.SearchEntry(placeholder_text='Search all channels to add an alternative')
        current=box(True,3);results=box(True,4)
        def change(k,move=None):
            if k not in chosen:chosen.append(k)
            elif move is None:chosen.remove(k)
            else:
                i=chosen.index(k);chosen.remove(k);chosen.insert(max(0,i+move),k)
            draw()
        def draw(*_):
            clear(current);clear(results)
            for i,k in enumerate(chosen):
                r=by_key(k)
                title=label(f'{i+1}.  '+(r[1] if r else 'Unavailable'),'',True)
                current.append(add(box(False,4),title,button('↑',lambda a=k:change(a,-1),'flat'),
                                   button('↓',lambda a=k:change(a,1),'flat'),button('Remove',lambda a=k:change(a),'flat')))
            word=field.get_text().strip()
            if word:matches=[r[:3] for r in query('Saved',None,word,0,lambda:True)[0]]
            else:
                with contextlib.closing(db('channels')) as c:matches=insights.suggestions(c,key)
            if not word:
                def rank(r):
                    measurement=self.state.execute('select good,stalled,failures from health where k=?',(r[0],)).fetchone()
                    if not measurement or sum(measurement[:2])<60:return (1,0)
                    good,stalled,failures=measurement
                    return (0,-good/(good+stalled+failures))
                matches.sort(key=rank)
            for k,n,g in matches:
                if k==key or k in chosen:continue
                b=button('',lambda a=k:change(a),'flat')
                b.set_child(add(box(True,2),label('+   '+n+'   ·   '+g,'channel',True),label(self.health_text(k),'muted',True)))
                results.append(b)
            if not results.get_first_child():results.append(label('No more suggestions. Search by channel name.','muted'))
        def save():
            with self.state:
                self.state.execute('delete from alternatives where k=?',(key,))
                self.state.executemany('insert into alternatives values(?,?,?)',[(key,k,i) for i,k in enumerate(chosen)])
            d.close()
        add(p,label(name,'live',True),label(self.health_text(key),'muted',True),
            label('PRIORITY   /   ONLY SAVED ALTERNATIVES CAN PLAY','cap'))
        section=scroll(current);section.set_min_content_height(98)
        add(p,section,field,label('Suggested matches   ·   Click to add','muted'),scroll(results),
            add(box(False,8),label('Adjust failure thresholds in Settings.','muted',True),button('Cancel',d.close),button('Save order',save,'primary')))
        field.connect('search-changed',draw);draw();d.present()
