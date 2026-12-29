import json
from widgets import *

defaults=dict(recover=True,stall=15,buffer=10,hours=24,hardware=True,logos=True,
              remember=True,autoplay=False,volume=75,muted=False,sidebar_width=240,failover=True,threshold=2,measure=True,interval=30,
              logo_size=36,row_height=52,font=14,confirm_hide=False)

class Preferences:
    def read(self,key,default=None):
        r=self.state.execute('select value from prefs where key=?',(key,)).fetchone()
        return json.loads(r[0]) if r else default
    def write(self,key,value):
        self.state.execute('insert or replace into prefs values(?,?)',(key,json.dumps(value)))
        self.state.commit()
    def dialog(self,title,width=490,height=0):
        d=Gtk.Window(application=self,title=title,transient_for=self.get_active_window() or self.win,modal=True,default_width=width)
        b=box(True,10,20)
        if height:d.set_default_size(width,height)
        d.set_child(b)
        b.append(label(title,'title'))
        return d,b
    def options(self):
        d,panel=self.dialog('Settings')
        panel.set_spacing(6)
        fields={}
        def option(key,title,limits=None):
            if limits:
                w=Gtk.SpinButton.new_with_range(*limits);w.set_value(self.prefs[key])
            else:w=Gtk.Switch(active=self.prefs[key],valign=Gtk.Align.CENTER)
            fields[key]=w
            panel.append(add(box(False,10),label(title,'',True),w))
        panel.append(button('Providers   ·   Connections and limits',self.providers))
        def extra():
            child,p=self.dialog('Playback and appearance',515)
            def change(key,title,limits=None):
                if limits:
                    w=Gtk.SpinButton.new_with_range(*limits);w.set_value(self.prefs[key])
                else:w=Gtk.Switch(active=self.prefs[key],valign=Gtk.Align.CENTER)
                extra_fields[key]=w
                p.append(add(box(False,10),label(title,'',True),w))
            extra_fields={}
            change('failover','Use approved alternatives after interruptions')
            change('threshold','Interruptions in five minutes before switching',(1,4,1))
            change('measure','Record local channel health')
            change('confirm_hide','Ask before hiding individual items')
            layouts=Gtk.DropDown.new_from_strings(['Custom','Compact','Standard','Comfortable'])
            p.append(add(box(False,8),label('Layout preset','',True),layouts))
            change('font','Text size (px)',(11,20,1))
            change('logo_size','Logo size (px)',(18,64,2))
            change('row_height','Minimum row height (px)',(36,100,2))
            def preset(*_):
                index=layouts.get_selected()
                if index:
                    for k,v in zip(('font','logo_size','row_height'),[(12,22,38),(14,36,52),(17,48,72)][index-1]):
                        extra_fields[k].set_value(v)
            layouts.connect('notify::selected',preset)
            def apply():
                for key,w in extra_fields.items():
                    self.prefs[key]=w.get_active() if isinstance(w,Gtk.Switch) else w.get_value_as_int()
                self.write('options',self.prefs);self.appearance();self.update(self.page,True);child.close()
            add(p,button('Apply',apply,'primary'));child.present()
        panel.append(button('Failover, health & appearance',extra))
        panel.append(label('PLAYBACK','cap'))
        option('hardware','Hardware decoding')
        option('recover','Reconnect after a freeze or disconnect')
        option('stall','Freeze timeout in seconds',(5,90,1))
        option('buffer','Initial buffer in seconds',(1,60,1))
        panel.append(label('LIBRARY','cap'))
        option('hours','Xtream refresh interval in hours (0 disables)',(0,168,1))
        option('logos','Download and cache channel logos')
        option('remember','Restore browsing position and last channel')
        option('autoplay','Play last channel automatically on launch')
        fields['remember'].bind_property('active',fields['autoplay'],'sensitive',2)
        def save():
            for key,w in fields.items():
                self.prefs[key]=w.get_active() if isinstance(w,Gtk.Switch) else w.get_value_as_int()
            if not self.prefs['remember']:self.write('session',{})
            self.write('options',self.prefs)
            self.player.set('hwdec','auto-safe' if self.prefs['hardware'] else 'no')
            self.player.set('cache-pause-wait',self.prefs['buffer'])
            self.update(self.page,True);d.close();self.schedule()
        add(panel,label('Refresh runs while Relay is open and catches up on launch.','muted'),
            label('Relay IPTV  0.5   ·   FFmpeg + libmpv','muted'),
            add(box(False,8),label('','',True),button('Cancel',d.close),button('Save changes',save,'primary')))
        d.present()
    def manage(self,row=None):
        d,panel=self.dialog('Add to group' if row else 'Manage groups',520,570)
        if row:panel.append(label(row[1],'live',True))
        else:panel.append(label('Hidden groups leave All channels. Favourites and saved lists stay accessible.','muted'))
        hidden=set(self.hidden)
        names=set(self.names)
        chosen={v[0] for v in self.state.execute('select name from members where k=?',(row[0],))} if row else set()
        entry=Gtk.Entry(placeholder_text='New custom group',hexpand=True,max_length=70)
        def create():
            n=entry.get_text().strip()
            if not n:return
            names.add(n);chosen.add(n);entry.set_text('');search.set_text('');tabs.set_active(True);draw()
        entry.connect('activate',lambda *_:create())
        tabs=Gtk.ToggleButton(label='Custom groups',active=True)
        native=Gtk.ToggleButton(label='Provider groups');native.set_group(tabs)
        search=Gtk.SearchEntry(placeholder_text='Filter groups')
        items=box(True,4);view=scroll(items)
        add(panel,add(box(False,6),entry,button('Create',create)),add(box(False,6),tabs,native),search,view)
        if row:native.set_visible(False)
        def draw(start=0):
            while w:=items.get_first_child():items.remove(w)
            custom=tabs.get_active()
            term=search.get_text().casefold()
            source=sorted(names,key=str.casefold) if custom else [g for g,n in self.groups]
            matches=[s for s in source if term in s.casefold()]
            if start:items.append(button('Previous groups',lambda:draw(start-100)))
            def remove(n):names.discard(n);chosen.discard(n);draw()
            def toggle(w,n):
                target=chosen if custom else hidden
                if w.get_active()==custom:target.add(n)
                else:target.discard(n)
            if not matches:items.append(label('No groups here yet.','muted'))
            for n in matches[start:start+100]:
                line=box(False,8)
                if custom and not row:
                    add(line,label(n,'channel',True),button('Remove',lambda g=n:remove(g),'flat'))
                else:
                    check=Gtk.CheckButton(active=n in chosen if custom else n not in hidden)
                    check.set_child(label(n,'',True));check.set_hexpand(True)
                    check.connect('toggled',toggle,n);line.append(check)
                items.append(line)
            if start+100<len(matches):items.append(button('More groups',lambda:draw(start+100)))
            view.get_vadjustment().set_value(0)
        def save():
            with self.state:
                for n in set(self.names)-names:
                    self.state.execute('delete from members where name=?',(n,))
                    self.state.execute("delete from ordering where kind='Custom' and item=?",(n,))
                    self.state.execute('delete from collections where name=?',(n,))
                self.state.executemany('insert or ignore into collections values(?)',[(n,) for n in names])
                self.state.execute('delete from hidden')
                self.state.executemany('insert into hidden values(?)',[(n,) for n in hidden])
                if row:
                    self.state.execute('delete from members where k=?',(row[0],))
                    self.state.executemany('insert into members values(?,?)',[(n,row[0]) for n in chosen])
            self.read_groups();self.draw_groups();self.count_visibility()
            if (self.mode=='Group' and self.group in hidden) or (self.mode=='Custom' and self.group not in names):self.choose('All channels')
            else:self.update(self.page,True)
            d.close()
        def bulk(hide):
            matches=[g for g,_ in self.groups if search.get_text().casefold() in g.casefold()]
            if hide:hidden.update(matches)
            else:hidden.difference_update(matches)
            draw()
        actions=add(box(False,6),button('Show filtered',lambda:bulk(False)),button('Hide filtered',lambda:bulk(True)))
        native.bind_property('active',actions,'visible',2)
        tabs.connect('toggled',lambda *_:draw());search.connect('search-changed',lambda *_:draw())
        add(panel,actions,add(box(False,8),label('','',True),button('Cancel',d.close),button('Save',save,'primary')))
        if not row:native.set_active(True)
        draw();d.present()
    def read_groups(self):
        self.labels=dict(self.state.execute('select g,title from labels'))
        self.ranks={(k,n):r for k,n,r in self.state.execute('select kind,item,rank from ordering')}
        self.rules=self.state.execute('select scope,term from rules order by scope,term').fetchall()
        self.hidden={r[0] for r in self.state.execute('select g from hidden')}
        self.names=[r[0] for r in self.state.execute('select name from collections order by name collate nocase')]
