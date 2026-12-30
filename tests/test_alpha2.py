# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for Channel Versions and recovery."""
import ctypes
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import gi
gi.require_version('Gtk','4.0')
import catalog
import library
import portable
import versions
from recovery import BufferPlan,Recovery,cause
from playback import bridge


class VersionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=patch.object(library,'ROOT',Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        self.state=library.settings()
        self.addCleanup(self.state.close)
        path=library.ROOT/'fixture.m3u'
        names=['News UHD','News HD','Local One','Sports HD','Sports SD']
        path.write_text('#EXTM3U\n'+''.join(f'#EXTINF:-1,{name}\nhttp://example.invalid/{i}.ts\n' for i,name in enumerate(names)))
        self.feeds=[]
        catalog.refresh(self.state,self.feeds,[('channels',str(path))],None,lambda _:None)
        self.keys=[r[0] for r in library.query('All channels',None,'',0,lambda:True)[0]]
        self.a,self.b,self.c,self.d,self.e=self.keys

    def test_manual_group_fallback_and_undo(self):
        s=self.state
        with s:s.execute('insert into matches values(?,?,?)',(self.b,'original',-30))
        edit=versions.apply(s,[[self.a,self.b,self.c]],fallbacks=[self.c,self.b],share=('guide-id',60))
        self.assertEqual(s.execute('select station,offset from matches where k=?',(self.b,)).fetchone(),('guide-id',60))
        self.assertEqual([k for k, in s.execute('select alt from alternatives order by priority')],[self.c,self.b])
        catalog.publish('channels',self.feeds)
        self.assertEqual(set(versions.family(s,self.c)),set(self.keys[:3]))
        self.assertEqual(library.query('All channels',None,'',0,lambda:True)[1],3)
        edit.undo(s)
        self.assertEqual(s.execute('select station,offset from matches').fetchone(),('original',-30))
        self.assertFalse(s.execute('select * from alternatives').fetchall())
        self.assertEqual(versions.family(s,self.a),[self.a])

    def test_bulk_exclusion_and_backup(self):
        s=self.state
        self.assertEqual(len(versions.sets(0,'',0)),2)
        edit=versions.apply(s,[[self.b,self.a],[self.d,self.e]])
        self.assertEqual(len(versions.sets(1,'',0)),2)
        self.assertFalse(s.execute('select * from alternatives').fetchall())
        self.assertFalse(s.execute('select * from matches').fetchall())
        edit.undo(s)
        versions.apply(s,[],exclude=[self.a])
        backup=library.ROOT/'test.relay'
        portable.backup(s,backup)
        versions.apply(s,[],restore=[self.a])
        self.assertEqual(len(versions.sets(0,'news',0)),1)
        portable.restore(s,portable.read_backup(backup))
        self.assertFalse(versions.sets(0,'news',0))
        self.assertEqual(versions.sets(2,'news',0)[0][0],self.a)

    def test_group_overlap_and_undo_conflicts(self):
        edit=versions.apply(self.state,[[self.a,self.b]])
        with self.assertRaises(ValueError):versions.apply(self.state,[[self.b,self.c]])
        versions.apply(self.state,[[self.b,self.a]])
        with self.assertRaises(ValueError):edit.undo(self.state)

    def test_balanced_ranking(self):
        def rows():return versions.versions_for('news',{},6,'')
        self.assertFalse(versions.recommended(rows(),6))
        with self.state:
            self.state.executemany('insert into health values(?,?,?,?,0,0)',[(self.a,75,25,1),(self.b,100,0,0)])
            self.state.executemany('insert into seen_video values(?,?,?,0,"en")',[(self.a,2160,25),(self.b,1080,50)])
        self.assertTrue(versions.recommended(rows(),6))
        self.assertEqual(rows()[0][1],self.b)
        self.assertIn('measured',rows()[0][-1])

    def test_memory_is_channel_and_base_specific(self):
        app=SimpleNamespace(state=self.state,playing=[self.a])
        Recovery.remember_buffer(app,10,15)
        self.assertEqual(Recovery.recall_buffer(app,10),15)
        self.assertEqual(Recovery.recall_buffer(app,20),0)
        app.playing=[self.b]
        self.assertEqual(Recovery.recall_buffer(app,10),0)


class RecoveryTests(unittest.TestCase):
    def test_hysteresis(self):
        plan=BufferPlan(10)
        for _ in range(10):plan.stall()
        self.assertEqual(plan.target,15)
        for _ in range(59):self.assertIsNone(plan.advance())
        self.assertEqual(plan.advance(),15)
        for _ in range(240):plan.advance()
        self.assertEqual(plan.target,10)
        for _ in range(59):self.assertIsNone(plan.advance())
        self.assertEqual(plan.advance(),10)
        plan=BufferPlan(30,58)
        plan.stall()
        self.assertEqual(plan.target,60)

    def test_failure_evidence(self):
        self.assertEqual(cause(28,1,False,False,True),'Network transfer failed')
        self.assertEqual(cause(None,None,True,False,False),'Timing discontinuity')
        self.assertEqual(cause(None,None,False,True,False,True),'Decoder error')
        self.assertEqual(cause(None,None,False,True,False),'Video stalled while audio continued')
        self.assertEqual(cause(None,None,False,False,True),'Buffer depleted')
        self.assertEqual(cause(0,0,False,False,False),'Connection closed')

    def test_event_bridge_pointer_width(self):
        self.assertEqual(bridge.video_faults.argtypes,[ctypes.c_void_p])
