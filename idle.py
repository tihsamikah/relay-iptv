# SPDX-License-Identifier: GPL-3.0-or-later
"""Hold a session-scoped screensaver request only while watching video."""
import time
from gi.repository import Gio, GLib, Gtk

SERVICE='org.freedesktop.ScreenSaver'
TARGET=(SERVICE,'/ScreenSaver',SERVICE)
REASON='Watching TV in Relay IPTV'


class IdleGuard:
    def __init__(self,app):
        self.app=app
        self.cookie=0
        self.bus=None
        self.pending=False
        self.wanted=False
        self.retry=0

    def update(self,wanted):
        """Reconcile playback demand with the current desktop idle inhibitor."""
        self.wanted=bool(wanted)
        if not wanted:
            if self.cookie:
                if self.bus:
                    self.bus.call(*TARGET,'UnInhibit',GLib.Variant('(u)',(self.cookie,)),
                                  None,Gio.DBusCallFlags.NONE,3000,None,None)
                else:self.app.uninhibit(self.cookie)
                self.cookie=0
                self.bus=None
            return
        if self.pending or self.cookie or time.monotonic()<self.retry:return
        bus=self.app.get_dbus_connection()
        if not bus:return self.fallback()
        self.pending=True
        bus.call(*TARGET,'Inhibit',GLib.Variant('(ss)',('Relay IPTV',REASON)),
                 GLib.VariantType.new('(u)'),Gio.DBusCallFlags.NONE,3000,None,self.ready)

    def ready(self,bus,result):
        self.pending=False
        try:self.cookie=bus.call_finish(result).unpack()[0]
        except GLib.Error:
            if self.wanted:self.fallback()
            return
        self.bus=bus
        # A pause or stop can arrive before the session bus replies.
        if not self.wanted:self.update(False)

    def fallback(self):
        self.cookie=self.app.inhibit(self.app.win,Gtk.ApplicationInhibitFlags.IDLE,REASON)
        if not self.cookie:self.retry=time.monotonic()+30
