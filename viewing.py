"""Full-screen controls and live playback measurements."""
import contextlib
import time
import insights
from gi.repository import Gtk, Gdk, GLib
from library import db, by_key, query, ROOT, SIZE
from widgets import box, label, add, style, button, background, later, scroll


def fmt(value, suffix='', precision=0):
    return f'{value:.{precision}f}{suffix}' if value >= 0 else '—'


class Viewing:
    def init_video(self):
        self.prior=None
        self.total=0
        self.zap=0
        self.zap_target=None
        self.screen=style(Gtk.Overlay(hexpand=True,vexpand=True),'screen')
        self.screen.set_child(self.player.area)
        self.hud=style(box(True,8,16),'hud')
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
        add(self.hud,add(box(False,10),self.hud_name,self.hud_time),
            self.hud_show,self.hud_progress,
            add(box(False,6),button('‹',lambda:self.step(-1),'','Previous channel'),
                button('›',lambda:self.step(1),'','Next channel'),
                self.hud_pause,button('Last',self.last_channel),self.hud_star,
                button('Favourites',self.quick_favourites),button('Guide',self.open_guide),
                self.hud_status,button('−',lambda:self.adjust_volume(-5)),
                self.hud_sound,button('+',lambda:self.adjust_volume(5)),
                button('Info',self.toggle_stats),button('Exit',self.fullscreen)))
        self.hud.set_visible(False)
        self.screen.add_overlay(self.hud)
        self.stats=style(box(True,7,15),'hud')
        self.stats.set_halign(Gtk.Align.END);self.stats.set_valign(Gtk.Align.START)
        self.stats.set_margin_top(14);self.stats.set_margin_end(14)
        self.stats.set_size_request(270,-1)
        self.stats.set_can_target(False)
        self.stats.append(label('STREAM INFORMATION     /     I','cap'))
        self.metrics={}
        for key in ('Playback','Resolution','Frame rate','Video','Audio','Bitrate','Decoder','Buffer','Dropped frames','Reconnects'):
            value=label('—','channel',True);value.set_xalign(1)
            self.metrics[key]=value
            self.stats.append(add(box(False,8),label(key,'muted'),value))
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

    def motion(self,ctl,x,y):
        if self.pointer!=(x,y):
            self.pointer=(x,y)
            self.reveal()

    def video_tick(self):
        if self.playing:
            if self.stats.get_visible():self.measure()
            if self.full and self.hud.get_visible():self.update_hud()
        return True

    def measure(self):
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
        values=[state,f'{int(width)} × {int(height)}' if min(width,height)>0 else '—',
                fmt(rate,' fps',2),p.text('video-format') or '—',p.text('audio-codec-name') or '—',
                fmt(bitrate/1e6,' Mb/s',2) if bitrate>0 else '—',
                decoder or '—',fmt(buffer,' s',1) if buffer<3600 else '—',
                fmt(p.get('frame-drop-count')),str(getattr(p,'reconnections',0))]
        for w,v in zip(self.metrics.values(),values):w.set_text(v)

    def toggle_stats(self):
        if not self.playing:return
        self.stats.set_visible(not self.stats.get_visible())
        if self.stats.get_visible():self.measure()

    def reveal(self):
        if self.hide_timer:
            GLib.source_remove(self.hide_timer);self.hide_timer=None
        self.screen.set_cursor_from_name('default')
        self.hud.set_visible(self.full)
        if not self.full:
            self.pointer=None;return
        self.update_hud()
        def hide():
            self.hide_timer=None
            if self.full:
                self.hud.set_visible(False)
                self.screen.set_cursor_from_name('none')
                self.player.area.grab_focus()
            return False
        self.hide_timer=GLib.timeout_add(3500,hide)

    def update_hud(self):
        if not self.playing:return
        k,name,g,i,*_=self.playing
        now=time.time()
        if now>=self.next_guide:
            self.show_data=None
            sid,shift=insights.remap(self.state,k,i)
            if sid and (ROOT/'guide.db').exists():
                with contextlib.closing(db('guide')) as c:
                    listings=insights.guide_rows(c,sid,now,now+86400,shift)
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
        self.hud_status.set_text(self.detail.get_text())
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
        draw(0);panel.append(button('Close',d.close));d.present()

    def step(self,delta):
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

    def viewing_key(self,key,state):
        if state&(Gdk.ModifierType.CONTROL_MASK|Gdk.ModifierType.ALT_MASK):return False
        actions={Gdk.KEY_i:self.toggle_stats,Gdk.KEY_g:self.open_guide,Gdk.KEY_l:self.last_channel}
        if self.full or self.player.area.has_focus():
            actions.update({Gdk.KEY_Up:lambda:self.step(1),Gdk.KEY_Down:lambda:self.step(-1),
                            Gdk.KEY_Left:lambda:self.adjust_volume(-5),Gdk.KEY_Right:lambda:self.adjust_volume(5)})
        fn=actions.get(Gdk.keyval_to_lower(key))
        if not fn:return False
        fn();return True
