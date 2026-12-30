# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch,Mock

import gi
gi.require_version('Gtk','4.0')
from gi.repository import Gdk
from channels import rearrange
from controls import BINDINGS,combo
from quality import Quality,totals,reliable
from playback import Player
from preferences import defaults
import library,insights,portable,time


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        root=patch.object(library,'ROOT',self.root)
        root.start();self.addCleanup(root.stop)
        self.c=library.settings();self.addCleanup(self.c.close)

    def test_channel_order_refresh_and_backup(self):
        path=self.root/'test.m3u'
        path.write_text('#EXTM3U\n'+''.join(f'#EXTINF:-1,{name}\nhttps://example.invalid/{name}.ts\n'
                                           for name in ('Z','A','Y')))
        library.build('channels',str(path))
        def rows(sort,pin=False):
            options=dict(defaults,sort=sort,pin=pin)
            self.c.execute('insert or replace into prefs values(?,?)',('options',json.dumps(options)))
            self.c.commit()
            return library.query('All channels',None,'',0,lambda:True)[0]
        z,a,y=rows(0)
        self.assertEqual(rows(1)[0],a)
        self.c.execute('insert into numbers values(?,1)',(y[0],))
        self.assertEqual(rows(2)[0],y)
        self.c.execute('insert into positions values(?,0)',(a[0],))
        self.c.execute('insert into fav values(?)',(z[0],))
        self.assertEqual(rows(3,True)[0][0],z[0])
        library.build('channels',str(path))
        self.assertEqual(rows(3)[0][0],a[0])
        dest=self.root/'backup'
        portable.backup(self.c,dest)
        data=portable.read_backup(dest)
        self.assertEqual(data['views']['numbers'],[[y[0],1]])
        self.assertEqual(data['options']['ram'],2)
        data['options']['ram']=20
        with self.assertRaises(ValueError):portable.check(data)

    def test_bulk_move(self):
        self.assertEqual(rearrange(list('abcd'),'db','a'),list('bdac'))
        self.assertEqual(rearrange(list('abcd'),'db','d'),list('abcd'))

    def test_history(self):
        app=Quality();app.state=self.c;app.bucket=None
        app.player=SimpleNamespace(generation=1,get=Mock(side_effect=[1,2,2,3,4]))
        for event in ('playing','stalled','stalled','playing','failure'):
            app.log_quality('a',event,4000000)
        now=time.time()
        self.assertEqual(totals(self.c,1,now),[('a',2,2,1,8000000,2,1,4)])
        self.assertFalse(totals(self.c,1,now+100000))
        self.assertTrue(totals(self.c,7,now+100000))
        self.assertIsNone(reliable([('a',60,0,0),('b',3,0,0)]))
        self.assertEqual(reliable([('a',60,0,0),('b',60,3,0)])[0],'a')

    def test_guide(self):
        self.c.execute('create table epg(id,start,stop,title,description,category,art)')
        self.c.executemany('insert into epg values(?,?,?,?,?,?,?)',[
            ('a',1,20,'Match','Team A','Sports',''),('b',21,40,'News','Report','','')])
        def find(mode,word=''):
            return [r[1] for r in insights.discover(self.c,word,10,mode,{'news'})]
        self.assertEqual(find(1),['Match'])
        self.assertEqual(find(2),['News'])
        self.assertEqual(find(3),['Match'])
        self.assertEqual(find(4),['News'])
        self.assertEqual(find(0,'team'),['Match'])

    def test_bindings(self):
        self.assertEqual(len(set(BINDINGS.values())),len(BINDINGS))
        self.assertEqual(combo(Gdk.KEY_f,Gdk.ModifierType.CONTROL_MASK),BINDINGS['Find channels'])
        self.assertEqual(combo(Gdk.KEY_F1,0),BINDINGS['Shortcuts'])

    def test_seek_window(self):
        playback=SimpleNamespace(pipe=True,minutes=5,target=10,get=lambda _:670,
            text=lambda _:json.dumps({'seekable-ranges':[{'start':3,'end':100},{'start':200,'end':700}]}))
        self.assertEqual(Player.seek_range(playback),(390,670,690))
        playback.minutes=0
        self.assertIsNone(Player.seek_range(playback))
