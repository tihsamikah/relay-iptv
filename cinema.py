# SPDX-License-Identifier: GPL-3.0-or-later
"""In-player channel browser, number entry and sleep timer."""
import time
from gi.repository import Gtk,Gdk,GLib
from library import query,by_key,SIZE
from widgets import box,add,button,label,scroll,style,background,later
from station import clear
from controls import duration


class Cinema:
    def cinema_init(self):
        self.sleep_end=0;self.digits='';self.osd_serial=0;self.drawer_serial=0
        self.osd=style(label(''),'hud','osd')
        self.osd.set_halign(Gtk.Align.CENTER);self.osd.set_valign(Gtk.Align.START)
        self.osd.set_margin_top(30);self.osd.set_visible(False)
        self.screen.add_overlay(self.osd)
        drawer=style(box(True,8),'hud','drawer')
        drawer.set_halign(Gtk.Align.START);drawer.set_valign(Gtk.Align.FILL)
        drawer.set_margin_start(18);drawer.set_margin_top(18);drawer.set_margin_bottom(18)
        drawer.set_size_request(480,-1)
        self.drawer=drawer;self.drawer_rows=box(True,4)
        self.drawer_find=Gtk.SearchEntry(placeholder_text='Search channels')
        self.drawer_find.connect('search-changed',lambda *_:self.drawer_query(0))
        self.drawer_mode=Gtk.DropDown.new_from_strings(['All channels','Favourites','Recent'])
        self.drawer_mode.connect('notify::selected',lambda *_:self.drawer_query(0))
        add(drawer,add(box(False,8),label('On now & next','title',True),button('Close',self.drawer_close)),
            add(box(False,8),self.drawer_find,self.drawer_mode),scroll(self.drawer_rows))
        drawer.set_visible(False);self.screen.add_overlay(drawer)
        self.screen.set_clip_overlay(drawer,True)
        GLib.timeout_add_seconds(1,self.sleep_check)

    def drawer_close(self):
        self.opening_code=None
        self.drawer_serial+=1;self.drawer.set_visible(False);self.player.area.grab_focus();self.reveal()

    def drawer_open(self):
        self.drawer_find.set_text('')
        self.drawer_mode.set_selected(0)
        self.drawer.set_visible(True)
        # Finish dispatching the shortcut before the input method can see it.
        later(lambda:self.drawer.get_visible() and self.drawer_find.grab_focus())
        self.hud.set_visible(False);self.drawer_query(0)

    def drawer_query(self,page):
        if not self.drawer.get_visible():return
        mode=('All channels','Favourites','Recent')[self.drawer_mode.get_selected()]
        self.drawer_serial+=1;serial=self.drawer_serial;term=self.drawer_find.get_text()
        def play(row):
            self.drawer_close();self.play(row)
        def render(rows,total,index,shows):
            if serial!=self.drawer_serial:return
            clear(self.drawer_rows)
            if index:self.drawer_rows.append(button('Previous',lambda:self.drawer_query(index-1)))
            for row in rows:
                show=shows.get(row[0]);b=button('',lambda r=row:play(r),'flat')
                number=self.number(row[0])
                desc=add(box(True,3),label((str(number)+'   ' if number else '')+row[1],'channel',True))
                if show:
                    desc.append(label('Now   '+show[0],'live',True))
                    if show[6]:desc.append(label('Next   '+show[6],'muted',True))
                else:desc.append(label(row[2],'muted',True))
                b.set_child(desc);self.drawer_rows.append(b)
            if not rows:self.drawer_rows.append(label('No matching channels','muted'))
            if total>(index+1)*SIZE:self.drawer_rows.append(button('More',lambda:self.drawer_query(index+1)))
        def load():
            try:data=query(mode,None,term,page,lambda:serial==self.drawer_serial)
            except Exception:return
            later(render,*data)
        background(load)

    def flash(self,message):
        self.osd_serial+=1;serial=self.osd_serial
        self.osd.set_text(message);self.osd.set_visible(True)
        def hide():
            if serial==self.osd_serial:self.osd.set_visible(False)
            return False
        GLib.timeout_add(1700,hide)

    def number_input(self,digit):
        self.digits=(self.digits+digit)[-6:];digits=self.digits
        self.flash('Channel   '+digits)
        def commit():
            if digits!=self.digits:return False
            self.digits=''
            match=self.state.execute('select k from numbers where n=?',(int(digits),)).fetchone()
            row=by_key(match[0]) if match else None
            if row:self.play(row)
            else:self.flash('Unassigned channel number')
            return False
        GLib.timeout_add(1100,commit)

    def timer_dialog(self):
        d,p=self.dialog('Sleep timer',420)
        def apply(minutes):
            self.sleep_end=time.time()+minutes*60 if minutes else 0
            d.close();self.flash(f'Sleep in {minutes} minutes' if minutes else 'Timer off')
        if self.sleep_end:p.append(label(duration(self.sleep_end-time.time())+' remaining','live'))
        for n in [15,30,60,90,0]:p.append(button(f'{n} minutes' if n else 'Off',lambda x=n:apply(x)))
        p.append(label('Active recordings finish before playback stops.','muted'));d.present()

    def sleep_check(self):
        if self.sleep_end and time.time()>=self.sleep_end and not self.capture:
            self.sleep_end=0
            if self.playing:self.stop()
        return True
