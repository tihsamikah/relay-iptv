# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated checks for Beta 2. No provider login or active desktop required."""
from datetime import datetime
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as State
import unittest
from unittest.mock import Mock,patch

import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gdk
import catalog,library
from controls import BINDINGS,Controls,restore_bindings
from cinema import Cinema
from connections import Connections
from playback import Player
from planner import advance
from recorder import Recorder
from workspace import Workspace


class InputTests(unittest.TestCase):
    def test_conflicting_and_reserved_backup_keys(self):
        keys=restore_bindings({'Mute':'x','Previous channel':'x','Forward':'4','TV guide':'Escape'})
        self.assertEqual(len(set(keys.values())),len(BINDINGS))
        self.assertEqual(keys['Mute'],'x')
        self.assertEqual(keys['Forward'],'k')
        self.assertEqual(keys['TV guide'],'g')
        self.assertEqual(restore_bindings(BINDINGS),BINDINGS)

    def test_drawer_defers_focus_and_allows_subsequent_typing(self):
        app=Mock(guide_overlay=None)
        with patch('cinema.later') as later:
            Cinema.drawer_open(app)
        app.drawer_find.set_text.assert_called_once_with('')
        app.drawer_mode.set_selected.assert_called_once_with(0)
        app.drawer_find.grab_focus.assert_not_called()
        later.call_args.args[0]()
        app.drawer_find.grab_focus.assert_called_once()
        app.opening_code=56
        self.assertTrue(Controls.key(app,None,Gdk.KEY_b,56,0))
        Controls.key_released(app,None,Gdk.KEY_b,56,0)
        self.assertFalse(Controls.key(app,None,Gdk.KEY_b,56,0))

    def test_escape_dismisses_info_first(self):
        app=Mock(guide_overlay=None)
        app.drawer.get_visible.return_value=False
        self.assertTrue(Controls.key(app,None,Gdk.KEY_Escape,9,0))
        app.toggle_stats.assert_called_once()
        app.fullscreen.assert_not_called()


class RefreshTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.enterContext(patch.object(library,'ROOT',self.root))
        self.state=library.settings()
        self.addCleanup(self.state.close)
        self.src=self.root/'example.m3u'
        self.src.write_text(''.join(f'#EXTINF:-1,Demo {n}\nhttp://example.invalid/{n}.ts\n' for n in range(160)))
        self.feeds=[]
        self.refresh()

    def refresh(self):
        return catalog.refresh(self.state,self.feeds,[('channels',str(self.src))],None,lambda _:None)

    def test_both_snapshots_restored_on_failed_commit(self):
        paths=[self.root/'channels.db',catalog.cache(self.feeds[0])]
        originals=[p.read_bytes() for p in paths]
        self.src.write_text('#EXTINF:-1,Replacement\nhttp://example.invalid/new.ts\n')
        with patch('catalog.save',side_effect=OSError),self.assertRaises(OSError):
            self.refresh()
        self.assertEqual([p.read_bytes() for p in paths],originals)
        self.assertEqual(self.feeds,catalog.read(self.state))

    def test_sparse_dense_and_no_matches(self):
        for term in ('12','demo','absent','DeMo 11'):
            expected=['Demo '+str(n) for n in range(160) if term.lower() in f'demo {n}']
            rows,count,page,_=library.query('All channels',None,term,0,lambda:True)
            self.assertEqual(count,len(expected))
            self.assertEqual([r[1] for r in rows],expected[:library.SIZE])

    def test_old_reader_can_finish_after_publish(self):
        c=library.db('channels')
        self.addCleanup(c.close)
        cursor=c.execute('select name from ch')
        self.src.write_text('#EXTINF:-1,Replacement\nhttp://example.invalid/new.ts\n')
        self.refresh()
        self.assertEqual(len(cursor.fetchall()),160)
        self.assertEqual(library.info('channels')[1],1)


class PlaybackTests(unittest.TestCase):
    def test_late_and_duplicate_provider_callbacks(self):
        app=State(generation=0,url='live',handle=True,ref='demo',released={},pipe=None,guard=Mock(),open_stream=Mock())
        Player.start(app)
        stale=app.guard.call_args.args[3]
        Player.start(app)
        fresh=app.guard.call_args.args[3]
        stale()
        app.open_stream.assert_not_called()
        fresh()
        app.pipe=object()
        fresh()
        app.open_stream.assert_called_once()

    def test_superseded_usage_check(self):
        app=Mock()
        app.policy.return_value=dict(limit=1,strict=True,delay=0)
        valid=Mock(return_value=True)
        proceed=Mock()
        Connections.before_stream(app,'xc:demo',0,valid,proceed,Mock())
        valid.return_value=False
        app.check_usage.call_args.args[1](Mock())
        proceed.assert_not_called()

    def test_stability_counter_and_warm_memory(self):
        app=State(incidents=2,rss=431,player=State(recovered_total=1))
        stats=Workspace.soak_metrics(app,dict(start=time.monotonic(),incidents=0,recovered=0,
            peak=490,peak_cpu=20,peak_streams=1,active=800,cache_samples=801,disk_cache_samples=0,idle_gaps=0,warm=430))
        self.assertEqual(stats['warm_rss_delta_mib'],1)
        self.assertEqual(stats['disk_cache_samples'],0)


class RecordingTests(unittest.TestCase):
    def test_dst_gap_does_not_shift_future_recordings(self):
        self.addCleanup(time.tzset)
        self.enterContext(patch.dict(os.environ,TZ='America/New_York'))
        time.tzset()
        job=dict(repeat=1,start=datetime(2026,3,7,2,30).timestamp(),end=datetime(2026,3,7,3,0).timestamp())
        spring=advance(job)
        self.assertEqual(spring['end']-spring['start'],1800)
        after=advance(spring)
        self.assertEqual(datetime.fromtimestamp(after['start']),datetime(2026,3,9,2,30))
        self.assertEqual(datetime.fromtimestamp(after['end']),datetime(2026,3,9,3,0))

    def test_fall_back_weekly(self):
        self.addCleanup(time.tzset)
        self.enterContext(patch.dict(os.environ,TZ='America/New_York'))
        time.tzset()
        start=datetime(2026,10,25,12).timestamp()
        job=advance(dict(repeat=2,start=start,end=start+1800))
        self.assertEqual(job['start']-start,169*3600)

    def test_no_space_preserves_current_channel(self):
        job=dict(start=100,end=250,key='new',title='News',repeat=0)
        app=State(jobs=[job],capture=None,pending_job=None,playing=('old',),warned_jobs=set(),
                  announce=Mock(),play=Mock(),write=Mock())
        with patch('recorder.time.time',return_value=130),patch('recorder.by_key',return_value=('new',)),patch('recorder.available',return_value=0):
            Recorder.rec_tick(app)
        app.play.assert_not_called()
        self.assertIn('space',app.announce.call_args.args[1])
