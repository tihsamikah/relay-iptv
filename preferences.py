# SPDX-License-Identifier: GPL-3.0-or-later
"""Persist JSON preferences in SQLite and build the GTK settings and management dialogs."""
import json
from tuning import DEFAULTS
import release
from widgets import *

defaults=DEFAULTS|dict(recover=True,stall=15,buffer=10,hours=24,hardware=True,logos=True,
              remember=True,autoplay=False,volume=75,muted=False,sidebar_width=240,failover=True,threshold=2,measure=True,interval=30,
              logo_size=36,row_height=52,font=14,confirm_hide=False)

class Preferences:
    def read(self,key,default=None):
        r=self.state.execute('select value from prefs where key=?',(key,)).fetchone()
        return json.loads(r[0]) if r else default
    def write(self,key,value):
        if self.read(key,object())==value:return
        self.state.execute('insert or replace into prefs values(?,?)',(key,json.dumps(value)))
        self.state.commit()
    def dialog(self,title,width=490,height=0,*,size_key=None):
        d=Gtk.Window(application=self,title=title,transient_for=self.get_active_window() or self.win,modal=True,default_width=width)
        b=box(True,10,20)
        if height:
            sizes=self.read('dialog_sizes',{})
            key=size_key or title
            saved=sizes.get(key,[width,height])
            if self.read('dialog_max',{}).get(key,key in ('TV guide','Playlist editor')):d.maximize()
            d.set_default_size(*saved)
            def remember(*_):
                maximized=self.read('dialog_max',{})
                maximized[key]=d.is_maximized()
                self.write('dialog_max',maximized)
                if d.is_maximized() or d.is_fullscreen():return
                size=list(d.get_default_size())
                if min(size)>0:
                    current=self.read('dialog_sizes',{})
                    current[key]=size
                    self.write('dialog_sizes',current)
            d.connect('close-request',remember)
        d.set_resizable(True)
        d.set_child(b)
        b.append(label(title,'title'))
        return d,b
    def options(self):
        from tuning import WINDOWS,BUDGETS
        d,panel=self.dialog('Settings',800,620)
        stack=Gtk.Stack(hexpand=True,vexpand=True)
        nav=Gtk.StackSidebar(stack=stack,width_request=175)
        panel.append(add(box(False,22),nav,stack))
        fields={}
        def page(name,description=''):
            nonlocal body
            body=box(True,12)
            stack.add_titled(scroll(body),name,name)
            body.append(label(name,'title'))
            if description:body.append(Gtk.Label(label=description,wrap=True,xalign=0,css_classes=['muted']))
        def option(key,title,values=None):
            if isinstance(values,list):
                w=Gtk.DropDown.new_from_strings(values);w.set_selected(self.prefs[key])
            elif values:
                w=Gtk.SpinButton.new_with_range(*values);w.set_value(self.prefs[key])
            else:w=Gtk.Switch(active=self.prefs[key],valign=Gtk.Align.CENTER)
            fields[key]=w
            body.append(add(box(False,10),label(title,'',True),w))
            return w
        body=None
        page('General','Automatic refresh runs while Relay is open. Set the interval to zero to turn it off.')
        body.append(button('Provider refresh schedules',self.providers))
        smart=Gtk.CheckButton(label='Refresh scheduled guides early below 3 hours of coverage',active=self.read('smart_epg',True))
        news=Gtk.CheckButton(label='Show What’s New after updates',active=self.read('show_news',True))
        add(body,smart,news)
        page('Sidebar')
        for key,title in [('nav_sources','Providers'),('nav_recent','Recent channels'),('nav_fav','Favourites'),('nav_tools','Library tools')]:option(key,title)
        body.append(button('Recent searches and notifications',self.activity))
        option('remember','Restore browsing position and last channel')
        option('autoplay','Play last channel on launch')
        fields['remember'].bind_property('active',fields['autoplay'],'sensitive',2)
        option('confirm_hide','Confirm individual hides')
        page('Desktop','Relay must stay open for scheduled recordings. Closing during recording asks for confirmation unless close to tray is enabled.')
        option('media_keys','Desktop media keys (MPRIS)')
        option('tray','KDE system tray')
        option('hide_close','Close to tray when available')
        startup=Gtk.Switch(active=self.startup_file().exists())
        body.append(add(box(False,10),label('Launch Relay IPTV at login','',True),startup))
        body.append(button('Minimise to tray',lambda:(d.close(),self.hide_to_tray())))
        page('Appearance')
        option('theme','Theme',['Dark','OLED black','Light'])
        option('accent','Accent',['Violet','Ocean','Jade','Rose'])
        option('scale','Interface scale (%)',(80,130,5))
        layouts=Gtk.DropDown.new_from_strings(['Custom','Compact','Standard','Comfortable'])
        body.append(add(box(False,8),label('Layout preset','',True),layouts))
        option('font','Text size (px)',(11,20,1))
        option('logo_size','Logo size (px)',(18,64,2))
        option('row_height','Minimum row height (px)',(36,100,2))
        def preset(*_):
            index=layouts.get_selected()
            if index:
                for k,v in zip(('font','logo_size','row_height'),[(12,22,38),(14,36,52),(17,48,72)][index-1]):
                    fields[k].set_value(v)
        layouts.connect('notify::selected',preset)
        page('Playback')
        body.append(button('Subtitles and preferred languages',self.track_settings))
        body.append(button('Playback profiles and tracks',self.advanced))
        option('recover','Reconnect after a freeze or disconnect')
        option('stall','Freeze timeout (seconds)',(5,90,1))
        option('failover','Use approved alternatives after interruptions')
        option('smart_order','Prefer reliable approved alternatives')
        option('smooth','Smooth recovery after stalls')
        option('transition','Transition',['Crossfade','Dim','Fade to black'])
        option('fade_ms','Transition duration (ms)',(100,1000,50))
        option('stall_ms','Minimum stall (ms)',(250,5000,250))
        option('fade_sound','Fade sound back in during smooth recovery')
        option('stall_note','Show buffering label during smooth recovery')
        option('threshold','Interruptions in five minutes before switching',(1,4,1))
        option('measure','Record local channel health')
        body.append(button('Quality history',self.health_dialog))
        page('Recovery','Optional checks start with your next channel when automatic recovery is on. Dark, silent or still scenes can trigger them. Recovery interrupts recording.')
        option('freeze','Detect frozen pictures')
        option('black','Detect black screens')
        option('audio_loss','Detect missing audio or silence')
        option('detect_seconds','Seconds before recovery',(5,180,5))
        body.append(button('Recovery history',self.recovery_history))
        page('Recordings','Scheduled recordings need Relay running and the computer awake. Padding applies to new schedules.')
        option('pad_before','Minutes before',(0,60,1))
        option('pad_after','Minutes after',(0,60,1))
        option('rec_retries','Scheduled recording retries (0 disables)',(0,5,1))
        option('rec_delay','Seconds between attempts',(5,300,5))
        folder=label(str(self.rec_dir),'muted',True)
        add(body,folder,button('Choose folder',lambda:self.choose_directory(folder)),button('Library and schedule',self.recordings))
        page('Timeshift','RAM only. The available rewind range depends on the stream bitrate, keyframes and memory limit. Changes apply on the next stream load.')
        window=option('window','Rewind window',['Off']+[f'{n} minutes' for n in WINDOWS[1:]])
        ram=option('ram','Packet budget',[f'{n} MiB' for n in BUDGETS])
        estimate=Gtk.Label(xalign=0,wrap=True)
        def update(*_):
            minutes=WINDOWS[window.get_selected()]
            ram.set_sensitive(bool(minutes))
            size=minutes*60*8e6/8/1048576
            estimate.set_text(f'At 8 Mb/s, {minutes} min needs about {size:,.0f} MiB plus packet overhead. The player also uses memory for decoding and display.' if minutes else 'Only the normal playback buffer will be used.')
        for w in (window,ram):w.connect('notify::selected',update)
        update();add(body,estimate,label('J   −30 s     ·     K   +30 s     ·     End   Go Live   (defaults)','muted'))
        option('back','Rewind step (seconds)',(5,300,5))
        option('forward','Forward step (seconds)',(5,300,5))
        page('Toolbar')
        option('banner','Show channel banner when tuning')
        option('banner_seconds','Channel banner duration (s)',(1,15,1))
        option('guide_opacity','Overlay guide background (%)',(50,100,5))
        option('bottom_guide','Show overlay guide in lower half')
        option('hud_seconds','Full-screen controls timeout (seconds)',(1,30,1))
        option('large_hud','Larger full-screen controls')
        for k,title in [('restart','Restart stream'),('info','Stream information'),('mini','Picture in picture'),('volume','Volume slider'),('seek','Timeshift timeline')]:
            option('show_'+k,title)
        page('Channels','Drag any channel onto another to reorder. Right-click a channel to assign its number or logo.')
        option('sort','Channel order',['Provider','Alphabetical','Channel number','Custom'])
        option('pin','Pin favourites first')
        option('logos','Display channel logos')
        option('disk_logos','Allow downloaded logos on disk')
        body.append(button('Manage logos',self.logo_manager))
        page('TV guide')
        option('guide_days','Past days to retain (0 keeps all)',(0,365,1))
        add(body,button('Guide coverage',self.guide_health),button('Review duplicate channels',self.versions))
        option('lead','Reminder lead time (minutes)',(1,60,1))
        add(body,button('Explore programmes',self.programme_search),button('Manage reminders',self.reminder_page))
        for name,desc,title,fn in [
            ('Providers','Check subscription status, limits and renewal alerts.','Connections and limits',self.providers),
            ('Shortcuts','Search and reassign keyboard shortcuts.','Keyboard shortcuts',self.shortcuts),
            ('Diagnostics','Inspect playback samples and export a private report.','Open diagnostics',self.diagnostics),
            ('Backup','Use Export & backup in Playlist tools to transfer your preferences.','Playlist tools',self.tools_dialog)]:
            page(name,desc);body.append(button(title,fn))
        body.append(button('Automatic backups',self.backup_settings))
        page('Health')
        body.append(button('Run application health check',self.health_check,'primary'))
        add(body,button('Resources and stability',self.resources),button('Recording storage and series',self.storage_settings))
        page('About')
        logo=Gtk.Image.new_from_file(str(release.HERE/'relay.svg'));logo.set_pixel_size(58)
        method='Arch package' if str(release.HERE)=='/usr/lib/relay-iptv' else 'Per-user installation' if release.HERE.name=='app' else 'Source build'
        add(body,add(box(False,15),logo,add(box(True,4),label('Relay IPTV','title'),
                label(release.DISPLAY+'    ·    '+method,'live',True))),
            label('Build '+release.VERSION+'    /    GTK 4 · FFmpeg · libmpv','muted',True),
            button('Help and user guide',self.help_centre,'primary'),
            button('Troubleshooting',lambda:self.help_centre(1)),
            button('Release history',lambda:self.help_centre(2)),
            button('Check for updates',lambda:self.help_centre(3)),
            Gtk.LinkButton(uri=release.PROJECT,label='GitHub repository'))
        def save():
            self.write('smart_epg',smart.get_active())
            self.write('show_news',news.get_active())
            old_days=self.prefs['guide_days']
            for key,w in fields.items():
                self.prefs[key]=(w.get_selected() if isinstance(w,Gtk.DropDown) else
                    w.get_active() if isinstance(w,Gtk.Switch) else w.get_value_as_int())
            if not self.prefs['remember']:self.write('session',{})
            self.write('options',self.prefs)
            if startup.get_active()!=self.startup_file().exists():
                try:self.set_startup(startup.get_active())
                except OSError:self.notice.set_text('Could not update login settings')
            self.tray_failed=False;self.tray_tick()
            self.media.sync()
            self.appearance();self.toolbar();self.group_resume()
            self.nav_settings();self.update(self.page,True);d.close()
            if old_days!=self.prefs['guide_days']:self.rebuild(kinds=['guide'])
            else:self.schedule()
        add(panel,add(box(False,8),label('Relay IPTV   /   '+release.DISPLAY,'muted',True),button('Cancel',d.close),button('Save changes',save,'primary')))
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
        self.group_buttons=None
        self.labels=dict(self.state.execute('select g,title from labels'))
        self.ranks={(k,n):r for k,n,r in self.state.execute('select kind,item,rank from ordering')}
        self.rules=self.state.execute('select scope,term from rules order by scope,term').fetchall()
        self.hidden={r[0] for r in self.state.execute('select g from hidden')}
        self.names=[r[0] for r in self.state.execute('select name from collections order by name collate nocase')]
