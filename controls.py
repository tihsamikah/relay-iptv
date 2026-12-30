# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared keyboard bindings and RAM timeshift controls."""
from gi.repository import Gtk,Gdk,GLib
from widgets import add,box,button,label,scroll,style

KEYS={
 'General':{'Shortcuts':'F1','Help':'<Control>F1','Settings':'<Control>comma','Find channels':'<Control>f','Select page':'<Control>a','Mute':'m'},
 'Playback':{'Toggle subtitles':'s','Record':'<Control>r','Browse full screen':'b','Sleep timer':'<Control>t','Pause / resume':'space','Restart stream':'r','Stream information':'i','Full screen':'f',
             'Picture in picture':'p','Previous channel':'l','TV guide':'g','Guide over video':'<Shift>g'},
 'Timeshift':{'Rewind':'j','Forward':'k','Go live':'End'},
 'Video focus or full screen':{'Next channel':'Up','Channel back':'Down','Volume up':'Right','Volume down':'Left'}}
BINDINGS={key:Gtk.accelerator_name(*Gtk.accelerator_parse(v)[1:]) for actions in KEYS.values() for key,v in actions.items()}


def display(key):
    return Gtk.accelerator_get_label(*Gtk.accelerator_parse(key)[1:])


def combo(key,state):
    return Gtk.accelerator_name(Gdk.keyval_to_lower(key),state & Gtk.accelerator_get_default_mod_mask())


def restore_bindings(saved):
    # Preserve valid custom keys before filling gaps from older backups.
    result={}
    for name in BINDINGS:
        raw=saved.get(name)
        if not isinstance(raw,str):continue
        ok,key,state=Gtk.accelerator_parse(raw)
        if not ok or reserved(key,state):continue
        value=combo(key,state)
        if value not in result.values():result[name]=value
    for name,value in BINDINGS.items():
        if name in result:continue
        if value in result.values():
            value=next(v for i in range(1,36)
                       if (v:=combo(Gdk.KEY_F1+i-1,Gdk.ModifierType.CONTROL_MASK)) not in result.values())
        result[name]=value
    return result


def reserved(key,state):
    return (key in (Gdk.KEY_Escape,Gdk.KEY_Return,Gdk.KEY_Tab,Gdk.KEY_ISO_Left_Tab,
                    Gdk.KEY_KP_Enter,Gdk.KEY_Menu) or not Gdk.keyval_name(key)
            or (key==Gdk.KEY_F10 and state&Gdk.ModifierType.SHIFT_MASK)
            or (Gdk.KEY_0<=key<=Gdk.KEY_9 and not state & Gtk.accelerator_get_default_mod_mask()))


def duration(seconds):
    m,s=divmod(round(max(0,seconds)),60)
    return f'{m:02}:{s:02}'


class Controls:
    def shortcuts(self):
        d,p=self.dialog('Keyboard shortcuts',550,620)
        find=Gtk.SearchEntry(placeholder_text='Find an action or key')
        note=label('Click a key, then press its replacement. Esc cancels.','muted')
        items=box(True,5);rows=[];pending=[]
        draft=self.bindings.copy()
        def refresh(*_):
            term=find.get_text().casefold()
            for section,heading,group in rows:
                visible=False
                for name,line,b in group:
                    key=display(draft[name])
                    b.set_label('Press a key…' if name in pending else key)
                    match=term in f'{section} {name} {key}'.casefold()
                    line.set_visible(match);visible |= match
                heading.set_visible(visible)
        def choose(name):
            pending[:]=[name];refresh()
        for section,actions in KEYS.items():
            heading=label(section.upper(),'cap');heading.set_margin_top(8);items.append(heading)
            group=[];rows.append((section,heading,group))
            for name in actions:
                b=button('',lambda n=name:choose(n));b.set_size_request(120,-1)
                line=add(box(False,8),label(name,'',True),b)
                group.append((name,line,b));items.append(line)
        def capture(ctrl,key,code,state):
            if not pending:return False
            if key==Gdk.KEY_Escape:
                pending.clear();refresh();return True
            if Gdk.keyval_name(key) in ('Shift_L','Shift_R','Control_L','Control_R','Alt_L','Alt_R','Super_L','Super_R'):return True
            value=combo(key,state)
            conflict=next((k for k,v in draft.items() if v==value and k!=pending[0]),None)
            if conflict:note.set_text('Already assigned to '+conflict);return True
            if reserved(key,state):
                note.set_text('Reserved for navigation. Choose another key.');return True
            draft[pending.pop()]=value;note.set_text('Choose Save to apply your bindings.');refresh();return True
        ctl=Gtk.EventControllerKey();ctl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        ctl.connect('key-pressed',capture);d.add_controller(ctl)
        def reset():
            draft.update(BINDINGS);pending.clear();refresh()
        def save():
            self.bindings=draft;self.write('bindings',draft);self.key_hints();d.close()
        find.connect('search-changed',refresh)
        add(p,find,note,scroll(items),label('Full screen   ·   0–9 enters an assigned channel number.','muted'),label('Esc exits a view or cancels editing. Enter confirms an edit or search.','muted'),
            add(box(False,8),button('Restore defaults',reset),label('','',True),button('Cancel',d.close),button('Save',save,'primary')))
        refresh();d.present()

    def key_hints(self):
        self.update_speaker()
        self.search.set_placeholder_text('Search channels   ·   '+display(self.bindings['Find channels']))
        for w,name in [(self.wide,'Full screen'),(self.minibtn,'Picture in picture'),(self.infobtn,'Stream information'),(self.restartbtn,'Restart stream')]:
            w.set_tooltip_text(name+'  ·  '+display(self.bindings[name]))
        self.stats_title.set_text('STREAM INFORMATION    /    '+display(self.bindings['Stream information']))

    def key_released(self,ctl,key,code,state):
        if getattr(self,'opening_code',None)==code:self.opening_code=None

    def key(self,ctl,key,code,state):
        if getattr(self,'guide_overlay',None):
            if code==getattr(self,'opening_code',None):return True
            if key==Gdk.KEY_Escape or combo(key,state)==self.bindings['Guide over video']:
                self.guide_overlay.close();return True
            return False
        if self.drawer.get_visible():
            if key==Gdk.KEY_Escape:self.drawer_close();return True
            if code==getattr(self,'opening_code',None):return True
            if key==Gdk.KEY_Down and isinstance(self.win.get_focus(),Gtk.Editable):
                return self.drawer_rows.child_focus(Gtk.DirectionType.TAB_FORWARD)
            return False
        if key==Gdk.KEY_Escape and self.stats.get_visible():
            self.toggle_stats();return True
        if key==Gdk.KEY_Escape and (self.mini or self.full):
            (self.picture if self.mini else self.fullscreen)();return True
        value=combo(key,state)
        name=next((k for k,v in self.bindings.items() if v==value),None)
        if name=='Shortcuts':self.shortcuts();return True
        if name=='Help':self.help_centre();return True
        if key==Gdk.KEY_Menu or (key==Gdk.KEY_F10 and state&Gdk.ModifierType.SHIFT_MASK):
            focus=self.win.get_focus()
            line=focus.get_ancestor(Gtk.ListBoxRow) if focus else None
            if line and hasattr(line,'data_row'):
                self.context_menu(line,line.data_row,24,line.get_height()//2);return True
        if isinstance(self.win.get_focus(),Gtk.Editable):return False
        if key==Gdk.KEY_Escape and self.mark_mode:self.select_toggle();return True
        if name=='Select page' and self.rows and not (self.full or self.mini):
            self.mark_mode=True;self.marked.update({r[0]:r[1] for r in self.rows});self.sync_marks();return True
        actions={'Mute':self.toggle_mute,'Settings':self.options}
        if not (self.full or self.mini):actions['Find channels']=self.search.grab_focus
        if self.full and not name and not state & Gtk.accelerator_get_default_mod_mask():
            char=chr(Gdk.keyval_to_unicode(key))
            if char in '0123456789':self.number_input(char);return True
        if self.playing:
            actions.update({'Toggle subtitles':self.toggle_subtitles,'Record':self.record_dialog,'Sleep timer':self.timer_dialog})
            if not self.mini:actions['Guide over video']=self.overlay_guide
            if self.full:actions['Browse full screen']=self.drawer_open
            actions.update({'Full screen':self.fullscreen,'Pause / resume':self.pause,
                'Picture in picture':self.picture,'Restart stream':self.restart,'Stream information':self.toggle_stats,
                'TV guide':self.open_guide,'Previous channel':self.last_channel,
                'Go live':lambda:self.seek(None),'Rewind':lambda:self.seek(-self.prefs['back']),
                'Forward':lambda:self.seek(self.prefs['forward'])})
            if self.full or self.player.area.has_focus():
                actions.update({'Next channel':lambda:self.step(1),'Channel back':lambda:self.step(-1),
                    'Volume up':lambda:self.adjust_volume(5),'Volume down':lambda:self.adjust_volume(-5)})
        if name not in actions:return False
        if name in ('Browse full screen','Guide over video'):self.opening_code=code
        actions[name]();return True

    def seek(self,delta):
        span=self.player.seek_range()
        if not span:return
        self.player.seek_to(span[2] if delta is None else span[1]+delta,delta is None)
        self.pausebtn.set_label('Play' if self.player.paused else 'Pause')
        self.reveal()

    def seek_bar(self):
        scale=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,1,1)
        scale.set_hexpand(True);scale.set_draw_value(False)
        start=label('','num');lag=label('','live')
        row=add(box(False,8),button('−30 s',lambda:self.seek(-self.prefs['back']),'compact'),start,scale,lag,
                button('+30 s',lambda:self.seek(self.prefs['forward']),'compact'),button('Go Live',lambda:self.seek(None),'compact'))
        row.set_margin_start(10);row.set_margin_end(10);row.set_margin_top(5)
        def drag(_,kind,value):
            self.player.seek_to(value);self.reveal();return True
        def hover(_,x,y):
            span=self.player.seek_range()
            if not span:return
            a,pos,b=span
            delay=(1-min(1,max(0,x/max(1,scale.get_width()))))*(b-a)
            import time
            scale.set_tooltip_text(time.strftime('%H:%M:%S',time.localtime(time.time()-delay-self.player.target))+'   −'+duration(delay))
        motion=Gtk.EventControllerMotion();motion.connect('motion',hover);scale.add_controller(motion)
        wheel=Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL|Gtk.EventControllerScrollFlags.DISCRETE)
        def roll(_,dx,dy):
            self.seek(self.prefs['forward'] if dy<0 else -self.prefs['back']);return True
        wheel.connect('scroll',roll);scale.add_controller(wheel)
        row.memory=label('','num');row.append(row.memory)
        row.backward=row.get_first_child();row.forward=lag.get_next_sibling()
        scale.connect('change-value',drag)
        row.set_visible(False);self.seek_bars.append((row,start,scale,lag))
        return row

    def refresh_seek(self):
        span=self.player.seek_range() if self.playing and self.prefs['show_seek'] else None
        for row,start,scale,lag in self.seek_bars:
            row.set_visible(bool(span))
            if not span:continue
            a,pos,b=span
            row.backward.set_label(f"−{self.prefs['back']} s")
            row.forward.set_label(f"+{self.prefs['forward']} s")
            row.memory.set_text(self.buffer_info())
            start.set_text('−'+duration(b-a))
            scale.set_range(a,max(a+1,b));scale.set_value(min(b,max(a,pos)))
            lag.set_text('LIVE' if b-pos<2 and not self.player.paused else '−'+duration(b-pos))
            row.set_tooltip_text(f'RAM only · {self.player.budget} MiB packet budget · {duration(b-a)} available')

    def buffer_info(self):
        import json
        p=self.player
        try:
            stats=json.loads(p.text('demuxer-cache-state'))
            used=stats['total-bytes']/1048576
            rate=p.pipe.bitrate
            free=max(0,p.budget-used)
            available=max(0,p.minutes*60-(stats.get('cache-duration',0)-p.target))
            capacity=duration(min(available,free*8388608/rate)) if rate>0 else '—'
            warning='  ·  Rolling' if free<p.budget*.1 else '  ·  ~'+capacity+' free'
            return f'{used:.0f}/{p.budget} MiB'+warning
        except (KeyError,TypeError,ValueError,AttributeError):return ''
