# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import gi
gi.require_version('Gtk','4.0')
import catalog
import library
import portable
import review
import housekeeping
from preferences import defaults


class CatalogTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        for module in (library,review,housekeeping):
            root=patch.object(module,'ROOT',self.root)
            root.start()
            self.addCleanup(root.stop)
        self.c=library.settings()
        self.addCleanup(self.c.close)
        self.feeds=[]

    def add(self,kind,name,contents):
        path=self.root/name
        path.write_text(contents)
        result=catalog.refresh(self.c,self.feeds,[(kind,str(path))],None,lambda _:None)
        self.assertIn('entries',result)
        return self.feeds[-1]

    def playlist(self,name):
        return self.add('channels',name,'#EXTM3U\n#EXTINF:-1 tvg-id="station" group-title="US",Test HD\nhttp://invalid.example/private-token.ts\n')

    def guide(self,name,title):
        return self.add('guide',name,'<tv><channel id="station"><display-name>Test</display-name></channel>'+
            ''.join(f'<programme channel="station" start="2032010{i}120000 +0000" stop="2032010{i}130000 +0000"><title>{title}</title><episode-num>1</episode-num></programme>' for i in (1,2))+'</tv>')

    def rows(self,mode='All channels'):
        return library.query(mode,None,'',0,lambda:True)[0]

    def write(self,key,value):
        with self.c:self.c.execute('insert or replace into prefs values(?,?)',(key,json.dumps(value)))

    def test_combined_keys_scope_and_favourites(self):
        first=self.playlist('one')
        original=self.rows()[0][0]
        second=self.playlist('two')
        keys=[r[0] for r in self.rows()]
        self.assertEqual(keys[0],original)
        self.assertEqual(len(set(keys)),2)
        with self.c:self.c.executemany('insert into fav values(?)',[(k,) for k in keys])
        self.assertEqual(len(self.rows('Favourites')),2)
        second['hide']=['Favourites']
        catalog.save(self.c,self.feeds)
        self.assertEqual(len(self.rows('Favourites')),1)
        self.write('scope',second['ref'])
        self.assertEqual(self.rows()[0][0],keys[1])
        self.assertEqual(library.by_key(original)[0],original)
        self.write('scope',None)
        first['enabled']=False
        catalog.publish('channels',self.feeds)
        self.assertEqual(self.rows()[0][0],keys[1])
        self.assertIsNone(library.by_key(original))

    def test_versions_approval(self):
        self.playlist('one');self.playlist('two')
        rows=review.versions_for('test',{f['ref']:f for f in self.feeds},3,'')
        self.assertEqual(len(rows),2)
        self.assertIn('estimated',rows[0][-1])
        self.assertEqual(len(self.rows()),2)
        with self.c:self.c.execute('insert into folded_channels values(?,?)',(rows[1][1],rows[0][1]))
        self.assertEqual(len(self.rows()),1)
        self.assertTrue(library.by_key(rows[1][1]))

    def test_guides_shift_priority_and_series(self):
        self.playlist('one')
        first=self.guide('alpha','First')
        second=self.guide('beta','Second')
        self.assertEqual(library.info('guide')[1],2)
        first['priority']=5;second['shift']=30
        catalog.publish('guide',self.feeds)
        with library.db('guide') as c:
            self.assertEqual(c.execute("select title,strftime('%H:%M',start,'unixepoch') from epg limit 1").fetchone(),('Second','12:30'))
        self.assertEqual(review.coverage(time.time()),(1,[]))
        rule=dict(key=self.rows()[0][0],title='Second',lead=60,tail=0)
        app=SimpleNamespace(state=self.c,read=lambda *_:[rule],write=self.write,log_notice=lambda *_:None,jobs=[],archive=[])
        for _ in range(2):housekeeping.Housekeeping.scan_series(app,time.time())
        self.assertEqual(len(app.jobs),1)

    def test_failure_retains_snapshot(self):
        f=self.playlist('a')
        Path(f['path']).write_text('')
        catalog.refresh(self.c,self.feeds,[('channels',f['path'])],None,lambda _:None)
        self.assertTrue(f['error'])
        self.assertEqual(len(self.rows()),1)

    def test_backup_redaction_retention_restore_and_checksum(self):
        f=self.playlist('private-file')
        f['profile']=2
        catalog.save(self.c,self.feeds)
        self.write('options',defaults)
        self.write('record_schedule',[dict(title='News',key='a',description='',channel='Test',art='https://private-art',start=1,end=2,repeat=0)])
        self.write('auto_clean',True)
        self.write('bindings',{'Mute':'m'})
        for i in range(3):out=portable.scheduled(self.c,self.root,2)
        self.assertEqual(len(list(self.root.glob('relay-scheduled-*.relay'))),2)
        for token in ['private-art','private-token','private-file','invalid.example','auto_clean']:
            self.assertNotIn(token,out.read_text())
        data=portable.read_backup(out)
        f['profile']=0;catalog.save(self.c,self.feeds)
        portable.restore(self.c,data)
        self.assertEqual(catalog.read(self.c)[0]['profile'],2)
        self.assertFalse(self.c.execute("select 1 from prefs where key='auto_clean'").fetchone())
        out.write_text(out.read_text().replace('News','Other'))
        with self.assertRaises(ValueError):portable.read_backup(out)

    def test_cleanup_safety(self):
        archive=[]
        for i,flags in enumerate([{},dict(protected=True),dict(watched=False),dict(status='Recording'),dict(status='Interrupted')]):
            path=self.root/f'{i}.ts'
            path.write_bytes(b'test')
            archive.append(dict(path=str(path),status='Saved',watched=True,start=0)|flags)
        link=self.root/'link.ts'
        link.symlink_to(archive[0]['path'])
        archive.append(dict(archive[0],path=str(link)))
        used,items=housekeeping.inventory(archive,self.root,defaults,time.time())
        self.assertEqual(used,20)
        self.assertEqual(items,archive[:1])
        self.assertTrue(all(Path(x['path']).exists() for x in archive))

    def test_logo_thumbnail_restore(self):
        import cairo
        logo=self.root/'local-icon.png'
        cairo.ImageSurface(cairo.FORMAT_ARGB32,320,160).write_to_png(str(logo))
        self.write('options',{'include_logos':True})
        with self.c:self.c.execute("insert into artwork values('station',?)",(str(logo),))
        backup=self.root/'portable.relay'
        portable.backup(self.c,backup)
        self.assertNotIn(str(logo),backup.read_text())
        logo.unlink()
        portable.restore(self.c,portable.read_backup(backup))
        target=self.c.execute('select path from artwork').fetchone()[0]
        self.assertEqual(cairo.ImageSurface.create_from_png(target).get_width(),192)

    def test_upgrade_preserves_key_and_due_intervals(self):
        path=self.root/'legacy'
        path.write_text('#EXTM3U\n#EXTINF:-1,One\nhttp://invalid.example/legacy.ts\n')
        library.build('channels',str(path))
        key=self.rows()[0][0]
        with self.c:self.c.execute('insert into fav values(?)',(key,))
        feeds=catalog.bootstrap(self.c,defaults)
        catalog.publish('channels',feeds)
        self.assertEqual(self.rows('Favourites')[0][0],key)
        self.assertEqual(catalog.bootstrap(self.c,defaults),feeds)
        feeds[0]['hours']=2
        self.assertFalse(catalog.due(feeds,time.time()+3600))
        self.assertEqual(catalog.due(feeds,time.time()+7300),[('channels',str(path))])
        feeds[0]['enabled']=False
        self.assertFalse(catalog.due(feeds,time.time()+7300))
