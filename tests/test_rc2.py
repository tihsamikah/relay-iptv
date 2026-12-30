# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline RC2 regressions."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import gi
gi.require_version('Gtk','4.0')
import catalog
from controls import BINDINGS
from studio import Studio
from planner import exit_summary,available
from session_stats import Session,languages,track_options,failure_reason


class Tracks(unittest.TestCase):
    def test_initial_off(self):
        self.assertEqual(track_options({},None)['sid'],'no')

    def test_channel_off(self):
        self.assertEqual(track_options(dict(enabled=True,sub='eng'),False)['sub-visibility'],'no')

    def test_channel_on(self):
        self.assertEqual(track_options({},True)['sid'],'auto')

    def test_follow_default(self):
        self.assertEqual(track_options(dict(enabled=True),None)['sub-visibility'],'yes')

    def test_language_order(self):
        self.assertEqual(languages(' ENG,fr,eng, en-GB '),'eng,fr,en-gb')

    def test_language_invalid(self):
        with self.assertRaises(ValueError):languages('eng,??')

    def test_language_limit(self):
        with self.assertRaises(ValueError):languages('eng,'*9)

    def test_shortcut(self):
        self.assertEqual(list(BINDINGS.values()).count(BINDINGS['Toggle subtitles']),1)

    def test_restart(self):
        store={'track_defaults':dict(enabled=True,audio='fra')}
        def create(channel):
            app=Studio()
            app.read=store.get;app.write=store.__setitem__;app.flash=lambda *_:None
            app.player=SimpleNamespace(pipe=None)
            app.playing=(channel,)
            app.apply_tracks(False)
            return app
        create('one').toggle_subtitles()
        self.assertEqual(create('one').player.tracks['sid'],'no')
        self.assertEqual(create('two').player.tracks['sid'],'auto')
        self.assertEqual(create('two').player.tracks['alang'],'fra')
        create('one').toggle_subtitles()
        self.assertEqual(create('one').player.tracks['sid'],'auto')


class Measurements(unittest.TestCase):
    def setUp(self):
        self.s=Session()
        self.s.sample(0,'Starting',0)
        self.s.sample(10,'Playing',2e6)

    def test_startup_excluded(self):
        self.assertEqual(self.s.active,0)

    def test_pause(self):
        self.s.sample(20,'Paused',0)
        self.assertEqual(self.s.buffering,0)
        self.assertEqual(self.s.active,0)

    def test_bitrate(self):
        self.s.sample(11,'Playing',-1)
        self.s.sample(12,'Playing',4e6)
        self.assertEqual(self.s.values()[-1],'3.00 Mb/s')

    def test_continuous_retry(self):
        for t,state in enumerate(['Buffering','Retrying','Starting','Playing'],11):
            self.s.sample(t,state,0)
        self.assertEqual(self.s.values()[1:5],['25.00%','1','3.0 s','3.0 s'])

    def test_distinct_incidents(self):
        for t,state in enumerate(['Buffering','Playing','Retrying'],11):
            self.s.sample(t,state,0)
        self.assertEqual(self.s.incidents,2)

    def test_duration(self):
        self.s.sample(3671,'Playing',0)
        self.assertEqual(self.s.values()[0],'1:01:01')

    def test_provider_errors(self):
        for code in [401,403,404,429]:
            self.assertIn(str(code),failure_reason(22,code,'Network error'))

    def test_timeout(self):
        self.assertIn('timeout',failure_reason(28,0,''))

    def test_decoder(self):
        self.assertIn('Software',failure_reason(None,0,'Decoder error'))


class Schedule(unittest.TestCase):
    def setUp(self):
        self.feed=dict(kind='guide',enabled=True,hours=6,ref='sample',shift=0,previous_count=100)
        self.job=dict(start=900,end=1000,title='Film')

    def test_manual(self):
        self.assertIsNone(catalog.next_refresh(dict(self.feed,hours=0),100))

    def test_disabled(self):
        self.assertIsNone(catalog.next_refresh(dict(self.feed,enabled=False),100))

    def test_cooldown(self):
        self.assertEqual(catalog.next_refresh(dict(self.feed,attempt=30000),100),33600)

    def test_guide_warning(self):
        with patch.object(catalog,'metadata',return_value=(70,100)):
            self.assertIn('30%',catalog.guide_status(self.feed,{},100)[1])

    def test_small_drop(self):
        with patch.object(catalog,'metadata',return_value=(71,100)):
            self.assertFalse(catalog.guide_status(self.feed,{},100)[1])

    def test_imminent(self):
        self.assertIn('Film',exit_summary([self.job],None,0))

    def test_later(self):
        self.assertFalse(exit_summary([self.job],None,-1))

    def test_pending(self):
        self.assertIn('Film',exit_summary([], (self.job,),900))

    def test_conflict(self):
        self.assertIn('Conflict',exit_summary([self.job,dict(self.job,start=850)],None,0))

    def test_adjacent(self):
        self.assertNotIn('Conflict',exit_summary([self.job,dict(self.job,start=850,end=900)],None,0))

    def test_file_as_folder(self):
        self.assertEqual(available(SimpleNamespace(rec_dir=Path(__file__))),0)


class PortableTracks(unittest.TestCase):
    def test_round_trip(self):
        import bundle,json,sqlite3
        from contextlib import closing
        prefs={'track_defaults':dict(enabled=True,audio='fra',sub='eng'),'subtitle/'+'a'*32:False}
        with closing(sqlite3.connect(':memory:')) as c:
            c.execute('create table prefs(key text primary key,value text)')
            c.executemany('insert into prefs values(?,?)',[(k,json.dumps(v)) for k,v in prefs.items()])
            extra=bundle.collect(c,{})
            bundle.validate(extra)
            c.execute('delete from prefs')
            bundle.apply(c,extra)
            self.assertEqual(bundle.collect(c,{})['prefs'],prefs)

    def test_reject_url(self):
        import bundle
        with self.assertRaises(ValueError):
            bundle.validate(dict(prefs={'subtitle/https://example.invalid':True},feeds=[],logos={}))
