# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import library
import portable


class PlaylistTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        override = patch.object(library,'ROOT',self.root)
        override.start()
        self.addCleanup(override.stop)
        self.c = library.settings()
        self.addCleanup(self.c.close)
        self.src = self.root/'stations.m3u'
        self.src.write_text('#EXTM3U\n'+''.join(
            f'#EXTINF:-1 group-title="{g}" tvg-language="{lang}" tvg-country="{country}",{n}\n'
            f'https://example.invalid/live/private-login/{i}.ts\n'
            for i,(g,n,lang,country) in enumerate([
                ('UK | TV','Example','English','UK'),('Other','EXAMPLE','Spanish','ES'),
                ('UK | TV','News','English','UK'),('Other','Kids','Spanish','ES')])) )
        self.build()
        self.key=self.rows()[0][0]

    def build(self):
        library.build('channels',str(self.src))

    def rows(self,mode='All channels',term=''):
        return library.query(mode,None,term,0,lambda:True)[0]

    def test_aliases_survive_refresh(self):
        with self.c:
            self.c.execute("insert into aliases values(?,'Relay News')",(self.key,))
            self.c.execute("insert into labels values('UK | TV','British TV')")
        self.build()
        self.assertEqual(self.rows(term='relay')[0][1:3],('Relay News','British TV'))
        self.assertEqual(library.by_key(self.key)[1],'Relay News')
        self.assertEqual(len(self.rows(term='example')),2)

    def test_duplicate_review_and_hidden(self):
        self.assertEqual(len(self.rows('Duplicates')),2)
        with self.c:self.c.execute('insert into excluded values(?)',(self.key,))
        self.assertEqual(self.rows('Duplicates'),[])
        self.assertEqual(self.rows('Hidden')[0][0],self.key)
        self.assertEqual(len(self.rows()),3)

    def test_hide_rules(self):
        for scope,word,count in [('Country','ES',2),('Language','English',2),
                                  ('Channel','NEW',3),('Group','other',2),('Country','UK',2)]:
            with self.c:
                self.c.execute('delete from rules')
                self.c.execute('insert into rules values(?,?)',(scope,word))
            self.assertEqual(len(self.rows()),count)

    def test_backup_restore_and_transaction(self):
        path=self.root/'saved.relay'
        with self.c:
            self.c.execute('insert into fav values(?)',(self.key,))
            self.c.execute("insert into collections values('Sports')")
            self.c.execute("insert into members values('Sports',?)",(self.key,))
            self.c.execute("insert into ordering values('Custom','Sports',0)")
            self.c.execute("insert into prefs values('session','private search')")
            self.c.execute('insert into prefs values(?,?)',('options',json.dumps({'muted':True,'volume':33})))
        portable.backup(self.c,path)
        self.assertFalse(path.stat().st_mode & 0o077)
        for secret in ('private-login','private search','example.invalid','stations.m3u'):
            self.assertNotIn(secret,path.read_text())
        data=portable.read_backup(path)
        with self.c:
            self.c.execute('delete from fav')
            self.c.execute('delete from members')
        prev=portable.restore(self.c,data)
        self.assertTrue(prev.exists())
        self.assertEqual(self.rows('Favourites')[0][0],self.key)
        self.assertEqual(self.c.execute('select count(*) from members').fetchone()[0],1)
        data['tables']['fav']*=2
        with self.assertRaises(sqlite3.IntegrityError):portable.restore(self.c,data)
        self.assertEqual(self.rows('Favourites')[0][0],self.key)
        data['options']['volume']=999
        with self.assertRaises(ValueError):portable.restore(self.c,data)

    def test_export_private_filtered_all_pages(self):
        with self.c:
            self.c.execute("insert into labels values('UK | TV','British TV')")
            self.c.execute("insert into hidden values('Other')")
        path=self.root/'output.m3u'
        with patch.object(library,'SIZE',1):
            self.assertEqual(portable.export(path,'All channels',None,''),2)
        self.assertFalse(path.stat().st_mode & 0o077)
        self.assertIn('British TV',path.read_text())
        self.assertNotIn('Other',path.read_text())
        self.assertIn('private-login',path.read_text())
        with self.assertRaises(ValueError):portable.export(path,'All channels',None,'missing')
        self.assertIn('British TV',path.read_text())

    def test_xtream_export(self):
        with contextlib.closing(library.db('channels')) as c:
            c.execute("update ch set url='xc:demo/123'");c.commit()
        out=self.root/'export.m3u'
        with patch('xtream.lookup',return_value=('https://example.invalid','demo','fake')):
            portable.export(out,'All channels',None,'News')
        self.assertIn('/live/demo/fake/123.ts',out.read_text())
