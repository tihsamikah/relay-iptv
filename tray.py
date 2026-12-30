# SPDX-License-Identifier: GPL-3.0-or-later
"""Plasma indicator. GTK 3 lives in a helper isolated from the GTK 4 player."""
import json
import time
import sys
import os
import subprocess
from pathlib import Path


def indicator():
    import gi
    gi.require_version('Gtk','3.0')
    gi.require_version('AyatanaAppIndicator3','0.1')
    from gi.repository import Gtk,GLib,AyatanaAppIndicator3 as AI
    icon=AI.Indicator.new('relay-iptv',str(Path(__file__).with_name('relay.svg')),AI.IndicatorCategory.APPLICATION_STATUS)
    menu=Gtk.Menu()
    heading=Gtk.MenuItem(label='Relay IPTV')
    heading.set_sensitive(False);menu.append(heading)
    for action,title in [('show','Open Relay IPTV'),('hide','Minimise to tray'),('pause','Pause / resume'),
                         ('mute','Mute / unmute'),('record','Recording controls'),('library','Recordings'),('quit','Quit Relay IPTV')]:
        item=Gtk.MenuItem(label=title)
        item.connect('activate',lambda _,key=action:print(key,flush=True));menu.append(item)
    menu.show_all();icon.set_menu(menu);icon.set_status(AI.IndicatorStatus.ACTIVE)
    def read(*_):
        line=sys.stdin.readline()
        if not line:Gtk.main_quit();return False
        title,recording=json.loads(line)
        heading.set_label(title);icon.set_title(title)
        icon.set_icon_full('media-record' if recording else str(Path(__file__).with_name('relay.svg')),title)
        return True
    icon.connect('connection-changed',lambda _,connected:print('ready' if connected else 'offline',flush=True))
    GLib.io_add_watch(sys.stdin,GLib.IO_IN|GLib.IO_HUP,read)
    if icon.get_property('connected'):print('ready',flush=True)
    Gtk.main()


class Desktop:
    def init_desktop(self):
        from gi.repository import GLib
        self.tray_process=None;self.tray_ready=False;self.tray_failed=False
        self.exiting=False;self.last_tray=None
        GLib.timeout_add_seconds(2,self.tray_tick)
        self.tray_tick()

    def tray_tick(self):
        from widgets import background,later
        if self.exiting:return False
        if not self.prefs['tray']:
            if self.tray_process:self.tray_process.stdin.close();self.tray_process=None
            self.tray_ready=False
            return True
        if self.tray_failed:return True
        if not self.tray_process:
            try:
                proc=subprocess.Popen([sys.executable,__file__],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL,text=True,bufsize=1)
            except OSError:
                self.tray_failed=True;return True
            self.tray_process=proc;self.last_tray=None
            def receive():
                for line in proc.stdout:later(self.tray_action,proc,line.strip())
                proc.wait();later(self.tray_action,proc,'ended')
            background(receive)
        title=self.playing[1] if self.playing else 'Relay IPTV'
        if self.playing:
            if self.next_guide<=time.time():self.update_hud()
            if self.show_data:title+='   ·   '+self.show_data[0]
        if self.capture:title='● REC   '+title
        state=(title[:110],bool(self.capture))
        if self.last_tray!=state:
            try:
                self.tray_process.stdin.write(json.dumps(state)+'\n');self.tray_process.stdin.flush()
                self.last_tray=state
            except (OSError,ValueError):pass
        return True

    def tray_action(self,proc,action):
        if self.exiting or proc is not self.tray_process:return
        if action in ('ready','offline','ended'):
            self.tray_ready=action=='ready'
            if action=='ended':self.tray_process=None;self.tray_failed=True
            if not self.tray_ready and not self.win.get_visible():self.win.present()
            return
        if action=='hide':self.hide_to_tray()
        elif action=='quit':self.exit_relay()
        elif action=='mute':self.toggle_mute()
        elif action=='pause' and self.playing:self.pause()
        elif action in ('show','record','library'):
            self.resume_sound()
            self.win.present()
            if action=='record':self.record_dialog()
            if action=='library':self.recordings()

    def resume_sound(self):
        if self.player.quiet:
            self.player.quiet=False
            self.player.set('mute','yes' if self.prefs['muted'] or self.local_window else 'no')

    def hide_to_tray(self):
        if not self.tray_ready:
            self.notice.set_text('Tray unavailable. Minimising normally.');self.win.minimize();return
        self.win.set_visible(False)

    def exit_relay(self):
        if self.capture:return self.guard_recording(self.exit_relay)
        self.quit_requested=True;self.win.close()

    def startup_file(self):
        return Path(os.getenv('XDG_CONFIG_HOME') or Path.home()/'.config')/'autostart'/'io.local.RelayIPTV.desktop'

    def set_startup(self,enabled):
        from portable import private_file
        file=self.startup_file()
        if not enabled:
            file.unlink(missing_ok=True);return
        file.parent.mkdir(parents=True,exist_ok=True)
        with private_file(file) as out:
            out.write('[Desktop Entry]\nType=Application\nName=Relay IPTV\nExec=/usr/bin/python "'+
                      str(Path(__file__).with_name('relay.py'))+'"\nTerminal=false\n')


if __name__=='__main__':indicator()
