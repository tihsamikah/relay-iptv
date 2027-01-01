# SPDX-License-Identifier: GPL-3.0-or-later
"""RC1 upgrade, EPG, navigation and playback checks with no provider access."""
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace as State
import unittest
from unittest.mock import Mock,patch
import gi
gi.require_version('Gtk','4.0')
import catalog,library,manage_install,release,support
from providers import Providers
from workspace import Workspace
from playback import Player
from viewing import Viewing


class GuideTests(unittest.TestCase):
    def setUp(self):
        self.now=1800000000
        self.feed=catalog.new_feed('guide','example.xml',0,24)
        self.loaded=self.now-22*3600
        self.samples={self.feed['ref']:(self.loaded,self.now+3600)}
        self.enterContext(patch('catalog.metadata',return_value=(1,self.loaded)))

    def due(self):
        return catalog.due([self.feed],self.now,self.samples)

    def test_early_and_regular_refresh(self):
        self.assertTrue(self.due())
        self.assertFalse(catalog.due([self.feed],self.now))
        self.assertTrue(catalog.due([self.feed],self.now+7200))

    def test_manual_and_disabled_stay_off(self):
        self.feed['hours']=0
        self.assertFalse(self.due())
        self.feed.update(hours=1,enabled=False)
        self.assertFalse(self.due())

    def test_stale_snapshot_is_ignored(self):
        self.samples[self.feed['ref']]=(self.loaded-1,0)
        self.assertFalse(self.due())

    def test_cooldown_after_failure(self):
        self.feed['attempt']=self.now-7100
        self.assertFalse(self.due())
        self.feed['attempt']-=101
        self.assertTrue(self.due())

    def test_shift_and_independent_sources(self):
        other=catalog.new_feed('guide','second.xml',1,24)
        self.samples[other['ref']]=(self.loaded,self.now+90000)
        self.assertEqual(catalog.due([self.feed,other],self.now,self.samples),[('guide','example.xml')])
        self.feed['shift']=180
        self.assertFalse(self.due())

    def test_long_event_does_not_mask_short_coverage(self):
        folder=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(library,'ROOT',Path(folder)))
        db=sqlite3.connect(catalog.cache(self.feed))
        self.addCleanup(db.close)
        db.executescript('create table info(loaded);create table epg(id,stop);')
        with db:
            db.execute('insert into info values(?)',(self.loaded,))
            db.executemany('insert into epg values(?,?)',[(k,self.now+n) for k,n in
                [('old',-100000),('a',10),('a',1800),('b',3600),('c',86400)]])
        self.assertEqual(catalog.guide_horizon(self.feed),(self.loaded,self.now+3600))

    def test_low_warning_once_per_snapshot(self):
        app=Mock(busy=False,editing_playlist=False,feeds=[self.feed],horizons=self.samples,warned_coverage=set())
        app.read.return_value=False
        with patch('providers.time.time',return_value=self.now):
            Providers.schedule(app);Providers.schedule(app)
        app.log_notice.assert_called_once()
        app.load.assert_not_called()


class UpgradeTests(unittest.TestCase):
    def test_skipped_releases(self):
        sections=support.topics('CHANGELOG.md','')
        notes=support.new_releases('1.0.0-beta.1','1.0.0-rc.1',sections)
        self.assertEqual([v for v,_ in notes],['1.0.0-rc.1','1.0.0-beta.2'])
        self.assertIn('New features',notes[0][1])

    def test_no_downgrade_or_repeated_notes(self):
        for previous in ('1.0.0','1.0.0-rc.1','legacy',''):
            self.assertEqual(support.new_releases(previous,'1.0.0-rc.1',[('1.0.0-rc.1','text')]),[])

    def test_legacy_marker_saved_once(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(manage_install,'ROOT',root))
        mark=root/'.installed-version'
        self.enterContext(patch.object(manage_install,'MARK',mark))
        db=sqlite3.connect(root/'settings.db')
        self.addCleanup(db.close)
        db.execute('create table prefs(key primary key,value)')
        for v in ('1.0.0-beta.1','1.0.0-beta.2'):
            mark.write_text(v)
            manage_install.mark_version()
        self.assertEqual(mark.read_text(),release.VERSION)
        self.assertEqual(json.loads(db.execute('select value from prefs').fetchone()[0]),'1.0.0-beta.1')

    def test_playback_recording_and_imminent_schedule_defer(self):
        for busy in [dict(playing=True),dict(capture=True),dict(pending_job=True),dict(jobs=[dict(start=110)])]:
            app=Mock(**(dict(playing=False,busy=False,capture=None,pending_job=None,resolving=False,
                       local_active=False,jobs=[])|busy))
            app.read.side_effect={'news_seen':'1.0.0-beta.2'}.get
            with patch('support.time.time',return_value=100):
                self.assertTrue(support.Support.whats_new(app))
            app.dialog.assert_not_called()
            app.write.assert_not_called()

    def test_opt_out_and_clean_install(self):
        for prefs in ({},{'news_seen':'1.0.0-beta.2','show_news':False}):
            app=Mock()
            app.read.side_effect=prefs.get
            self.assertFalse(support.Support.whats_new(app))
            app.dialog.assert_not_called()
            app.write.assert_called_once_with('news_seen',release.VERSION)

    def test_crumb_waits_for_gtk_to_finish_dispatching_the_link(self):
        app=Mock(scope='sample',exiting=False)
        with patch('providers.later') as pending:
            for uri in ('library','provider','http://example.invalid'):
                self.assertTrue(Providers.follow_crumb(app,None,uri))
        app.choose_provider.assert_not_called()
        self.assertEqual(pending.call_count,2)
        for callback in pending.call_args_list:
            callback.args[0]()
        self.assertEqual([c.args[0] for c in app.choose_provider.call_args_list],[None,'sample'])


class PlaybackTests(unittest.TestCase):
    def test_clock_warning_with_advancing_frames_does_not_reconnect(self):
        p=Mock(url=True,handle=True,paused=False,wait_until=0,previous=1,healthy=5,retries=0,
               prefs={'recover':True},pipe=State(bitrate=1,timing_warning=0))
        p.get.return_value=2
        p.signal.check.return_value=None
        with patch('playback.bridge.video_faults',return_value=2):
            Player.tick(p)
        p.interrupt.assert_not_called()
        self.assertGreater(p.pipe.timing_warning,0)

    def test_recovery_idle_guard(self):
        app=Mock(playing=True,local_active=False)
        app.player.paused=False
        app.player.url='test'
        app.win.get_visible.return_value=True
        for pipe in (object(),None,object()):
            app.player.pipe=pipe
            Viewing.sync_idle(app)
            app.idle_guard.update.assert_called_with(True)
        app.player.url=None
        Viewing.sync_idle(app)
        app.idle_guard.update.assert_called_with(False)

    def test_simulated_24_hour_sampling(self):
        app=State(soak=None,cpu_last=0,cpu_time=0,cpu=1,rss=200,incidents=0,
                  player=State(recovered_total=0,pipe=True,paused=False,text=lambda key:'no'),
                  idle_guard=State(wanted=True,cookie=3),end_soak=Mock())
        with patch('workspace.time.monotonic',lambda:second),patch('workspace.Path',lambda _:State(read_text=lambda:'VmRSS: 204800 kB')):
            second=0
            Workspace.start_soak(app,24)
            for second in range(1,86401):
                Workspace.resource_tick(app)
            data=Workspace.soak_metrics(app,app.soak)
        app.end_soak.assert_called_once()
        self.assertEqual(data['active_s'],86400)
        self.assertEqual(data['warm_rss_delta_mib'],0)
        self.assertEqual(data['disk_cache_samples']+data['idle_gaps'],0)


class StableTransitionTests(unittest.TestCase):
    def test_stable_supersedes_all_10_candidates(self):
        tags = ['v1.0.0-rc.3', 'v1.0.0', 'v1.0.0-rc.10', 'v1.0.0-beta.2']
        for preview in (False, True):
            self.assertEqual(release.candidate(tags, preview), 'v1.0.0')

    def test_next_preview_does_not_replace_stable(self):
        tags = ['v1.1.0-alpha.1', 'v1.0.0']
        self.assertEqual(release.candidate(tags, False), 'v1.0.0')
        self.assertEqual(release.candidate(tags, True), 'v1.1.0-alpha.1')

    def test_upgrade_from_rc3_shows_only_stable_notes(self):
        notes = support.new_releases('1.0.0-rc.3', '1.0.0', support.topics('CHANGELOG.md', ''))
        self.assertEqual([version for version, _ in notes], ['1.0.0'])
        self.assertTrue(notes[0][1].strip())
