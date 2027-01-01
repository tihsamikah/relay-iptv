# SPDX-License-Identifier: GPL-3.0-or-later
"""Session-only presentation helpers. No stream URLs, extra players or media files."""
from collections import deque
import time
from gi.repository import Gtk, Gdk, GLib, Graphene
from widgets import label, box, add, style


class Drops:
    """Track counter deltas across mpv restarts without treating a reset as a drop."""
    def __init__(self):
        self.last=None;self.sample_time=0
        self.previous=[0,0]
        self.count=[0,0]
        self.recent=deque(maxlen=120)
        self.events=deque(maxlen=20)
        self.frame_base=self.frame_total=0

    def sample(self,now,output,decoder,window):
        self.sample_time=now
        delta=[0,0]
        for i,value in enumerate((output,decoder)):
            if value<0:continue
            value=int(value)
            delta[i]=value-self.previous[i] if value>=self.previous[i] else value
            self.previous[i]=value
            self.count[i]+=delta[i]
        if any(delta):
            self.last=time.strftime('%H:%M:%S')+' · '+window
            self.events.appendleft(f'{self.last}   ·   output +{delta[0]}   ·   decoder +{delta[1]}')
            self.recent.append((now,*delta))
        while self.recent and now-self.recent[0][0]>=60:self.recent.popleft()

    def minute_counts(self):
        return sum(v for _,v,_ in self.recent),sum(v for _,_,v in self.recent)

    def values(self):
        n=sum(self.minute_counts())
        if not n:streak='Clear'
        elif self.sample_time-self.recent[-1][0]>4:streak='Earlier'
        elif len(self.recent)>=3 and self.sample_time-self.recent[-3][0]<=4:streak='Sustained'
        else:streak='Isolated'
        return [str(self.count[1]),str(n),self.last or '—',streak]


def display_rate(win):
    """Nominal refresh reported by the desktop, in millihertz."""
    surface=win.get_surface()
    monitor=win.get_display().get_monitor_at_surface(surface) if surface else None
    rate=monitor.get_refresh_rate() if monitor else 0
    return f'{rate/1000:.2f} Hz' if rate>0 else 'Unknown'


def window_state(win):
    surface=win.get_surface()
    if not win.get_mapped():return 'Hidden'
    if isinstance(surface,Gdk.Toplevel) and surface.get_state() & Gdk.ToplevelState.MINIMIZED:return 'Minimised'
    return 'Active' if win.is_active() else 'Background'


class Transition:
    """Freeze the last GL paintable during a stall and fade only after moving video."""
    def __init__(self,app):
        self.app=app
        self.cover=Gtk.Picture(can_target=False,can_shrink=True)
        self.cover.set_content_fit(Gtk.ContentFit.FILL)
        self.black=style(box(),'screen')
        self.note=style(label('Buffering…'),'hud','mini')
        self.note.set_halign(Gtk.Align.CENTER);self.note.set_valign(Gtk.Align.CENTER)
        for w in (self.cover,self.black,self.note):
            w.set_can_target(False);w.set_visible(False);app.screen.add_overlay(w)
        self.reset()

    def reset(self):
        if getattr(self,'attenuated',False):self.volume(1)
        self.attenuated=False
        self.since=self.resume=None
        self.live=False;self.pts=None;self.progress=None
        self.cover.set_paintable(None)
        for w in (self.cover,self.black,self.note):w.set_visible(False)

    def volume(self,factor):
        self.app.player.set('volume',self.app.prefs['volume']*factor)
        self.attenuated=factor<1

    def hold(self,now):
        app=self.app
        if not app.prefs['smooth'] or not self.live or self.since is not None:return
        self.since=now
        area=app.player.area
        width,height=area.get_width(),area.get_height()
        if width and height:
            snap=Gtk.Snapshot()
            Gtk.WidgetPaintable.new(area).snapshot(snap,width,height)
            self.cover.set_paintable(snap.to_paintable(Graphene.Size().init(width,height)))
            self.cover.set_opacity(1);self.cover.set_visible(True)

    def tick(self):
        a=self.app;p=a.player;cfg=a.prefs;now=time.monotonic()
        if not a.playing or not cfg['smooth'] or p.paused:
            if self.live or self.since is not None:self.reset()
            return True
        # Sample presentation time only while the optional transition is enabled.
        # Repeated image content with advancing timestamps is normal playback.
        pts=p.get('video-pts') if p.pipe else -1
        if pts<0 and p.pipe:pts=p.get('time-pos')
        moving=pts>=0 and self.pts is not None and pts!=self.pts
        if pts>=0:self.pts=pts
        if moving:
            self.live=True;self.progress=now
        if not self.live:return True
        if self.since is None and now-self.progress>=cfg['stall_ms']/1000:
            self.hold(self.progress)
        if self.since is None:return True
        elapsed=now-self.since
        duration=cfg['fade_ms']/1000
        if moving and self.resume is None and (now-getattr(p,'last_frame',0)<.25 or not a.win.get_mapped()):
            if elapsed<cfg['stall_ms']/1000:self.reset();return True
            self.resume=now
        if elapsed<cfg['stall_ms']/1000:return True
        fade=max(0,1-(now-self.resume)/duration) if self.resume is not None else 1
        if not fade:self.reset();return True
        mode=cfg['transition']
        shade=(0,.55,1)[mode]*min(1,(elapsed-cfg['stall_ms']/1000)/duration)
        self.black.set_visible(shade>0);self.black.set_opacity(shade*fade)
        self.cover.set_opacity(fade)
        self.note.set_visible(cfg['stall_note'] and self.resume is None)
        if cfg['fade_sound'] and (not self.attenuated or self.resume is not None):
            self.volume(1-fade)
        elif not cfg['fade_sound'] and self.attenuated:self.volume(1)
        return True


def banner(app):
    if not app.prefs['banner'] or app.mini or app.player.quiet:
        app.banner_box.set_visible(False);return
    if getattr(app,'banner_timer',None):GLib.source_remove(app.banner_timer)
    panel=app.banner_box
    while child:=panel.get_first_child():panel.remove(child)
    k,name,group,_,_,_,logo,*_=app.playing
    number=app.state.execute('select n from numbers where k=?',(k,)).fetchone()
    if app.prefs['logos']:panel.append(app.channel_logo(k,logo,name))
    text=box(True,5)
    title=label((str(number[0])+'   ' if number else '')+name,'channel',True)
    detail=label('','',True);info=label('','live',True);progress=Gtk.ProgressBar()
    add(text,title,detail,progress,info);panel.append(text)
    until=None
    def paint():
        nonlocal until
        if until is None and app.player.previous is not None:until=time.monotonic()+app.prefs['banner_seconds']
        if not app.playing or app.playing[0]!=k or (until and time.monotonic()>=until):
            panel.set_visible(False);app.banner_timer=None;return False
        app.update_hud()
        detail.set_text(app.hud_show.get_text() or group)
        progress.set_visible(bool(app.show_data));progress.set_fraction(app.hud_progress.get_fraction())
        p=app.player;fps=p.get('container-fps')
        info.set_text('   ·   '.join(x for x in (app.detail.get_text(),f'{fps:.2f} fps' if fps>0 else '',p.text('audio-codec-name')) if x))
        panel.set_visible(not (app.mini or app.stats.get_visible() or app.guide_overlay))
        return True
    paint();app.banner_timer=GLib.timeout_add(500,paint)
