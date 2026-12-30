# SPDX-License-Identifier: GPL-3.0-or-later
"""Playback controls and single-window picture in picture."""
import os
import subprocess
import tempfile
from collections import deque
from gi.repository import Gtk, GLib
from library import by_key
from widgets import add, box, button, label, scroll, style, background
from tuning import CHOICES, PROFILES, LIMITS


def keep_above(pid, enabled):
    # KWin owns stacking on Wayland. Limit the temporary script to our PID
    # and exact caption. Preserve an existing user keep-above setting.
    if 'KDE' not in os.getenv('XDG_CURRENT_DESKTOP','').upper():return
    name=f'relay-pip-{pid}'
    def call(path,method,*args):
        return subprocess.check_output(['qdbus6','org.kde.KWin','/Scripting'+path,
            'org.kde.kwin.'+method,*args],timeout=3,stderr=subprocess.DEVNULL,text=True).strip()
    try:
        call('','Scripting.unloadScript',name)
        if not enabled:return
        with tempfile.NamedTemporaryFile(mode='w',suffix='.js') as script:
            script.write("""
            for (const win of workspace.windowList()) {
                if (win.pid !== %d || win.caption !== "Relay IPTV · Picture in Picture") continue;
                const old = win.keepAbove;
                win.keepAbove = true;
                win.captionChanged.connect(function() {
                    if (win.caption === "Relay IPTV") win.keepAbove = old;
                });
            }
            """ % pid)
            script.flush()
            sid=int(call('','Scripting.loadScript',script.name,name))
            if sid>=0:call('/Script'+str(sid),'Script.run')
    except (OSError,ValueError,subprocess.SubprocessError):
        pass


class Studio:
    def init_studio(self):
        self.mini=False
        self.target_key=None
        self.resolving=False
        self.history=deque(maxlen=180)
        self.events=deque(maxlen=20)
        self.mini_pause=button('Pause',self.pause)
        self.mini_sound=button('Mute',self.toggle_mute)
        self.small=style(add(box(False,5),self.mini_pause,self.mini_sound,
            button('Return',self.picture)),'hud','mini')
        self.small.set_valign(Gtk.Align.END);self.small.set_halign(Gtk.Align.CENTER)
        self.small.set_margin_bottom(12)
        self.small.set_visible(False);self.screen.add_overlay(self.small)

    def picture(self):
        if self.compact:self.compact_mode()
        if not self.playing:return
        self.mini=not self.mini
        if self.mini:
            self.previous_window=(*self.win.get_default_size(),self.win.is_maximized(),self.full,
                                  self.side.get_visible(),self.split.get_position(),self.stats.get_visible())
            if self.full:self.fullscreen()
            self.win.unmaximize()
            self.win.set_title('Relay IPTV · Picture in Picture')
            self.stats.set_visible(False)
            self.win.set_size_request(300,170)
            size=self.read('mini_size',[480,270])
        else:
            self.write('mini_size',list(self.win.get_default_size()))
            w,h,maximized,full,side,divider,stats=self.previous_window
            size=w,h
            self.win.set_title('Relay IPTV')
            self.win.set_size_request(880,560)
            self.stats.set_visible(stats)
        self.layout();self.reveal()
        self.win.set_default_size(*size)
        if not self.mini:
            self.show_sidebar(side);self.split.set_position(divider)
            if maximized:self.win.maximize()
            if full:self.fullscreen()
        mini=self.mini
        def settle():
            if self.mini==mini:
                if mini:self.win.set_default_size(*size)
                background(lambda:keep_above(os.getpid(),mini))
            return False
        GLib.timeout_add(250,settle)
        self.player.area.grab_focus()

    def restart(self):
        if self.playing:self.play(self.playing,force=True)

    def user_stop(self):
        if self.capture:return self.guard_recording(self.stop)
        if not self.prefs['confirm_stop']:return self.stop()
        d,p=self.dialog('Stop playback?',340)
        def confirm():
            d.close();self.stop()
        p.append(add(box(False,8),button('Keep watching',d.close),button('Stop',confirm,'primary')))
        d.present()

    def group_resume(self):
        key=self.read('last/'+self.mode+'/'+self.group) if self.group and self.prefs['remember'] else None
        row=None
        if key and self.mode in ('Group','Custom'):
            from contextlib import closing
            from library import db,selection
            with closing(db('channels')) as channels:
                fields,sql,_,args=selection(channels,self.mode,self.group,'')
                row=channels.execute(fields+sql+' and ch.k=? limit 1',(*args,key)).fetchone()
        self.group_btn.set_visible(bool(row))
        if row:self.group_btn.set_tooltip_text('Last in group · '+row[1])
        return row

    def carousel(self):
        while child:=self.cards.get_first_child():self.cards.remove(child)
        rows=[by_key(k) for k, in self.state.execute('select k from recent order by t desc limit 16')]
        for row in rows:
            if not row:continue
            b=button('',lambda r=row:self.play(r),'active' if row[0]==self.playing[0] else '')
            title=label(row[1],'channel',True);title.set_max_width_chars(20)
            b.set_child(title);b.set_size_request(158,-1);b.set_tooltip_text(row[1])
            self.cards.append(b)
        self.rail.set_visible(not self.rail.get_visible())
        self.reveal()

    def apply_tracks(self,live=True):
        """Resolve the channel override before each tune. Live changes also update the running player."""
        from session_stats import track_options
        if not self.playing:return
        override=self.read('subtitle/'+self.playing[0])
        self.player.tracks=track_options(self.read('track_defaults',{}),override)
        if live and self.player.pipe:
            for key,value in self.player.tracks.items():self.player.set(key,value)

    def toggle_subtitles(self):
        if not self.playing:return
        enabled=self.player.tracks.get('sid')=='no'
        self.write('subtitle/'+self.playing[0],enabled)
        self.apply_tracks()
        if enabled and self.player.pipe:
            ids=[self.player.text(f'track-list/{i}/id') for i in range(int(self.player.get('track-list/count')))
                 if self.player.text(f'track-list/{i}/type')=='sub']
            if not ids:self.flash('No subtitle track available');return
            if self.player.text('sid') in ('no','auto',''):self.player.set('sid',ids[0])
        self.flash('Subtitles on' if enabled else 'Subtitles off')

    def track_settings(self):
        from session_stats import languages
        d,p=self.dialog('Subtitles and audio',510,445)
        saved=self.read('track_defaults',{})
        enabled=Gtk.Switch(active=saved.get('enabled',False))
        add(p,add(box(False,10),label('Automatic subtitles by default','',True),enabled))
        channel=self.playing[0] if self.playing else None
        if channel:
            override=Gtk.DropDown.new_from_strings(['Use default','Off','Automatic'])
            override.set_selected((None,False,True).index(self.read('subtitle/'+channel)))
            add(p,add(box(False,8),label(self.playing[1],'channel',True),override))
        fields={}
        for key,name in [('audio','Audio languages'),('sub','Subtitle languages')]:
            fields[key]=Gtk.Entry(text=saved.get(key,''),placeholder_text='eng, fra')
            p.append(add(box(False,10),label(name,'',True),fields[key]))
        note=Gtk.Label(label='Enter preferred languages in order. Leave blank for automatic selection. Audio preferences apply on the next tune.',wrap=True,xalign=0)
        def save():
            try:values={key:languages(w.get_text()) for key,w in fields.items()}
            except ValueError as e:note.set_text(str(e));return
            self.write('track_defaults',dict(values,enabled=enabled.get_active()))
            if channel:self.write('subtitle/'+channel,(None,False,True)[override.get_selected()])
            self.apply_tracks();d.close()
        add(p,note,add(box(False,10),label('','',True),button('Cancel',d.close),button('Save',save,'primary')))
        d.present()

    def advanced(self):
        d,panel=self.dialog('Playback',510,610)
        body=box(True,9);panel.append(scroll(body))
        fields={};tracks={}
        def row(title,w):
            body.append(add(box(False,10),label(title,'',True),w))
        body.append(button('Subtitles and preferred languages',self.track_settings))
        presets=Gtk.DropDown.new_from_strings([*PROFILES,'Custom'])
        row('Profile',presets)
        for key,(title,values) in CHOICES.items():
            fields[key]=w=Gtk.DropDown.new_from_strings(values)
            w.set_selected(self.prefs[key]);row(title,w)
        for key,title,limits in [('buffer','Initial buffer (s)',(2,60,1)),
                                 ('audio_ms','Audio delay (ms)',(*LIMITS['audio_ms'],25)),
                                 ('switch_ms','Channel switch delay (ms)',(*LIMITS['switch_ms'],50))]:
            fields[key]=w=Gtk.SpinButton.new_with_range(*limits)
            w.set_value(self.prefs[key]);row(title,w)
        for key,title in [('adaptive','Learn RAM buffer per channel'),('confirm_stop','Confirm Stop')]:
            fields[key]=w=Gtk.Switch(active=self.prefs[key],valign=Gtk.Align.CENTER);row(title,w)
        body.append(label('Buffer changes apply on the next load or rebuffer.','muted'))
        def select():
            i=presets.get_selected()
            if i>=len(PROFILES):return
            for k,v in list(PROFILES.values())[i].items():
                w=fields[k]
                if k in CHOICES:w.set_selected(v)
                elif isinstance(w,Gtk.Switch):w.set_active(v)
                else:w.set_value(v)
        presets.set_selected(next((i for i,p in enumerate(PROFILES.values())
                                  if all(self.prefs[k]==v for k,v in p.items())),len(PROFILES)))
        changing=False
        def apply_profile(*args):
            nonlocal changing
            if changing:return
            changing=True
            try:select()
            finally:changing=False
        presets.connect('notify::selected',apply_profile)
        def custom(*_):
            if not changing:presets.set_selected(len(PROFILES))
        for k in PROFILES['Balanced']:
            fields[k].connect('notify::'+('selected' if k in CHOICES else 'active' if k=='adaptive' else 'value'),custom)
        player=self.player
        generation=player.generation
        if player.pipe:
            body.append(label('CURRENT STREAM','cap'))
            for kind,key,title in [('audio','aid','Audio track'),('sub','sid','Subtitles')]:
                ids=['auto','no'];names=['Automatic','Off']
                for i in range(int(player.get('track-list/count'))):
                    path=f'track-list/{i}/'
                    if player.text(path+'type')!=kind:continue
                    ident=player.text(path+'id')
                    ids.append(ident)
                    names.append(ident+' · '+(player.text(path+'lang') or player.text(path+'codec') or kind)[:15])
                if len(ids)==2:continue
                w=Gtk.DropDown.new_from_strings(names)
                current=player.text(key)
                w.set_selected(ids.index(current) if current in ids else 0)
                if key=='sid':
                    names.insert(0,'Use default');ids.insert(0,None)
                    w=Gtk.DropDown.new_from_strings(names)
                    w.set_selected((None,True,False).index(self.read('subtitle/'+self.playing[0])))
                tracks[key]=(w,ids,w.get_selected());row(title,w)
        def save():
            for k,w in fields.items():
                self.prefs[k]=(w.get_selected() if k in CHOICES else w.get_active()
                               if isinstance(w,Gtk.Switch) else w.get_value_as_int())
            self.prefs['hardware']=self.prefs['decoder']!=2
            self.write('options',self.prefs);player.configure()
            if generation==player.generation:
                for key,(w,ids,initial) in tracks.items():
                    if initial==w.get_selected():continue
                    track=ids[w.get_selected()]
                    if key=='sid':
                        self.write('subtitle/'+self.playing[0],None if track is None else track!='no')
                        self.apply_tracks()
                        if track in (None,'auto','no'):continue
                    player.set(key,track)
            d.close()
        panel.append(add(box(False,8),button('Diagnostics',self.diagnostics),label('','',True),
                         button('Cancel',d.close),button('Apply',save,'primary')))
        d.present()
