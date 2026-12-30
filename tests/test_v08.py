# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

import gi
gi.require_version('Gtk','4.0')
import library,portable
from recorder import advance,conflict,reserve,Recorder
from recovery import Signal
from favourites import Favourites
from preferences import defaults
from relay import Relay


def job(day,hour,length=60,repeat=0):
    start=int(datetime(2030,1,day,hour).timestamp())
    return dict(start=start,end=start+length*60,repeat=repeat)


class RecordingTests(unittest.TestCase):
    def test_repeat_overlap_and_padding(self):
        daily=job(1,12,repeat=1)
        weekly=job(2,12,repeat=2)
        self.assertTrue(conflict(daily,weekly))
        self.assertTrue(conflict(job(16,12),weekly))
        self.assertFalse(conflict(weekly,job(16,13)))
        self.assertTrue(conflict(dict(weekly,end=weekly['end']+60),job(16,13)))
        self.assertFalse(conflict(job(1,12),weekly))
        self.assertFalse(conflict(weekly,job(3,12,repeat=2)))
        self.assertIsNone(advance(job(1,1)))
        self.assertEqual(advance(weekly),job(9,12,repeat=2))

    def test_private_output_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            first=reserve(root,'../../News','Match / finals')
            first.write_bytes(b'keep')
            second=reserve(root,'../../News','Match / finals')
            self.assertNotEqual(first,second)
            self.assertEqual(first.parent,root)
            self.assertEqual(first.read_bytes(),b'keep')
            self.assertEqual(second.stat().st_mode & 0o777,0o600)
            with patch('recorder.shutil.disk_usage',return_value=SimpleNamespace(free=0)):
                with self.assertRaises(OSError):reserve(root,'News','Test')

    def test_single_session_and_interruption_guard(self):
        row=('key','Station')
        app=SimpleNamespace(capture=True,player=SimpleNamespace(url='set'),playing=row,guard_recording=Mock())
        Relay.play(app,row)
        app.guard_recording.assert_not_called()
        Relay.play(app,('other','Station'))
        app.guard_recording.assert_called_once()
        self.assertFalse(Recorder.start_recording(app,row,()))

    def test_signal_threshold_and_reset(self):
        p=SimpleNamespace(prefs=dict(defaults,black=True,freeze=True,detect_seconds=5),signature=0,sampled=0)
        detector=Signal()
        for t in range(6):
            p.sampled=t
            self.assertEqual(detector.check(p,t),'Black screen' if t==5 else None)
        self.assertIsNone(detector.check(p,10))
        p.signature=765432
        for t in range(11,18):
            p.sampled=t
            result=detector.check(p,t)
        self.assertEqual(result,'Frozen picture')
        p.signature=12345;p.sampled=18
        self.assertIsNone(detector.check(p,18))

    def test_audio_opt_in(self):
        p=SimpleNamespace(prefs=dict(defaults,audio_loss=True,detect_seconds=5),
                          signature=-1,sampled=0,get=lambda _:0,
                          text=lambda key:'1' if key=='aid' else '{"lavfi.astats.Overall.Peak_level":"-inf"}')
        detector=Signal()
        detector.check(p,0)
        self.assertEqual(detector.check(p,6),'Audio lost')
        p.prefs['muted']=True
        self.assertIsNone(detector.check(p,7))

    def test_independent_favourites_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(library,'ROOT',Path(tmp)):
            c=library.settings()
            self.addCleanup(c.close)
            src=Path(tmp)/'test.m3u'
            src.write_text('#EXTM3U\n#EXTINF:-1,A\nhttp://example.invalid/a\n#EXTINF:-1,B\nhttp://example.invalid/b\n')
            library.build('channels',str(src))
            a,b=[r[0] for r in library.query('All channels',None,'',0,lambda:True)[0]]
            for group in ('One','Two'):
                c.execute('insert into favsets values(?,1,1)',(group,))
                c.executemany('insert into favitems values(?,?,?)',[(group,a,0),(group,b,1)])
            c.execute('insert into prefs values(?,?)',('options',json.dumps(defaults)));c.commit()
            app=SimpleNamespace(state=c,group='One',mark_mode=False,page=0,update=Mock())
            Favourites.order_favs(app,[b],a)
            for group,expected in [('One',b),('Two',a)]:
                self.assertEqual(library.query('Stars',group,'',0,lambda:True)[0][0][0],expected)
            dest=Path(tmp)/'backup'
            portable.backup(c,dest)
            data=portable.read_backup(dest)
            self.assertEqual(data['options']['forward'],30)
            self.assertEqual(len(data['views']['favsets']),2)
