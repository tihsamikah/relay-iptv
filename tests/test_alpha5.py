# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline scheduler, recovery and welcome checks."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import tempfile
import unittest
import gi
gi.require_version('Gtk','4.0')
import library,portable,planner,housekeeping,welcome
from recorder import Recorder
from preferences import defaults
from connections import Connections
from provider import Usage


def slot(start,end,priority=1,repeat=0):
    return dict(start=start,end=end,priority=priority,repeat=repeat,channel='News',
                key='news',title='Programme',description='',art='')


class RecordingTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher=patch.object(library,'ROOT',Path(folder.name))
        patcher.start();self.addCleanup(patcher.stop)
        self.c=library.settings();self.addCleanup(self.c.close)

    def test_priority_beats_earlier_start_and_back_to_back(self):
        early=slot(100,200)
        high=slot(180,220,2)
        after=slot(220,240)
        rows=planner.plan([early,high,after],100,300)
        self.assertIs(rows[0][2],high)
        self.assertEqual([s for s,_,winner in rows if not winner],[high,after])
        self.assertIs(planner.plan([early,high],100,101)[0][2],high)

    def test_equal_priority_preserves_queue_and_chain(self):
        a,b,c=slot(1,4),slot(1,6),slot(4,8)
        result=planner.plan([a,b,c],1,10)
        self.assertEqual([winner for _,_,winner in result],[None,a,None])

    def test_weekly_calendar_conflict_does_not_cancel_repeat(self):
        t=int(datetime(2032,1,1,22).timestamp())
        weekly=slot(t,t+4*3600,repeat=2)
        nxt=planner.advance(weekly)
        urgent=slot(nxt['start']+500,nxt['end'],2)
        rows=planner.plan([weekly,urgent],t+1,t+15*86400)
        self.assertEqual(len(rows),4)
        self.assertIs(rows[1][2],urgent)
        self.assertIsNone(rows[-1][2])
        self.assertEqual(weekly['start'],t)

    def test_measured_size_and_warning(self):
        app=SimpleNamespace(state=self.c,playing=None)
        self.assertIn('unknown',planner.forecast(app,'a',50,1)[0])
        self.c.execute('insert into health values("a",5,0,0,16000000,2)')
        self.assertEqual(planner.estimate(planner.measured_rate(app,'a'),60),60000000)
        self.assertTrue(planner.forecast(app,'a',60,50000000)[1])
        app.playing=('a',);app.player=SimpleNamespace(pipe=SimpleNamespace(bitrate=1000000))
        self.assertFalse(planner.forecast(app,'a',60,50000000)[1])

    def test_retry_is_bounded_and_preserves_original(self):
        original=slot(10,100,2,2)
        again=planner.retry(original,40,1,15)
        self.assertEqual((again['start'],again['end'],again['repeat'],again['priority']),(55,100,0,2))
        self.assertEqual(original['repeat'],2)
        self.assertIsNone(planner.retry(original,40,0,15))
        self.assertIsNone(planner.retry(original,85,2,15))
        self.assertIsNone(planner.retry(again,60,1,15))

    def test_episode_numbers_match_across_changing_descriptions(self):
        def token(desc,start=3):return housekeeping.episode('station','Show',desc,start)
        self.assertEqual(token('S1E2 · Early synopsis'),token('S01E02 · Updated synopsis',9))
        self.assertEqual(token('0.1. · First'),token('0.1. · Repeated'))
        self.assertNotEqual(token('S01E02 · Repeat'),token('S01E03 · Repeat'))
        self.assertNotEqual(token(''),token('',4))

    def test_cancelled_series_episode_stays_excluded(self):
        j=dict(slot(10,20),episode='token',series=True)
        a=SimpleNamespace(jobs=[j],read=lambda k,d:d,write=Mock())
        planner.Planner.cancel_schedule(a,j)
        a.write.assert_any_call('skipped_episodes',['token'])
        self.assertFalse(a.jobs)

    def test_busy_xtream_account_blocks_new_stream(self):
        app=SimpleNamespace(policy=lambda ref:dict(limit=1,strict=True,delay=0),detail=Mock(),
                            check_usage=lambda ref,done,valid:done(Usage(active=1,maximum=1)))
        blocked=Mock();proceed=Mock()
        Connections.before_stream(app,'xc:example',0,lambda:True,proceed,blocked)
        proceed.assert_not_called();blocked.assert_called_once()

    def test_retry_queue_survives_backup(self):
        import json
        job=dict(slot(10,100,2),attempt=1)
        self.c.execute('insert into prefs values(?,?)',('record_schedule',json.dumps([job])))
        self.c.execute('insert into prefs values(?,?)',('options',json.dumps(defaults)))
        path=library.ROOT/'backup.relay'
        portable.backup(self.c,path)
        data=portable.read_backup(path)
        self.assertEqual(data['extras']['prefs']['record_schedule'],[job])
        data['extras']['prefs']['record_schedule'][0]['priority']=9
        with self.assertRaises(ValueError):portable.check(data)

    def test_welcome_is_skipped_for_upgrades(self):
        app=SimpleNamespace(feeds=[],read=lambda k,d=None:d)
        self.assertTrue(welcome.first_run(app))
        app.feeds=[{}]
        self.assertFalse(welcome.first_run(app))
        app.feeds=[];app.read=lambda k,d=None:{} if k=='options' else d
        self.assertFalse(welcome.first_run(app))

    def test_setup_only_applies_to_imported_provider(self):
        pending=('xc:example',1,dict(buffer=30),library.ROOT,'GB','en')
        app=SimpleNamespace(setup_pending=pending,enabled={},prefs={},write=Mock(),paint_meter=Mock(),sources_dialog=Mock())
        welcome.finish_setup(app,False)
        app.write.assert_not_called()
        app.setup_pending=pending;app.enabled={'xc:example':{}}
        welcome.finish_setup(app,True)
        self.assertEqual(app.prefs['buffer'],30)
        app.write.assert_any_call('policy/xc:example',dict(limit=1,delay=2,strict=True))
        self.assertIsNone(app.setup_pending)

    def test_scheduler_skips_lower_priority_and_shares_pipe(self):
        low=dict(slot(100,300),title='Low')
        high=dict(slot(100,200,2),title='High')
        row=('news','News')
        app=SimpleNamespace(rec_dir=library.ROOT,prefs=defaults,jobs=[low,high],warned_jobs=set(),playing=row,capture=None,
                            player=SimpleNamespace(pipe=object()),pending_job=None,resolving=False,
                            start_recording=Mock(return_value=True),request=1,play=Mock(),announce=Mock(),write=Mock())
        with patch('recorder.time.time',return_value=110),patch('recorder.by_key',return_value=row):
            Recorder.rec_tick(app)
        app.play.assert_not_called()
        app.start_recording.assert_called_once()
        self.assertEqual(app.start_recording.call_args.args[1][0],'High')
        self.assertFalse(app.jobs)
        self.assertIn('Priority conflict',app.announce.call_args.args[1])

    def test_retry_does_not_switch_away_from_new_channel(self):
        app=SimpleNamespace(jobs=[dict(slot(100,200),attempt=1)],warned_jobs=set(),playing=('other',),
                            capture=None,pending_job=None,play=Mock(),announce=Mock(),write=Mock())
        with patch('recorder.time.time',return_value=110),patch('recorder.by_key',return_value=('news','News')):
            Recorder.rec_tick(app)
        app.play.assert_not_called()
        self.assertEqual(app.announce.call_args.args[0],'Retry cancelled')
