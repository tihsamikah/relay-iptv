# SPDX-License-Identifier: GPL-3.0-or-later
"""Full-screen controls and live playback measurements."""
import contextlib
import time
import epg, insights
from idle import IdleGuard
from gi.repository import Gtk, Gdk, GLib
from library import db, by_key, query, ROOT, SIZE
from widgets import box, label, add, style, button, background, later, scroll


def fmt(value, suffix='', precision=0):
    return f'{value:.{precision}f}{suffix}' if value >= 0 else '—'


class Viewing:
    def init_video(self):
        self.idle_guard=IdleGuard(self);self.local_active=False
        self.connect('shutdown',lambda *_:self.sync_idle(True))
        self.prior=None
        self.total=0
        self.zap=0
        self.zap_target=None
        self.screen=style(Gtk.Overlay(hexpand=True,vexpand=True),'screen')
        self.screen.set_child(self.player.area)
        from experience import Transition,Drops
        self.guide_overlay=None;self.drops=Drops()
        self.transition=Transition(self)
        self.transition.timer=None
        self.banner_box=style(box(False,14,20),'hud','playback-hud')
        self.banner_box.set_visible(False);self.banner_box.set_valign(Gtk.Align.START)
        self.banner_box.set_can_target(False);self.screen.add_overlay(self.banner_box)
        self.init_studio()
        self.hud=style(box(True,12),'hud','playback-hud')
        self.hud.set_valign(Gtk.Align.END)
        self.hud.set_margin_bottom(22)
        self.hud.set_margin_start(32);self.hud.set_margin_end(32)
        self.hud_name=label('','title',True)
        self.hud_show=label('','',True)
        self.hud_time=label('','live')
        self.hud_status=label('','muted',True)
        self.hud_progress=Gtk.ProgressBar()
        self.hud_sound=button('',self.toggle_mute)
        self.hud_pause=button('Pause',self.pause)
        self.hud_star=button('☆',self.save_playing)
        self.hud_record=button("● Rec",self.record_dialog,"rec")
        self.cards=box(False,8)
        self.rail=Gtk.ScrolledWindow(min_content_height=64,vscrollbar_policy=Gtk.PolicyType.NEVER)
        self.rail.set_child(self.cards);self.rail.set_visible(False)
        self.hud_navigation=add(box(False,8),
            button('‹',lambda:self.step(-1),'','Previous channel'),
            button('›',lambda:self.step(1),'','Next channel'),
            self.hud_pause,self.hud_record,button('Last',self.last_channel),self.hud_star,
            button('Recent',self.carousel),button('Favourites',self.quick_favourites),button('Guide',self.open_guide))
        self.hud_audio=add(box(False,8),self.hud_status,button('−',lambda:self.adjust_volume(-5)),
            self.hud_sound,button('+',lambda:self.adjust_volume(5)),
            button('Info',self.toggle_stats),button('Exit',self.fullscreen))
        self.hud_actions=add(box(False,12),self.hud_navigation,self.hud_audio)
        add(self.hud,self.rail,add(box(False,12),self.hud_name,self.hud_time,
            button('Browse',self.drawer_open),button('Sleep',self.timer_dialog)),self.seek_bar(),
            self.hud_show,self.hud_progress,self.hud_actions)
        self.hud.set_visible(False)
        self.screen.add_overlay(self.hud)
        panel=self.info_panel=box(True,6)
        self.stats=style(Gtk.ScrolledWindow(overlay_scrolling=False,hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True,max_content_height=540),'hud','information')
        self.stats.set_child(panel)
        self.stats.set_halign(Gtk.Align.END);self.stats.set_valign(Gtk.Align.START)
        self.stats.set_margin_top(14);self.stats.set_margin_end(18);panel.set_margin_end(8)
        self.stats.set_size_request(322,-1)
        heading=label('STREAM INFORMATION     /     I','cap')
        self.stats_title=heading;heading.set_margin_bottom(6);panel.append(heading)
        self.metrics={}
        for section,keys in [('VIDEO',('Resolution','Frame rate','Video','Decoder')),
                             ('AUDIO',('Audio','Sample rate','Channels')),
                             ('PERFORMANCE',('Playback','Health','Bitrate','Buffer','Frames','Output drops','Reconnects')),
                             ('THIS SESSION',('Watching time','Availability','Buffering incidents','Total buffering','Longest interruption','Timing warnings','Average bitrate')),
                             ('FRAME DIAGNOSTICS',('Decoder drops','Drops in 60 s','Last drop','Pattern'))]:
            title=label(section,'live');title.set_margin_top(5);panel.append(title)
            for key in keys:
                value=label('—','channel',True);value.set_xalign(1)
                self.metrics[key]=value
                panel.append(add(box(False,10),label(key,'muted'),value))
        panel.append(add(box(False,6),button('Drop history',self.drop_log),button('Reset drops',self.reset_drops)))
        self.graph_title=label('LIVE HISTORY','live')
        self.graph_title.set_margin_top(7)
        panel.append(self.graph_title)
        self.info_graphs=self.playback_graphs(panel,38)
        self.screen.add_overlay(self.stats)
        self.stats.set_visible(False)
        self.hide_timer=None
        self.pointer=None
        self.next_guide=0
        self.show_data=None
        motion=Gtk.EventControllerMotion()
        motion.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        motion.connect('motion',self.motion)
        self.screen.add_controller(motion)
        GLib.timeout_add_seconds(1,self.video_tick)

    def resize_stats(self,*_):
        available=self.screen.get_height()-72
        if self.hud.get_visible():available-=self.hud.get_height()+60
        self.info_panel.set_spacing(3 if available<750 else 6)
        for _,_,area in self.info_graphs:area.set_content_height(30 if available<750 else 42)
        self.stats.set_max_content_height(max(80,available))
        width=round(350*self.prefs['scale']/100)
        self.stats.set_size_request(min(width,max(160,self.screen.get_width()-36)),-1)

    def motion(self,ctl,x,y):
        if self.pointer!=(x,y):
            self.pointer=(x,y)
            self.reveal()

    def sync_idle(self,stopping=False):
        # Hold one desktop idle inhibitor across buffering and stream recovery.
        live=self.playing and self.player.url and not self.player.paused
        self.idle_guard.update(not stopping and self.win.get_visible() and (live or self.local_active))

    def video_tick(self):
        self.media.sync()
        if self.playing and self.prefs['smooth']:
            if not self.transition.timer:self.transition.timer=GLib.timeout_add(40,self.transition.tick)
        elif self.transition.timer:
            GLib.source_remove(self.transition.timer);self.transition.timer=None;self.transition.reset()
        self.sync_idle()
        self.refresh_seek()
        if self.playing:
            self.measure(True)
            if self.full and self.hud.get_visible():self.update_hud()
        return True

    def measure(self,sample=False):
        """Sample live metrics once per timer tick and allow redraws without counting extra samples."""
        p=self.player
        video,audio=p.get('video-bitrate'),p.get('audio-bitrate')
        bitrate=video+max(0,audio) if video>0 else (p.pipe.bitrate if p.pipe else -1)
        width,height=p.get('width'),p.get('height')
        rate=p.get('container-fps')
        if rate<=0:rate=p.get('estimated-vf-fps')
        decoder=p.text('hwdec-current')
        if decoder=='no':decoder='Software'
        elif decoder:decoder=decoder.upper()
        buffer=p.get('demuxer-cache-duration')
        state='Starting'
        if p.paused:state='Paused'
        elif p.wait_until:state='Retrying'
        elif p.pipe:
            if time.monotonic()-p.last_move>2:state='Buffering'
            elif p.previous is not None:state='Playing'
        from experience import window_state
        if sample and p.pipe and p.previous is not None:
            self.drops.sample(time.monotonic(),p.get('frame-drop-count'),p.get('decoder-frame-drop-count'),window_state(self.win))
        dropped=self.drops.count[0]
        frames=self.drops.frame_total+max(0,p.frames-self.drops.frame_base)+dropped
        drop=fmt(dropped)
        if frames and dropped>=0:drop+=f'  ({100*dropped/frames:.2f}%)'
        health=('Stable' if buffer>=2 else 'Low buffer' if buffer>=0 else 'Live') if state=='Playing' else state
        if sample:
            p.session.sample(time.monotonic(),state,bitrate)
            self.history.append((round(max(0,buffer),2),round(max(0,bitrate)/1e6,3),int(max(0,dropped))))
        if not self.stats.get_visible():return
        self.refresh_graphs(self.info_graphs)
        self.resize_stats()
        values=[f'{int(width)} × {int(height)}' if min(width,height)>0 else '—',
                fmt(rate,' fps',2),p.text('video-format') or '—',decoder or '—',
                p.text('audio-codec-name') or '—',fmt(p.get('audio-params/samplerate'),' Hz'),
                p.text('audio-params/channels') or '—',state,health,
                fmt(bitrate/1e6,' Mb/s',2) if bitrate>0 else '—',
                fmt(buffer,' s',1) if buffer<3600 else '—',fmt(frames),drop,str(getattr(p,'reconnections',0))]
        values.extend(p.session.values());values.extend(self.drops.values())
        for w,v in zip(self.metrics.values(),values):w.set_text(v)

    def reset_drops(self):
        from experience import Drops
        self.drops=Drops()
        self.drops.previous=[max(0,int(self.player.get(key))) for key in ('frame-drop-count','decoder-frame-drop-count')]
        self.drops.frame_base=self.player.frames
        self.drops.frame_total=0
        samples=[(buffer,rate,0) for buffer,rate,_ in self.history]
        self.history.clear();self.history.extend(samples)
        self.measure()

    def drop_log(self):
        d,p=self.dialog('Frame drops',510,440)
        from experience import display_rate
        output,decoder=self.drops.minute_counts()
        p.append(label(f'Last 60 s   ·   Output {output}   ·   Decoder {decoder}'))
        p.append(label(f'Display at opening   ·   {display_rate(self.win)}'))
        p.append(Gtk.Label(label='Latest 20 samples with drops. Window focus and display refresh rate are clues. Output drops do not measure packet loss.',wrap=True,xalign=0))
        body=box(True,7)
        for message in self.drops.events:body.append(label(message))
        if not self.drops.events:body.append(label('No drops observed since tune or reset.'))
        add(p,scroll(body),button('Close',d.close));d.present()

    def toggle_stats(self):
        if not self.playing:return
        self.stats.set_visible(not self.stats.get_visible())
        if self.stats.get_visible():self.measure()

    def reveal(self):
        if self.hide_timer:
            GLib.source_remove(self.hide_timer);self.hide_timer=None
        self.screen.set_cursor_from_name('default')
        if self.prefs['large_hud']:self.hud.add_css_class('big')
        else:self.hud.remove_css_class('big')
        if self.guide_overlay or self.drawer.get_visible():
            self.hud.set_visible(False);return
        self.hud.set_visible(self.full)
        if not self.full:self.rail.set_visible(False)
        self.small.set_visible(self.mini)
        if self.mini:
            self.mini_pause.set_label('Play' if self.player.paused else 'Pause')
            self.mini_sound.set_label('Unmute' if self.prefs['muted'] else 'Mute')
        if not self.full and not self.mini:
            self.pointer=None;return
        self.update_hud()
        def hide():
            self.hide_timer=None
            if self.full or self.mini:
                self.small.set_visible(False);self.rail.set_visible(False)
                self.hud.set_visible(False)
                self.screen.set_cursor_from_name('none')
                self.player.area.grab_focus()
            return False
        self.hide_timer=GLib.timeout_add(self.prefs["hud_seconds"]*1000,hide)

    def update_hud(self):
        width=self.screen.get_width()
        needed=sum(w.measure(Gtk.Orientation.HORIZONTAL,-1)[0] for w in (self.hud_navigation,self.hud_audio))
        self.hud_actions.set_orientation(Gtk.Orientation.VERTICAL if width<needed+260 else Gtk.Orientation.HORIZONTAL)
        if self.stats.get_visible():self.resize_stats()
        if not self.playing:return
        k,name,g,i,*_=self.playing
        now=time.time()
        if now>=self.next_guide:
            self.show_data=None
            sid,shift=insights.remap(self.state,k,i)
            if sid and (ROOT/'guide.db').exists():
                with contextlib.closing(db('guide')) as c:
                    listings=epg.resolve(c,self.state,k,i,now,now+86400)
                if listings and listings[0][1]<=now:
                    self.show_data=listings[0][:3]+(listings[1][0] if len(listings)>1 else '',)
            self.next_guide=min(now+30,self.show_data[2]) if self.show_data else now+30
        self.hud_name.set_text(name)
        self.hud_star.set_label('★' if self.state.execute('select 1 from fav where k=?',(k,)).fetchone() else '☆')
        self.hud_progress.set_visible(bool(self.show_data))
        if self.show_data:
            title,a,b,following=self.show_data
            self.hud_time.set_text(f'{max(1,int((b-now+59)//60))} min left')
            self.hud_show.set_text(title+("     /     Next  "+following if following else ""))
            self.hud_progress.set_fraction(max(0,min(1,(now-a)/max(b-a,1))))
        else:
            self.hud_time.set_text(time.strftime('%H:%M'));self.hud_show.set_text(g)
        self.hud_status.set_text(self.rec_status.get_text() if self.capture else self.detail.get_text())
        self.hud_sound.set_label('Muted' if self.prefs['muted'] else f"{self.prefs['volume']}%")
        self.hud_pause.set_label('Play' if self.player.paused else 'Pause')

    def save_playing(self):
        if self.playing:
            k=self.playing[0]
            self.favourite(k,self.state.execute('select 1 from fav where k=?',(k,)).fetchone())
            self.reveal()

    def adjust_volume(self,delta):
        if self.prefs['muted']:self.toggle_mute()
        self.volume.set_value(self.volume.get_value()+delta)
        self.reveal()

    def open_guide(self):
        if self.mini:self.picture()
        if self.full:self.fullscreen()
        if not self.guide:self.toggle_guide()
        else:self.shift(0)

    def last_channel(self):
        row=by_key(self.prior)
        if row:self.play(row)
        else:
            self.detail.set_text('No previous channel yet');self.reveal()

    def quick_favourites(self):
        d,panel=self.dialog('Favourites',460,480)
        items=box(True,4)
        panel.append(scroll(items))
        def choose(row):
            d.close();self.play(row)
        def draw(page):
            while w:=items.get_first_child():items.remove(w)
            rows,total,page,_=query('Favourites',None,'',page,lambda:True)
            if not rows:items.append(label('Use ☆ to save the current channel.','muted'))
            if page:items.append(button('Previous',lambda:draw(page-1)))
            for row in rows:
                b=button('',lambda r=row:choose(r),'flat')
                b.set_child(label(row[1],'',True));items.append(b)
            if (page+1)*SIZE<total:items.append(button('Next',lambda:draw(page+1)))
        draw(0);panel.append(button('Favourite lists',self.fav_menu));panel.append(button('Close',d.close));d.present()

    def step(self,delta):
        if self.playing and self.prefs['only_favourites']:return self.surf(delta)
        if not self.playing or not self.total:return
        pos=self.zap_target
        if pos is None:
            pos=next((self.page*SIZE+n for n,r in enumerate(self.rows) if r[0]==self.playing[0]),
                     self.page*SIZE-(1 if delta>0 else 0))
        pos=(pos+delta)%self.total
        self.zap_target=pos
        page,index=divmod(pos,SIZE)
        self.zap+=1
        serial=self.zap
        mode,group,term=self.mode,self.group,self.search.get_text()
        def select(rows):
            if serial!=self.zap or not self.playing:return
            if index>=len(rows):self.zap_target=None;return
            self.play(rows[index],stepping=True)
        if page==self.page:select(self.rows)
        else:
            def load():
                try:rows=query(mode,group,term,page,lambda:True)[0]
                except Exception:rows=[]
                later(select,rows)
            background(load)
