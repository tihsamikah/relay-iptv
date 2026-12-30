# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline XMLTV integration, including cross-provider assignments."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import gzip
import time
import tempfile
import unittest
import gi
gi.require_version('Gtk','4.0')
import catalog
import library
import epg
import external
import portable
import versions


class GuideTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        override=patch.object(library,'ROOT',self.root)
        override.start();self.addCleanup(override.stop)
        self.c=library.settings();self.addCleanup(self.c.close)
        self.feeds=[]
        self.now=int(time.time())
        self.playlist('primary')
        self.key=library.query('All channels',None,'',0,lambda:True)[0][0][0]

    def playlist(self,name):
        path=self.root/name
        path.write_text(f'#EXTM3U\n#EXTINF:-1 tvg-country="GB" tvg-language="en" tvg-id="a" group-title="News",UK | Example HD\nhttp://example.invalid/{name}.ts\n')
        catalog.refresh(self.c,self.feeds,[('channels',str(path))],None,lambda _:None)

    def feed(self,filename,rows,filters=None):
        def stamp(t):return time.strftime('%Y%m%d%H%M%S +0000',time.gmtime(self.now+t))
        path=self.root/filename
        xml='<tv>'+''.join(f'<channel id="{s}"><display-name>Example</display-name></channel>' for s in sorted({r[0] for r in rows}))
        xml+=''.join(f'<programme channel="{s}" start="{stamp(a)}" stop="{stamp(b)}"><title>{n}</title></programme>' for s,a,b,n in rows)+'</tv>'
        path.write_bytes(gzip.compress(xml.encode()) if filename.endswith('.gz') else xml.encode())
        if filters:
            f=catalog.new_feed('guide',str(path),1)
            f.update(filters=filters,external=True)
            self.feeds.append(f)
        catalog.refresh(self.c,self.feeds,[('guide',str(path))],None,lambda _:None)
        return next(f for f in self.feeds if f['path']==str(path))

    def test_current_only(self):
        self.feed("short.xml",[("a",-60,60,"Now")])
        self.assertTrue(epg.coverage(self.now)[0][-1])
        self.feed("short.xml",[("a",-60,60,"Now"),("a",60,120,"Next")])
        self.assertFalse(epg.coverage(self.now)[0][-1])

    def entries(self,a=-100,b=200):
        with closing(library.db('guide')) as c:
            return [(t,x-self.now,y-self.now) for t,x,y,*_ in epg.resolve(c,self.c,self.key,'a',self.now+a,self.now+b)]

    def assign(self,f,sid,prefer=False,minutes=0):
        with self.c:epg.assign(self.c,self.key,sid,minutes,f['ref'],prefer,epg.identity('UK | Example HD','a'))

    def test_same_id_gap_filling_priority_and_boundaries(self):
        self.feed('one',[('a',0,20,'A'),('a',40,60,'B')])
        other=self.feed('two',[('a',-10,80,'C')])
        self.assertEqual(self.entries(),[('C',-10,0),('A',0,20),('C',20,40),('B',40,60),('C',60,80)])
        self.assign(other,'a',True)
        self.assertEqual(self.entries(),[('C',-10,80)])
        other['enabled']=False
        catalog.publish('guide',self.feeds)
        self.assertEqual(self.entries(),[('A',0,20),('B',40,60)])

    def test_station_assignment_and_reset(self):
        self.feed('one',[('a',-10,10,'Provider')])
        f=self.feed('two',[('b',-30,50,'Alternative')])
        self.assign(f,'b')
        self.assertEqual(self.entries(),[('Alternative',-30,-10),('Provider',-10,10),('Alternative',10,50)])
        self.assertEqual(self.entries(11,12),[('Alternative',10,50)])
        self.assign(f,'b',True)
        self.assertEqual(library.query('All channels',None,'',0,lambda:True)[3][self.key][0],'Alternative')
        with self.c:epg.assign(self.c,self.key,'',0,'',False,'')
        self.assertEqual(self.entries(),[('Provider',-10,10)])

    def test_corrected_source_is_not_duplicated(self):
        f=self.feed('one',[('a',0,60,'Test')])
        self.assign(f,'a',True,1)
        self.assertEqual(self.entries(),[('Test',60,120)])

    def test_failed_and_expired_refresh_keep_snapshot(self):
        f=self.feed('one',[('a',0,60,'Good')])
        self.feed('one',[('a',-100,-50,'Old')])
        self.assertTrue(f['error'])
        Path(f['path']).write_text('<tv><broken>')
        catalog.refresh(self.c,self.feeds,[('guide',f['path'])],None,lambda _:None)
        catalog.publish('guide',self.feeds)
        self.assertEqual(self.entries(),[('Good',0,60)])
        self.assertEqual(f['downloads'],1)

    def test_selective_gzip_retention_and_portable_mapping(self):
        filters=dict(country='gb',language='en',ids='',relevant=True)
        f=self.feed('one.xml.gz',[('a',-90000,-89000,'Past'),('a',0,60,'Live'),('b',0,60,'Other')],filters)
        self.assertEqual(catalog.metadata(f)[0],2)
        f['retention']=1;catalog.publish('guide',self.feeds);catalog.save(self.c,self.feeds)
        self.assertEqual(library.info('guide')[1],1)
        self.assign(f,'a',True)
        backup=self.root/'copy.relay';portable.backup(self.c,backup)
        with self.c:self.c.execute('delete from guide_links')
        portable.restore(self.c,portable.read_backup(backup))
        self.assertEqual(epg.coverage(self.now)[0][6],'External')

    def test_confidence_alias_region_approval_and_version_share(self):
        f=self.feed('one',[('Example.gb',0,60,'Show')])
        self.assertEqual(epg.coverage(self.now)[0][7],'Strong')
        self.feed('two',[('Example.us',0,60,'Other')])
        row=epg.coverage(self.now)[0]
        self.assertEqual((row[7],row[8][0]),('Review','Example.gb'))
        self.assign(f,'Example.gb')
        self.playlist('secondary')
        other=next(r for r in epg.coverage(self.now) if r[0]!=self.key)
        self.assertEqual(other[7],'Prior approval')
        edit=versions.apply(self.c,[[self.key,other[0]]],share=('Example.gb',0))
        self.assertIn('Shared',[r[6] for r in epg.coverage(self.now)])
        edit.undo(self.c)
        self.assertNotIn('Shared',[r[6] for r in epg.coverage(self.now)])

    def test_directory_and_local_selection(self):
        parser=external.Directory()
        parser.feed('<a href="https://example.invalid/guide.xml">XML</a><a href="https://example.invalid/guide.xml.gz">GZIP</a><a href="file:///guide.xml">Local</a>')
        self.assertEqual(list(parser.links.values()),['https://example.invalid/guide.xml.gz'])
        sites=self.root/'sites'/'fixture';sites.mkdir(parents=True)
        (sites/'test.channels.xml').write_text('<channels><channel xmltv_id="One.gb" lang="en"/><channel xmltv_id="Two.gb" lang="cy"/></channels>')
        tree=external.select_channels(self.root,dict(country='gb',language='en'))
        self.assertEqual([x.get('xmltv_id') for x in tree.getroot()],['One.gb'])
