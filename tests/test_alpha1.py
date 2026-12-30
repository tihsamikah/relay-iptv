# SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop and library regression tests for 1.0 Alpha 1."""
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
import gi
gi.require_version('Gtk','4.0')
from gi.repository import GLib
from idle import IdleGuard
from viewing import Viewing
from insights import guide_rows


class InhibitionTests(unittest.TestCase):
    def setUp(self):
        self.app=Mock()
        self.bus=self.app.get_dbus_connection.return_value
        self.bus.call_finish.return_value=GLib.Variant('(u)',(12,))
        self.guard=IdleGuard(self.app)

    def test_one_request_through_recovery(self):
        self.guard.update(True)
        self.guard.update(True)
        self.guard.ready(self.bus,None)
        self.guard.update(True)
        self.assertEqual(self.bus.call.call_count,1)
        self.guard.update(False)
        self.guard.update(False)
        self.assertEqual(self.bus.call.call_count,2)
        self.assertEqual(self.bus.call.call_args.args[3:5],('UnInhibit',GLib.Variant('(u)',(12,))))

    def test_pause_before_reply(self):
        self.guard.update(True)
        self.guard.update(False)
        self.guard.ready(self.bus,None)
        self.assertEqual(self.guard.cookie,0)
        self.assertEqual(self.bus.call.call_args.args[3],'UnInhibit')

    def test_gtk_fallback(self):
        self.app.get_dbus_connection.return_value=None
        self.app.inhibit.return_value=42
        self.guard.update(True)
        self.guard.update(False)
        self.app.uninhibit.assert_called_once_with(42)

    def test_window_and_playback_state(self):
        player=SimpleNamespace(url='live',paused=False,pipe=None)
        app=SimpleNamespace(playing=True,player=player,win=Mock(),idle_guard=Mock(),local_active=False)
        app.win.get_visible.return_value=True
        def check(expected,stopping=False):
            Viewing.sync_idle(app,stopping)
            app.idle_guard.update.assert_called_with(expected)
        check(True)
        player.paused=True
        check(False)
        app.local_active=True
        check(True)
        check(False,True)
        app.win.get_visible.return_value=False
        check(False)


class GuideTests(unittest.TestCase):
    def test_now_and_next_does_not_truncate_full_guide(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table epg(id,start,stop,title)')
        db.executemany("insert into epg values('a',?,?,?)",[(i,i+10,str(i)) for i in range(0,100,10)])
        full=guide_rows(db,'a',70,160,60)
        self.assertEqual(len(full),9)
        self.assertEqual(guide_rows(db,'a',70,160,60,now_next=True),full[:2])
