#!/usr/bin/python
# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK application entry point. Relay coordinates the UI mixins and owns the active player."""
import os
os.umask(0o077)
import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gtk,Gdk,GLib,Gio
import sys,queue,release
from library import *
from widgets import *
from preferences import Preferences,defaults
from sources import Sources
from providers import Providers
from workspace import Workspace
from review import Review
from housekeeping import Housekeeping
import catalog,epg
from tuning import PROFILES
from playback import Player
from connections import Connections
from organiser import Organiser
from viewing import Viewing
from studio import Studio
from diagnostics import Diagnostics
from channels import Channels
from controls import Controls,restore_bindings,display
from tuning import migrate
from station import Station
from quality import Quality
from recovery import Recovery
from recorder import Recorder
from favourites import Favourites
from tray import Desktop
from cinema import Cinema
from browse import Browse
from editor import Editor
from support import Support
from tvguide import Guide,indicators
HERE=Path(__file__).resolve().parent

class Relay(Gtk.Application,Providers,Workspace,Review,Housekeeping,Recovery,Cinema,Desktop,Favourites,Recorder,Channels,Controls,Quality,Preferences,Sources,Connections,Organiser,Viewing,Studio,Diagnostics,Guide,Station,Browse,Editor,Support):
    """Coordinate navigation, playback and recording on the GTK main thread."""
    def __init__(self):
        super().__init__(application_id='io.local.RelayIPTV')
        self.started=time.monotonic();self.cpu_time=self.started;self.cpu_last=time.process_time()
        self.launch_ms=self.query_ms=self.incidents=self.series_due=0
        self.compact=False;self.soak=None
        self.test_hours=os.environ.pop('RELAY_STABILITY_HOURS','')
        self.mode='All channels';self.group=None;self.page=0;self.version=0;self.groups=[]
        self.playing=None;self.busy=False;self.loaded=False;self.pending=queue.Queue()
        self.state=settings();self.buttons={};self.request=0;self.last_try=0
        self.prefs=defaults|migrate(self.read('options',{}))
        saved_keys=self.read('bindings',{})
        for old,new in [('Rewind 30 seconds','Rewind'),('Forward 30 seconds','Forward')]:
            if old in saved_keys:saved_keys[new]=saved_keys.pop(old)
        self.bindings=restore_bindings(saved_keys)
        self.init_catalog()
        self.starred=set(self.read('starred',[]))
        self.bucket=None
        self.seek_bars=[]
        self.saved=self.read('session',{}) if self.prefs['remember'] else {}
        self.last=self.saved.get('last');self.full=False;self.guide=False;self.offset=0
        self.logos=Logos();self.read_groups();self.rows=[];self.restore=None
        if not self.last and self.prefs['remember']:
            previous=self.state.execute('select k from recent order by t desc limit 1').fetchone()
            if previous:self.last=previous[0]
        self.gstart=0;self.searching='';self.rendered_term=''
    def do_activate(self):
        if hasattr(self,'win'):
            self.resume_sound()
            (self.get_active_window() or self.win).present();return
        css=Gtk.CssProvider();css.load_from_path(str(HERE/'style.css'))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(),css,800)
        self.win=Gtk.ApplicationWindow(application=self,title='Relay IPTV',default_width=1240,default_height=800)
        self.win.set_size_request(880,560)
        self.win.set_default_size(*self.read('size',[1240,800]))
        if self.read('maximized',False):self.win.maximize()
        self.win.connect('close-request',self.close)
        body=box(True);self.win.set_child(body)
        self.top=Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL,wide_handle=True,vexpand=True)
        body.append(self.top)
        self.init_connections();self.init_browse()
        self.resource_tick();GLib.timeout_add_seconds(1,self.resource_tick)
        self.side=style(box(True),'side');self.side.set_size_request(184,-1)
        inner=box(True,6,14);self.side.append(inner)
        mark=Gtk.Image.new_from_file(str(HERE/'relay.svg'));mark.set_pixel_size(36)
        brand=add(box(False,8),mark,add(box(True,0),label('Relay IPTV','brand'),label(release.DISPLAY,'muted')))
        brand.set_margin_bottom(3);inner.append(brand)
        for name,icon in [('All channels','▦'),('Favourites','★'),('Recent','◷')]:
            b=button('',lambda n=name:self.choose(n),'nav')
            b.set_child(add(box(False,12),label(icon,'play'),label(name,'channel',True)))
            self.buttons[name]=b
            if name=='Favourites':
                b.set_hexpand(True);inner.append(add(box(False,2),b,button('☷',self.fav_menu,'flat','Favourite lists')))
            else:inner.append(b)
        self.groupcount=label('GROUPS','cap',True)
        self.filter=Gtk.SearchEntry(placeholder_text='Find a group')
        self.filter.connect('search-changed',lambda *_:self.draw_groups() if self.filter.get_text()!=self.filter_rendered else None)
        self.filter_rendered=''
        self.groupbox=box(True,2);self.gscroll=scroll(self.groupbox)
        self.sections(inner)
        self.nav_tools=add(box(False,4),button('Playlist tools',self.tools_dialog),button('✎',self.playlist_editor,'','Playlist editor'),button('◷',self.activity,'','Activity and searches'))
        add(inner,self.filter,self.gscroll,
            add(box(False,4),self.meter,button('↻',self.monitor,'flat','Check provider connections')),
            add(box(False,4),button('Recordings',self.recordings),button('Health',self.health_dialog)),
            self.nav_tools,add(box(False,4),button('⚙   Settings',self.options),button('?',self.help_centre,'','Search help and check for updates'),button('↘',self.hide_to_tray,'','Minimise to tray')))
        self.nav_settings()
        self.main=style(box(True,9,16),'main');self.main.set_hexpand(True)
        self.heading=label('All channels','title',True)
        self.heading.connect('activate-link',self.follow_crumb)
        self.heading.set_single_line_mode(True)
        self.summary=label('','muted',True)
        self.refresh=button('↻  Refresh',self.reload,'','Reload the saved playlist and guide')
        self.sources=button('Providers',self.providers,'primary')
        self.guidebtn=button('TV guide',self.toggle_guide)
        self.group_btn=button('↶',lambda:self.play(self.group_resume()))
        self.group_btn.set_visible(False)
        self.header=add(box(False,8),add(box(True,3),self.heading,self.summary),self.group_btn,self.guidebtn,self.refresh,self.sources)
        self.search=Gtk.SearchEntry(placeholder_text='Search channels   ·   Ctrl+F')
        self.search_handler=self.search.connect('search-changed',self.search_changed)
        self.search.connect('activate',lambda *_:self.play(self.rows[0]) if self.rows and self.search.get_text()==self.rendered_term else None)
        self.notice=label('','live',True)
        self.notice.set_visible(False)
        self.notice.connect('notify::label',lambda w,*_: (w.set_visible(bool(w.get_text())),w.set_tooltip_text(w.get_text())))
        self.list=Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.connect('row-activated',lambda _,r:(self.mark if self.mark_mode else self.play)(getattr(r,'data_row',None)))
        self.view=scroll(self.list)
        self.prev=button('‹',lambda:self.update(self.page-1),'','Previous page')
        self.next=button('›',lambda:self.update(self.page+1),'','Next page')
        self.position=label('','num',True)
        self.clock=label('','channel',True)
        self.dates=add(box(False,6),self.clock,button('− 1 day',lambda:self.shift(-86400)),button('‹  1 h',lambda:self.shift(-3600)),
                       button('Now',lambda:self.shift(0)),button('1 h  ›',lambda:self.shift(3600)),button('+ 1 day',lambda:self.shift(86400)))
        self.axis=box();self.axis.set_margin_end(100);self.axis.set_visible(False);self.dates.set_visible(False)
        self.now_btn=button('◎',self.go_playing,'','Locate playing channel')
        self.search.set_hexpand(True)
        tools=add(box(False,6),self.search,self.filters_btn,self.bulk_btn,self.batch_btn,self.now_btn,self.changes_btn)
        self.intervals=Gtk.DropDown.new_from_strings(['30 min','60 min','120 min'])
        self.intervals.set_selected((30,60,120).index(self.prefs['interval']))
        self.intervals.connect('notify::selected',self.interval_change)
        add(self.dates,self.intervals,button('Full guide',self.full_guide,'primary'))
        self.tools_row=tools
        self.pagination=add(box(False,8),self.position,self.init_undo(),self.prev,self.jump,self.next)
        self.recovery_actions=box(False,6)
        self.recovery_actions.set_visible(False)
        add(self.main,self.header,tools,self.notice,self.recovery_actions,self.dates,self.axis,self.view,self.pagination)
        self.foot=style(box(True),'footer');bar=box(False,12,10);self.foot.append(self.seek_bar());self.foot.append(bar);body.append(self.foot)
        self.track=label('Choose a channel to play','channel',True)
        self.detail=label('Select a channel or open the TV guide','muted',True)
        self.detail.connect('notify::label',lambda w,*_:w.set_tooltip_text(w.get_text()))
        self.player=Player(self.prefs,self.status,self.before_stream,self.stream_opened,self.record_playback)
        self.player.incident=self.recovery_event
        self.player.note=self.recovery_note
        self.player.recall=self.recall_buffer
        self.player.remember=self.remember_buffer
        self.init_recorder()
        self.init_video();self.cinema_init()
        self.screen.set_visible(False)
        self.split=Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL,hexpand=True,vexpand=True)
        self.split.set_start_child(self.main);self.split.set_end_child(self.screen)
        self.split.set_shrink_start_child(False);self.split.set_shrink_end_child(False)
        self.split.set_resize_start_child(False)
        self.top.set_start_child(self.side);self.top.set_end_child(self.split)
        self.top.set_resize_start_child(False)
        self.top.set_shrink_start_child(False);self.top.set_shrink_end_child(False)
        self.top.set_position(self.prefs['sidebar_width'])
        self.top.connect('notify::position',self.sidebar_changed)
        reset=Gtk.GestureClick(button=1)
        reset.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        reset.connect('pressed',self.reset_sidebar)
        self.top.add_controller(reset)
        self.stopbtn=button('■  Stop',self.user_stop)
        self.restartbtn=button('↻',self.restart,'','Restart stream  ·  R')
        self.minibtn=button('▣',self.picture,'','Picture in picture  ·  P')
        self.tunebtn=button('⚙',self.advanced,'','Playback profiles and tracks')
        self.pausebtn=button('Pause',self.pause)
        self.resume=button('▶  Resume',self.resume_last,'primary')
        self.infobtn=button('Info',self.toggle_stats,'','Stream information  ·  I')
        self.wide=button('⛶',self.fullscreen,'','Full screen  ·  F')
        self.compact_btn=button('◫',self.compact_mode,'','Compact player')
        self.sidebar=button('☰',self.toggle_sidebar,'','Show or hide groups')
        self.mute=button('',self.toggle_mute,'flat')
        self.update_speaker()
        self.volume=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,100,1)
        self.volume.set_value(self.prefs['volume']);self.volume.set_size_request(108,-1)
        self.volume.connect('value-changed',self.volume_changed)
        self.volume.set_tooltip_text('Volume')
        add(bar,self.sidebar,add(box(True,3),self.track,self.detail),self.resume,self.rec_button,self.pausebtn,self.stopbtn,self.restartbtn,self.infobtn,self.tunebtn,self.minibtn,self.mute,self.volume,self.compact_btn,self.wide)
        self.controls(False)
        gesture=Gtk.GestureClick()
        gesture.connect('pressed',lambda _,n,*a:(self.picture() if self.mini else self.fullscreen()) if n==2 else None)
        self.player.area.add_controller(gesture)
        keys=Gtk.EventControllerKey();keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE);keys.connect('key-pressed',self.key)
        keys.connect('key-released',self.key_released)
        self.win.add_controller(keys)
        self.key_hints()
        self.win.present();background(self.worker)
        self.init_desktop()
        from media_keys import MediaKeys
        self.media=MediaKeys(self)
        self.unclean=self.read('session_open',False)
        self.write('session_open',True)
        self.connect('shutdown',self.shutdown_session)
        self.library()
        if not self.loaded:
            from welcome import first_run
            if first_run(self):self.sources_dialog(welcome=True)
            elif (DEFAULT/'channels.m3u').is_file():
                jobs=[('channels',str(DEFAULT/'channels.m3u'))]
                if (DEFAULT/'guide.xml').is_file():jobs.append(('guide',str(DEFAULT/'guide.xml')))
                self.load(jobs)
            else:self.sources_dialog()
        GLib.timeout_add_seconds(60,self.tick)
        GLib.timeout_add_seconds(15,self.snapshot)
        if self.loaded:
            kinds=[]
            with contextlib.closing(db('channels')) as c:
                if not any(x[1]=='provider' for x in c.execute('pragma table_info(ch)')):kinds.append('channels')
            if info('guide'):
                with contextlib.closing(db('guide')) as c:
                    if not epg.modern(c):kinds.append('guide')
            if kinds:self.rebuild(kinds=kinds)
        if self.unclean:
            self.log_notice('Unexpected shutdown','Check recording history and local databases.')
            self.recovery_bar('Relay IPTV closed unexpectedly. Check recordings and library health.',None)
        self.scan_coverage()
        later(self.schedule)
        GLib.timeout_add_seconds(3,self.whats_new)
        GLib.timeout_add_seconds(30,self.initial_update)
        GLib.timeout_add_seconds(1800,self.periodic_update)
    def shutdown_session(self,*_):
        self.player.stop()
        self.sync_idle(True)
        if self.exiting:self.write('session_open',False)

    def recovery_bar(self,text,row):
        panel=self.recovery_actions
        while child:=panel.get_first_child():panel.remove(child)
        detail=label(text,'',True)
        detail.set_tooltip_text(text);panel.append(detail)
        if row:panel.append(button('Retry',lambda:self.play(row,force=True)))
        else:panel.append(button('Health check',self.health_check))
        add(panel,button('Settings',self.options),button('Diagnostics',self.diagnostics),
            button('×',lambda:panel.set_visible(False),'flat','Dismiss'))
        panel.set_visible(True)

    def status(self,text):
        self.detail.set_text(text)
        if text.startswith(('Blocked','Stream stopped','Could not start','OpenGL unavailable','Could not initialise')):
            self.event(text.split("  ·")[0]);later(self.failed,self.request,text)
    def failed(self,request,text):
        if request==self.request:
            if self.pending_job and request==self.pending_job[2]:
                job=self.pending_job[0];self.pending_job=None
                if text.startswith('Blocked') or not self.retry_job(job,text):
                    self.announce('Recording missed',job['title']+' · '+text)
            row=self.playing
            self.stop();self.detail.set_text(text)
            self.recovery_bar(text,row)
    def sidebar_changed(self,paned,*_):
        width=paned.get_position()
        if self.side.get_visible() and width>=184 and width<paned.get_width()-100:
            self.prefs['sidebar_width']=width
    def reset_sidebar(self,gesture,count,x,y):
        if count==2 and self.side.get_visible() and abs(x-self.top.get_position()-3)<=7:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.top.set_position(240)
            self.prefs['sidebar_width']=240
    def update_speaker(self):
        volume=self.prefs['volume']
        muted=self.prefs['muted']
        level='muted' if muted or not volume else 'low' if volume<34 else 'medium' if volume<67 else 'high'
        self.mute.set_icon_name('audio-volume-'+level+'-symbolic')
        self.mute.set_tooltip_text(('Unmute' if muted else 'Mute')+'  ·  '+display(self.bindings['Mute']))
        if muted:self.mute.add_css_class('active')
        else:self.mute.remove_css_class('active')
    def toggle_mute(self):
        muted=not self.prefs['muted']
        self.prefs['muted']=muted
        if self.playing:self.flash('Muted' if muted else f"Volume   {self.prefs['volume']}%")
        self.player.set('mute','yes' if muted else 'no');self.reveal()
        self.update_speaker()
    def volume_changed(self,w):
        if self.playing:self.flash(f'Volume   {int(w.get_value())}%')
        self.prefs['volume']=int(w.get_value());self.player.set('volume',self.prefs['volume']);self.update_speaker()
    def tick(self):
        self.schedule()
        focus=self.win.get_focus()
        entry=focus.get_ancestor(Gtk.Entry) if focus else None
        if self.loaded and not self.busy and not (entry and entry.has_css_class('quick-name')):
            self.update(self.page,True)
        return True
    def session(self):
        return dict(mode=self.mode,group=self.group,page=self.page,term=self.search.get_text(),last=self.last,
                    y=self.view.get_vadjustment().get_value(),filter=self.filter.get_text(),gstart=self.gstart,
                    gy=self.gscroll.get_vadjustment().get_value(),guide=self.guide)
    def save_dimensions(self):
        if self.mini or self.full or self.compact:return
        self.write('size',list(self.win.get_default_size()))
        self.write('maximized',self.win.is_maximized())
        if self.playing and self.split.get_position()>150:
            self.write('guide_width' if self.guide else 'list_width',self.split.get_position())

    def snapshot(self):
        self.save_dimensions()
        if self.loaded and self.prefs['remember']:self.write('session',self.session())
        self.write('options',self.prefs)
        return True
    def library(self,refresh=False,reset=False):
        self.switch_account()
        saved=self.session() if refresh and self.loaded else self.saved
        if reset:saved={}
        data=info('channels')
        self.loaded=bool(data)
        self.refresh.set_sensitive(self.loaded and not self.busy)
        if not data:
            self.notice.set_text('Open Providers to add a playlist.');return
        with contextlib.closing(db('channels')) as c:
            self.groups=group_counts(c,self.scope)
        self.summary.set_tooltip_text(time.strftime('Updated %d %b, %H:%M',time.localtime(data[2])))
        self.count_visibility()
        with contextlib.closing(db('channels')) as c:self.change_counts=insights.summary(c)
        if self.mark_mode:self.select_toggle()
        self.changes_btn.set_label('Changes •' if self.change_counts else 'Changes')
        m=saved.get('mode','All channels');g=saved.get('group')
        if (m=='Group' and (g in self.hidden or group_hidden(g,self.rules) or g not in dict(self.groups))) or (m=='Custom' and g not in self.names):
            m='All channels';g=None
        if not refresh:self.guide=saved.get('guide',False)
        self.filter.set_text(saved.get('filter',''));self.gstart=saved.get('gstart',0)
        self.restore=(saved.get('y',0),saved.get('gy',0))
        self.choose(m,g,saved.get('term',''),saved.get('page',0))
        if not self.playing:
            last=by_key(self.last)
            self.resume.set_visible(bool(last))
            if last:
                self.track.set_text(last[1]);self.detail.set_text('Last watched   ·   '+last[2])
                if not refresh and not self.unclean and self.prefs['autoplay']:self.play(last)
    def draw_groups(self,start=0):
        while w:=self.groupbox.get_first_child():self.groupbox.remove(w)
        self.group_buttons={}
        self.filter_rendered=self.filter.get_text()
        term=self.filter_rendered.casefold()
        groups=[('Custom',n,'★') for n in self.ordered('Custom',self.names) if term in n.casefold()]
        counts=dict(self.groups)
        groups+=[('Group',g,f'{counts[g]:,}') for g in self.ordered('Group',counts)
                 if term in (g+' '+self.named('Group',g)).casefold() and g not in self.hidden and not group_hidden(g,self.rules)]
        self.groupcount.set_text(f'GROUPS   {len(groups):,}')
        if start>=len(groups):start=0
        self.gstart=start
        if start:self.groupbox.append(button('↑  Previous groups',lambda:self.draw_groups(start-100),'flat'))
        for mode,g,n in groups[start:start+100]:
            b=button('',lambda name=g,m=mode:self.choose(m,name),'nav',g)
            self.group_buttons[mode,g]=b
            if g==self.group and mode==self.mode:style(b,'active')
            b.set_child(add(box(False,5),label(self.named(mode,g),'',True),label(n,'num')))
            self.drag_group(b,mode,g,lambda:self.draw_groups(self.gstart))
            b.set_hexpand(True)
            self.groupbox.append(self.quick_row(add(box(),b),mode,g,self.named(mode,g)))
        if start+100<len(groups):self.groupbox.append(button('More groups  ↓',lambda:self.draw_groups(start+100),'flat'))
        self.gscroll.get_vadjustment().set_value(0)
    def choose(self,mode,g=None,term='',page=0):
        self.zap+=1;self.zap_target=None
        if self.mark_mode and (self.mode,self.group)!=(mode,g):self.select_toggle()
        self.mode=mode;self.group=g;self.group_resume()
        if mode in ('Favourites','Stars'):self.write('surf_set',g if mode=='Stars' else None)
        for n,b in self.buttons.items():
            if mode==n:style(b,'active')
            else:b.remove_css_class('active')
        parts=['<a href="library">Library</a>']
        if self.scope:
            provider=GLib.markup_escape_text(self.enabled[self.scope]['name'])
            parts.append(f'<a href="provider">{provider}</a>')
        parts.append(GLib.markup_escape_text(self.named(mode,g) if g else mode))
        self.heading.set_markup('  ›  '.join(parts))
        self.heading.set_tooltip_text(self.heading.get_text())
        # Switching groups only changes the highlight. Refreshes rebuild labels.
        if self.restore or not getattr(self,'group_buttons',None):
            pos=self.gscroll.get_vadjustment().get_value()
            self.draw_groups(self.gstart);self.gscroll.get_vadjustment().set_value(pos)
        else:
            for key,b in self.group_buttons.items():
                if key==(mode,g):style(b,'active')
                else:b.remove_css_class('active')
        self.searching=term
        if self.search.get_text()!=term:
            self.search.handler_block(self.search_handler)
            try:self.search.set_text(term)
            finally:self.search.handler_unblock(self.search_handler)
        self.update(page)
    def search_changed(self,*_):
        if self.search.get_text()!=self.searching:
            self.zap+=1;self.zap_target=None
            self.anchor=None;self.searching=self.search.get_text();self.update(0)
    def toggle_guide(self):
        self.save_dimensions()
        self.guide=not self.guide;self.offset=0
        self.layout();self.update(self.page,True)
    def interval_change(self,w,*_):
        self.prefs['interval']=(30,60,120)[w.get_selected()]
        self.update(self.page,True)
    def shift(self,seconds):
        self.offset=self.offset+seconds if seconds else 0
        self.update(self.page,True)
    def update(self,page,keep=False):
        if not self.loaded:return
        self.version+=1
        unit=self.prefs["interval"]*60
        start=int(time.time()//unit)*unit+self.offset if self.guide else None
        self.pending.put((self.version,self.mode,self.group,self.search.get_text(),page,keep,start,self.prefs['interval']*240))
    def worker(self):
        """Read queued pages off the UI thread. A newer view invalidates pending results."""
        while True:
            v,m,g,t,p,keep,start,span=self.pending.get()
            if v!=self.version:continue
            started=time.monotonic()
            try:result=query(m,g,t,p,lambda:v==self.version,start,span)
            except sqlite3.Error:
                if v==self.version:later(self.notice.set_text,'Could not read the library. Try Refresh.')
                continue
            self.query_ms=(time.monotonic()-started)*1000
            later(self.render,v,keep,start,*result)
    def render(self,v,keep,start,rows,total,page,shows):
        if v!=self.version:return
        y=self.view.get_vadjustment().get_value() if keep else 0
        if self.page!=page:self.anchor=None
        self.total=total;self.page=page;self.rows=rows;self.rendered_term=self.search.get_text()
        self.guidebtn.set_label('Channels' if self.guide else 'TV guide')
        self.dates.set_visible(self.guide);self.axis.set_visible(self.guide)
        if self.guide:
            self.clock.set_text(time.strftime('%a %d %b',time.localtime(start)))
            while w:=self.axis.get_first_child():self.axis.remove(w)
            channel_width=max(200,min(round(255*self.prefs['scale']/100),self.view.get_width()//3))
            axis=label('  CHANNEL','cap');axis.set_size_request(channel_width+12,-1)
            add(self.axis,axis,timeline(start,span=self.prefs['interval']*240,light=self.prefs['theme']==2))
        if not self.launch_ms:self.launch_ms=(time.monotonic()-self.started)*1000
        if rows and self.rendered_term:
            term=self.rendered_term
            def remember():
                if self.search.get_text()==term:self.remember_search(term)
                return False
            GLib.timeout_add(1200,remember)
        keys=[row[0] for row in rows]
        sources=catalog.source_map(keys)
        marks=','.join('?' for _ in keys)
        numbers=dict(self.state.execute(f'select k,n from numbers where k in ({marks})',keys))
        artwork=dict(self.state.execute(f'select k,path from artwork where k in ({marks})',keys))
        families=dict(self.state.execute(f'select preferred,count(*)+1 from folded_channels where preferred in ({marks}) group by preferred',keys))
        self.list.remove_all()
        for row in rows:
            k,name,g,i,url,fav,logo=row
            line=Gtk.ListBoxRow();line.data_row=row
            if self.playing and self.playing[0]==k:style(line,'on')
            star=button('★' if fav else '☆',lambda a=k,b=fav:self.favourite(a,b),'flat','Remove favourite' if fav else 'Add favourite')
            style(star,'star' if fav else 'emptyStar','compact')
            number=numbers.get(k)
            text=label(f'{number}   {name}' if number else name,'channel',True);text.set_tooltip_text(name+'\nRight-click for alternative streams and guide matching.')
            show=shows.get(k)
            source=self.enabled.get(sources.get(k))
            sub=(source['name']+'   /   ' if source else '')+g
            if not self.guide and show:sub+='   ·   Now  '+show[0]+('    /    Next  '+show[6] if show[6] else '')
            desc=label(sub,'muted',True);desc.set_tooltip_text(sub)
            channel=add(box(False,6),star)
            if self.prefs['logos'] and not self.compact:channel.append(self.channel_logo(k,logo,name,artwork))
            titles=add(box(True,2),text,desc);channel.append(titles)
            if self.guide:
                text.set_max_width_chars(1);desc.set_max_width_chars(1)
                channel.set_size_request(channel_width,-1);channel.set_hexpand(False)
                channel.set_overflow(Gtk.Overflow.HIDDEN)
                def details(entry,r=row):
                    sid,_=insights.remap(self.state,r[0],r[3])
                    if entry:self.show_programme(sid,entry,r)
                    else:self.listings(r)
                content=add(box(False,7),channel,timeline(start,show or [],self.prefs['interval']*240,details,self.starred,lambda show,r=row:self.schedule_show(r[3],show,r),indicators(self,k,insights.remap(self.state,k,i)[0]),light=self.prefs['theme']==2))
            elif self.compact:
                desc.set_text(show[0] if show else g)
                content=channel
            else:
                if k in families:
                    expand=style(Gtk.Button(label=f'{families[k]} ▾',valign=Gtk.Align.CENTER),'compact')
                    expand.set_tooltip_text('Show channel versions')
                    expand.connect('clicked',lambda w,r=row:self.expand_versions(w,r))
                    channel.append(expand)
                channel.append(style(button('+',lambda r=row:self.manage(r),'flat','Add to custom group'),'compact'))
                channel.append(style(button('▶',lambda r=row:self.play(r),'flat','Play channel'),'play','compact'))
                content=channel
            line.set_child(content if self.compact else self.quick_row(content,'Channel',k,name))
            line.set_size_request(-1,self.prefs['row_height'])
            self.row_clicks(line,row);self.channel_drag(line,k)
            self.list.append(line)
        if not rows:self.list.append(label('Enable a provider or add a playlist.' if not self.enabled else 'No matches. Clear search or choose All providers.','muted',True))
        self.sync_marks()
        self.jump.set_range(1,max(1,(total+SIZE-1)//SIZE))
        self.jump.set_value(page+1)
        self.position.set_text(f'{page*SIZE+1:,} – {page*SIZE+len(rows):,}   of   {total:,}' if total else '0 channels')
        self.prev.set_sensitive(page>0);self.next.set_sensitive((page+1)*SIZE<total)
        if self.restore:y,gy=self.restore;self.restore=None
        else:gy=None
        # The initial layout may come after the first query, especially on a cold start.
        deadline=time.monotonic()+4
        def position():
            if v!=self.version:return False
            adj=self.view.get_vadjustment()
            groups=self.gscroll.get_vadjustment()
            waiting=(y and adj.get_upper()<=adj.get_page_size()) or (gy and groups.get_upper()<=groups.get_page_size())
            if waiting and time.monotonic()<deadline:return True
            if getattr(self,'seek_key',None):
                for n,r in enumerate(rows):
                    if r[0]==self.seek_key:
                        line=self.list.get_row_at_index(n)
                        adj.set_value(max(0,line.get_allocation().y-80))
                        line.grab_focus()
                        break
                self.seek_key=None
            else:adj.set_value(y)
            if gy is not None:groups.set_value(gy)
            return False
        GLib.timeout_add(50,position)
    def favourite(self,k,fav):
        self.state.execute('delete from fav where k=?' if fav else 'insert or ignore into fav values(?)',(k,))
        self.state.commit();self.update(self.page,True)
    def resume_last(self):self.play(by_key(self.last))
    def controls(self,active):
        for w in (self.rec_button,self.stopbtn,self.pausebtn,self.wide,self.infobtn,self.restartbtn,self.minibtn,self.tunebtn):w.set_visible(active)
        self.compact_btn.set_visible(active)
        self.toolbar()
        self.now_btn.set_visible(active)
        self.changes_btn.set_visible(not active)
        self.resume.set_visible(not active and bool(self.last))
        self.pausebtn.set_label('Pause')
    def toolbar(self):
        for w,key in [(self.restartbtn,'restart'),(self.infobtn,'info'),(self.minibtn,'mini')]:
            w.set_visible(bool(self.playing) and self.prefs['show_'+key])
        self.volume.set_visible(self.prefs['show_volume'])
        if self.compact:
            for w in (self.restartbtn,self.infobtn,self.minibtn,self.volume,self.tunebtn,self.wide):w.set_visible(False)
        self.refresh_seek()

    def layout(self):
        active=bool(self.playing)
        self.screen.set_visible(active)
        self.main.set_visible(not (self.full or self.mini));self.foot.set_visible(not (self.full or self.mini))
        self.refresh.set_visible(not active);self.sources.set_visible(not active)
        self.summary.set_visible(not active)
        self.show_sidebar(not active)
        if active and not self.compact:
            self.split.set_position(self.read('guide_width' if self.guide else 'list_width',720 if self.guide else 410))
            self.screen.set_size_request(200,-1)
    def show_sidebar(self,visible):
        self.side.set_visible(visible)
        if visible:self.top.set_position(self.prefs['sidebar_width'])
    def toggle_sidebar(self):
        self.show_sidebar(not self.side.get_visible())
        if self.playing and self.guide:self.split.set_position(545 if self.side.get_visible() else 640)
    def fullscreen(self):
        if self.guide_overlay:self.guide_overlay.close()
        if self.compact:self.compact_mode()
        if not self.playing:return
        if self.mini and not self.full:return self.picture()
        self.drawer.set_visible(False)
        self.full=not self.full
        if self.full:self.win.fullscreen()
        else:self.win.unfullscreen()
        self.layout();self.reveal();self.player.area.grab_focus()
    def pause(self):
        self.player.pause();self.sync_idle();self.pausebtn.set_label('Play' if self.player.paused else 'Pause');self.reveal()
    def play(self,row,stepping=False,fallback=False,force=False):
        """Request a channel row. Only an explicit force may restart the current stream."""
        if not row:return
        if getattr(self,'capture',None) and not fallback:
            if not force and self.playing and self.playing[0]==row[0]:return
            return self.guard_recording(lambda:self.play(row,stepping,fallback,force))
        if not force:
            if self.resolving and self.target_key==row[0]:return
            if self.playing and self.playing[0]==row[0] and self.player.url:
                if self.resolving and self.manual_switch:
                    self.request+=1;self.resolving=False;self.target_key=None
                    self.zap+=1;self.zap_target=None
                return
        if not stepping:self.zap+=1;self.zap_target=None
        self.request+=1;request=self.request
        self.resolving=True;self.target_key=row[0]
        self.next_group=(self.mode,self.group)
        self.manual_switch=not fallback
        delay=self.prefs['switch_ms']
        if delay and self.playing and not (fallback or force):
            GLib.timeout_add(delay,self.resolve_channel,request,row)
        else:self.resolve_channel(request,row)
    def resolve_channel(self,request,row):
        """Resolve opaque Xtream references off the GTK thread before handing off playback."""
        if request!=self.request:return
        url=row[4]
        if url.startswith('xc:'):
            self.detail.set_text('Opening channel…')
            def resolve():
                try:
                    ref,sid=url.split('/')
                    target=xtream.stream_url(xtream.lookup(ref),sid)
                except Exception:target=None
                later(self.resolved,request,row,target)
            background(resolve)
        else:self.resolved(request,row,url)
    def resolved(self,request,row,url):
        """Discard superseded keyring replies before changing the active channel."""
        if request!=self.request:return
        self.resolving=False
        if not url:
            self.event('Keyring lookup failed')
            if self.player.url and not self.player.pipe:self.stop()
            self.detail.set_text('Unlock your keyring or sign in again under Providers → Add source.')
            self.recovery_bar(self.detail.get_text(),row)
            return
        if self.manual_switch:
            self.primary=row[0];self.tried={row[0]};self.breaks=[]
        if self.capture:self.finish_recording(True)
        self.save_dimensions()
        self.flush_quality()
        self.play_group=self.next_group
        from experience import Drops
        self.drops=Drops()
        if self.manual_switch:self.transition.reset()
        self.playing=row;self.track.set_text(row[1]);self.next_guide=0;self.reveal()
        self.recovery_actions.set_visible(False)
        self.history.clear()
        feed=self.feed_for(row[0])
        self.account=feed['ref'] if feed else self.account
        profile=feed['profile'] if feed else 0
        self.player.profile=list(PROFILES.values())[profile-1] if profile else {}
        self.apply_tracks(False)
        self.paint_meter()
        self.controls(True);self.layout();self.player.play(url,self.account);self.sync_idle();self.player.area.grab_focus()
        if self.zap_target is not None:self.update(self.zap_target//SIZE,True)
        else:self.update(self.page,True)
    def stream_opened(self):
        if not self.playing:return
        from experience import banner
        if not self.player.retries:banner(self)
        else:
            self.drops.frame_base=0
            self.drops.previous=[0,0]
        if self.test_hours in ('8','24') and not self.player.quiet:
            self.start_soak(int(self.test_hours))
            self.test_hours=''
        if self.last and self.last!=self.playing[0]:self.prior=self.last
        self.last=self.playing[0]
        if self.prefs['remember']:
            with contextlib.closing(db('channels')) as channels:
                original=channels.execute('select g from ch where k=?',(self.last,)).fetchone()
            moved=self.state.execute('select destination from placements where k=?',(self.last,)).fetchone()
            if original:self.write('last/Group/'+(moved or original)[0],self.last)
            mode,group=self.play_group
            if mode=='Custom' and group:self.write('last/Custom/'+group,self.last)
            self.group_resume()
        self.reveal()
        self.state.execute('insert or replace into recent values(?,?)',(self.last,time.time()))
        self.state.commit()
        self.recheck_soon()
    def recheck_soon(self):
        generation=self.player.generation
        def refresh_meter():
            if generation==self.player.generation:self.monitor()
            return False
        GLib.timeout_add_seconds(4,refresh_meter)
    def stop(self):
        self.transition.reset();self.banner_box.set_visible(False)
        if self.compact:self.compact_mode()
        self.player.quiet=False
        if self.capture:self.finish_recording(True)
        self.flush_quality()
        self.save_dimensions()
        self.resolving=False;self.request+=1
        if self.mini:self.picture()
        if self.full:self.fullscreen()
        if self.player.pipe:
            self.player.stop();self.recheck_soon()
        else:self.player.stop()
        self.playing=None;self.sync_idle();self.switch_account();self.stats.set_visible(False);self.zap+=1;self.zap_target=None
        previous=by_key(self.last)
        self.track.set_text(previous[1] if previous else 'Choose a channel to play')
        self.controls(False);self.layout();self.detail.set_text('Stopped')
        self.update(self.page,True)
    def close(self,*_):
        """Return True to defer closing for tray mode, active work or recording confirmation."""
        quitting=getattr(self,'quit_requested',False)
        if not quitting and self.tray_ready and self.prefs['hide_close']:
            self.hide_to_tray();return True
        self.quit_requested=False
        if self.capture:
            self.guard_recording(self.exit_relay);return True
        if self.finalising or self.busy:
            if not getattr(self,'closing_pending',False):
                self.closing_pending=True
                self.notice.set_text('Finishing the current recording or library update before quitting…')
                def complete():
                    if self.finalising or self.busy:return True
                    self.closing_pending=False
                    self.exit_relay();return False
                GLib.timeout_add(350,complete)
            return True
        from planner import exit_summary
        warning=exit_summary(self.jobs,self.pending_job,time.time())
        if warning and not getattr(self,'exit_confirmed',False):
            if getattr(self,'exit_dialog',None):
                self.exit_dialog.present();return True
            d,p=self.dialog('Upcoming recordings',490)
            self.exit_dialog=d
            d.connect('close-request',lambda *_:setattr(self,'exit_dialog',None))
            def leave():
                d.close();self.exit_confirmed=True;self.exit_relay()
            add(p,Gtk.Label(label='Relay IPTV must stay open to record. Due within 15 minutes:',wrap=True,xalign=0),
                Gtk.Label(label=warning,wrap=True,xalign=0),
                add(box(False,8),button('Keep open',d.close,'primary'),button('Review calendar',lambda:(d.close(),self.calendar_dialog())),button('Quit anyway',leave)))
            d.present();return True
        if self.local_window:self.local_window.close()
        self.end_soak()
        self.exiting=True
        if self.tray_process:self.tray_process.stdin.close()
        self.flush_quality()
        if self.mini:
            self.write('mini_size',list(self.win.get_default_size()))
            # Let the desktop finish unloading the temporary KWin script.
            from studio import keep_above
            keep_above(os.getpid(),False)
        self.snapshot();self.request+=1;self.player.stop();self.sync_idle(True)
        return False
if __name__=='__main__':
    from manage_install import before_start
    before_start()
    sys.exit(Relay().run(sys.argv))
