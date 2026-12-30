# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import insights
import library
import portable


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        root=patch.object(library,'ROOT',self.root)
        root.start()
        self.addCleanup(root.stop)
        self.c=library.settings()
        self.addCleanup(self.c.close)
        self.path=self.root/'input.m3u'
        self.load([(1,'News UHD','UK'),(2,'News HD','UK'),(3,'Art FHD','US')])
        self.key=self.rows()[0][0]

    def load(self,entries):
        self.path.write_text('#EXTM3U\n'+''.join(
            f'#EXTINF:-1 tvg-id="provider" tvg-language="English" group-title="{g} | TV",{name}\nhttps://example.invalid/{i}.ts\n'
            for i,name,g in entries))
        library.build('channels',str(self.path))

    def rows(self,mode='All channels',group=None):
        return library.query(mode,group,'',0,lambda:True)[0]

    def test_diff(self):
        self.load([(1,'News 4K','UK'),(2,'News HD','UK'),(4,'Kids SD','CA')])
        with contextlib.closing(library.db('channels')) as c:
            self.assertEqual(insights.summary(c),{'Added':1,'Removed':1,'Changed':1,'New groups':1,'Lost groups':1})
        self.assertEqual(self.rows('Changed')[0][1],'News 4K')
        self.assertEqual(self.rows('Added')[0][1],'Kids SD')

    def test_suggestions(self):
        with contextlib.closing(library.db('channels')) as c:
            self.assertEqual([r[1] for r in insights.suggestions(c,self.key)],['News HD'])
        self.assertEqual(insights.quality('News FHD'),'FHD')
        self.assertEqual(insights.quality('Example 2160p'),'UHD')
        self.assertEqual(insights.quality('Example SD'),'SD')

    def test_filter_after_update(self):
        params=dict(include='news',exclude='replay',quality='HD',country='UK',language='English')
        self.c.execute('insert into filters values(?,?)',('Saved',json.dumps(params)));self.c.commit()
        self.assertEqual(len(self.rows('Filter','Saved')),1)
        self.load([(1,'News HD Replay','UK'),(2,'News HD','US'),(3,'Local News 720p','UK')])
        self.assertEqual([r[1] for r in self.rows('Filter','Saved')],['Local News 720p'])

    def test_guide(self):
        guide=self.root/'input.xml'
        guide.write_text('<tv><channel id="other"><display-name>Example</display-name></channel>'
            '<programme channel="other" start="20300101000000 +0000" stop="20300101010000 +0000">'
            '<title>Example show</title><desc>Details</desc><category>Film</category><icon src="https://example.invalid/art.png"/></programme></tv>')
        library.build('guide',str(guide))
        t=library.stamp('20300101000000 +0000')
        self.c.execute('insert into matches values(?,?,?)',(self.key,'other',30));self.c.commit()
        shows=library.query('All channels',None,'',0,lambda:True,t)[3]
        self.assertEqual(shows[self.key][0][1:5],(t+1800,t+5400,'Details','Film'))
        with contextlib.closing(library.db('guide')) as c:
            self.assertEqual(insights.find_programmes(c,'SHOW',t)[0][0],'other')

    def test_measurements_and_backup(self):
        insights.sample(self.c,self.key,good=1,rate=8000000)
        insights.sample(self.c,self.key,stalled=1,failures=1)
        metrics=self.c.execute('select good,stalled,failures,bits,samples from health').fetchone()
        self.assertEqual(metrics,(1,1,1,8000000,1))
        self.assertIn('50.0%',insights.describe(metrics))
        self.c.execute('insert into alternatives values(?,?,0)',(self.key,'other'));self.c.commit()
        dest=self.root/'snapshot.relay'
        portable.backup(self.c,dest)
        snapshot=portable.read_backup(dest)
        self.assertNotIn('health',snapshot['views'])
        self.assertEqual(snapshot['views']['alternatives'][0][0],self.key)
        del snapshot['views']
        portable.restore(self.c,snapshot)
