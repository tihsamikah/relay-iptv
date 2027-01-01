# SPDX-License-Identifier: GPL-3.0-or-later
"""Local tests for 1.1 controls, visibility and scheduling."""
from unittest import TestCase
from unittest.mock import Mock
from types import SimpleNamespace
import sqlite3
import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gdk, Gio
from controls import Controls, restore_bindings, combo
from epg import first_gap
from experience import Drops
from quality import approved_order
from media_keys import MediaKeys, BUS_XML
from tuning import DEFAULTS
from portable import FLAGS, RANGES


class FrameTests(TestCase):
    def test_drop_sources(self):
        d=Drops()
        d.sample(1,4,2,'Active')
        d.sample(2,4,3,'Minimised')
        self.assertEqual(d.count,[4,3])
        self.assertEqual(d.values()[1],'7')
        self.assertIn('Minimised',d.last)

    def test_expiry(self):
        d=Drops()
        d.sample(0,90,0,'Hidden')
        d.sample(60,90,0,'Active')
        self.assertEqual(d.values()[1],'0')
        self.assertEqual(d.count,[90,0])

    def test_unavailable_and_reset(self):
        d=Drops()
        for t,n in enumerate([5,-1,6,0,1]):d.sample(t,n,-1,'Active')
        self.assertEqual(d.count,[7,0])

    def test_bounded_sustained(self):
        d=Drops()
        for i in range(300):d.sample(i,i,0,'Active')
        self.assertEqual(len(d.events),20)
        self.assertEqual(d.values()[-1],'Sustained')
        self.assertEqual(d.values()[1],'60')


class GuideTests(TestCase):
    def test_continuous(self):
        self.assertIsNone(first_gap([(-100,300),(100,150),(300,3600)],0,1))

    def test_upcoming(self):
        self.assertEqual(first_gap([(0,1000),(1300,3600)],0,1),1000)

    def test_short_gap(self):
        self.assertIsNone(first_gap([(0,1000),(1100,3600)],0,1))

    def test_end_of_listings(self):
        self.assertEqual(first_gap([(0,1200)],0),1200)
        self.assertEqual(first_gap([],0),0)

    def test_shift_g(self):
        self.assertEqual(restore_bindings({})['Guide over video'],combo(Gdk.KEY_G,Gdk.ModifierType.SHIFT_MASK))

    def test_escape(self):
        a=Mock()
        self.assertTrue(Controls.key(a,None,Gdk.KEY_Escape,9,0))
        a.guide_overlay.close.assert_called_once()
        a.fullscreen.assert_not_called()


class LocalPreferences(TestCase):
    def test_manual_and_approved_only(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""create table alternatives(k,alt,priority);
            create table health(k,good,stalled,failures);
            insert into alternatives values ('a','b',1),('a','c',2),('a','d',3);
            insert into health values ('b',60,20,2),('d',600,0,0),('other',900,0,0);""")
        self.assertEqual(approved_order(db,'a',False),['b','c','d'])
        self.assertEqual(approved_order(db,'a',True),['d','c','b'])

    def test_safe_defaults(self):
        for key in ('smooth','media_keys','smart_order','fade_sound'):
            self.assertFalse(DEFAULTS[key])
            self.assertIn(key,FLAGS)
        self.assertEqual(RANGES['guide_opacity'],(50,100))

    def test_bus_metadata(self):
        app=SimpleNamespace(playing=('key','Demo','Group','id','https://secret.invalid'),
            player=SimpleNamespace(url='https://secret.invalid',quiet=False,paused=False),
            request=8,prefs={'muted':True,'volume':77})
        media=MediaKeys.__new__(MediaKeys)
        media.app=app
        self.assertNotIn('secret',str(media.values()))
        self.assertEqual(media.values()['Volume'],0.)
        self.assertEqual(len(Gio.DBusNodeInfo.new_for_xml(BUS_XML).interfaces),2)


class MaintenanceTests(TestCase):
    def test_simultaneous_listings(self):
        from widgets import timeline_slots
        show=('Live sports',0,60,'details')
        self.assertEqual(list(timeline_slots([('05',0,60),show],10,40)),[(10,50,show)])

    def test_partial_overlap_preserves_recording_times(self):
        from widgets import timeline_slots
        first=('First',0,20)
        second=('Next',15,35)
        rows=[second,first,('Hidden',1,5),('Later',45,55)]
        self.assertEqual(list(timeline_slots(rows,10,40)),
                         [(10,20,first),(20,35,second),(45,50,rows[-1])])

    def test_drop_history_expiry_by_source(self):
        d=Drops()
        d.sample(0,2,0,'Active')
        d.sample(15,2,3,'Active')
        self.assertEqual(d.minute_counts(),(2,3))
        d.sample(60,2,3,'Active')
        self.assertEqual(d.minute_counts(),(0,3))
        self.assertEqual(d.values()[-1],'Earlier')
        d.sample(75,2,3,'Active')
        self.assertEqual(d.values()[-1],'Clear')

    def test_nominal_refresh(self):
        from experience import display_rate
        win=Mock()
        monitor=win.get_display.return_value.get_monitor_at_surface.return_value
        monitor.get_refresh_rate.return_value=75000
        self.assertEqual(display_rate(win),'75.00 Hz')
        monitor.get_refresh_rate.return_value=0
        self.assertEqual(display_rate(win),'Unknown')
