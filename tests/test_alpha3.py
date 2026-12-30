# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise editor changes across real local catalogue refreshes."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from gi.repository import GLib
import catalog
import library
import playlist as pl
import portable


class EditorTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=patch.object(library,'ROOT',Path(folder.name))
        root.start();self.addCleanup(root.stop)
        self.c=library.settings();self.addCleanup(self.c.close)
        self.path=library.ROOT/'test.m3u'
        self.feeds=[]
        self.data=[('News','UK | BBC ONE FHD HEVC'),('News','UK | BBC TWO [HD]'),('Film','Film 4')]
        self.refresh()
        self.a,self.b,self.f=pl.load()[0].keys()

    def refresh(self):
        self.path.write_text('#EXTM3U\n'+''.join(f'#EXTINF:-1 group-title="{g}",{n}\nhttp://example.invalid/{i}.ts\n' for i,(g,n) in enumerate(self.data)))
        result=catalog.refresh(self.c,self.feeds,[('channels',str(self.path))],None,lambda _:None)
        self.assertNotIn('failed',result.lower())

    def rows(self,group=None,term=''):
        return library.query('Group' if group else 'All channels',group,term,0,lambda:True)[0]

    def plan(self,keys,action,groups=False,save=False,**kwargs):
        return pl.preview(*pl.load(),keys,groups,pl.spec(action,**kwargs),save)

    def test_clean_preview_undo_and_redo(self):
        plan=self.plan([self.a,self.b],'clean',options=['prefix','quality','codec','case'])
        self.assertEqual(self.rows()[0][1],self.data[0][1])
        self.assertEqual([r[2] for r in plan.preview],['BBC One','BBC Two'])
        pl.commit(self.c,plan)
        self.assertEqual(self.rows()[0][1],'BBC One')
        self.assertEqual(self.rows(term='HEVC')[0][1],'BBC One')
        self.refresh()
        self.assertEqual(pl.load()[0][self.a].original,self.data[0][1])
        with closing(library.db('settings')) as c:
            pl.history(c,True)
            self.assertEqual(self.rows()[0][1],self.data[0][1])
            pl.history(c,False)
            self.assertEqual(self.rows()[0][1],'BBC One')

    def test_group_and_channel_moves(self):
        pl.commit(self.c,self.plan([self.a],'move',value='Film'))
        self.assertEqual(len(self.rows('News')),1)
        self.assertEqual(len(self.rows('Film')),2)
        self.assertEqual(library.by_key(self.a)[2],'Film')
        with closing(library.db('channels')) as c:
            self.assertEqual(dict(library.group_counts(c,self.feeds[0]['ref'])),{'Film':2,'News':1})
        pl.commit(self.c,self.plan(['Film','News'],'move',True,value='Mixed'))
        self.assertEqual(len(self.rows('Mixed')),3)
        self.refresh()
        self.assertEqual(len(self.rows('Mixed')),3)
        pl.history(self.c,True);pl.history(self.c,True)
        self.assertEqual(len(self.rows('News')),2)
        pl.history(self.c,False)
        pl.commit(self.c,self.plan([self.a],'return'))
        self.assertEqual(library.by_key(self.a)[2],'News')
        with self.assertRaises(ValueError):pl.history(self.c,False)

    def test_hide_and_restore(self):
        pl.commit(self.c,self.plan([self.a,self.b],'hide'))
        self.assertEqual(len(self.rows()),1)
        pl.commit(self.c,self.plan([self.a,self.b],'show'))
        pl.commit(self.c,self.plan(['Film','News'],'hide',True))
        self.assertFalse(self.rows())
        pl.commit(self.c,self.plan(['Film','News'],'show',True))
        self.assertEqual(len(self.rows()),3)
        pl.commit(self.c,self.plan(['News'],'rename',True,value='Current affairs'))
        self.assertEqual(self.rows('News')[0][2],'Current affairs')
        pl.commit(self.c,self.plan(['News'],'reset',True))
        self.assertEqual(self.rows('News')[0][2],'News')

    def test_regex_literal_and_bad_names(self):
        pl.commit(self.c,self.plan([self.a],'replace',find=r'^UK \| (BBC) ONE.*$',value=r'\1 1',regex=True))
        self.assertEqual(self.rows()[0][1],'BBC 1')
        pl.commit(self.c,self.plan([self.b],'replace',find='[HD]',value='Live'))
        self.assertIn('Live',self.rows()[1][1])
        for params in [dict(find='(',regex=True),dict(find='')]:
            with self.assertRaises(ValueError):self.plan([self.a],'replace',**params)

    def test_mixed_errors_preserve_alias_and_undo(self):
        pl.commit(self.c,self.plan([self.a],'rename',value='[UK]'))
        plan=self.plan([self.a,self.b,self.f],'clean',options=['prefix'])
        self.assertEqual((plan.processed,plan.valid,plan.unchanged,len(plan.errors)),(3,1,1,1))
        error=plan.errors[0]
        self.assertEqual((error.item.original,error.item.name,error.proposed,error.reason),
                         (self.data[0][1],'[UK]','','Empty name'))
        pl.commit(self.c,plan)
        self.assertEqual([r[1] for r in self.rows()],['[UK]','BBC TWO [HD]','Film 4'])
        pl.history(self.c,True)
        self.assertEqual(self.rows()[1][1],self.data[1][1])
        pl.history(self.c,False)
        self.assertEqual(self.rows()[0][1],'[UK]')

    def test_invalid_only_cannot_save_or_add_history(self):
        plan=self.plan([self.f],'replace',find='Film 4',save=True)
        self.assertEqual(len(plan.errors),1)
        self.assertFalse(plan.changes)
        with self.assertRaises(ValueError):pl.commit(self.c,plan)
        self.assertFalse(self.c.execute('select * from edit_history').fetchone())

    def test_group_errors_and_long_names(self):
        plan=self.plan(['News','Film'],'replace',True,find='News')
        self.assertEqual((plan.errors[0].item.key,plan.unchanged),('News',1))
        plan=self.plan([self.a,self.f],'replace',find='.',regex=True,value='x'*400)
        self.assertEqual((plan.valid,len(plan.errors)),(1,1))
        self.assertIn('4,096',plan.errors[0].reason)

    def test_rule_excluded_from_counts_and_bad_import_skipped(self):
        plan=self.plan([self.a,self.b,self.f],'replace',find='^Film 4$| HEVC$',regex=True,save=True)
        self.assertEqual((plan.processed,plan.valid,plan.unchanged,len(plan.errors)),(3,1,1,1))
        pl.commit(self.c,plan)
        self.data.extend([('News','Film 4'),('News','ABC HEVC')])
        self.refresh()
        self.assertEqual([r[1] for r in self.rows()][3:],['Film 4','ABC'])

    def test_persistent_scoped_rules_and_automatic_undo(self):
        pl.commit(self.c,self.plan([self.a],'clean',save=True,options=['prefix','codec','quality'],group='News',term='BBC',provider=self.feeds[0]['ref']))
        self.data.extend([('News','UK | BBC THREE UHD'),('Film','UK | BBC FOUR UHD'),('News','UK | FIVE UHD')])
        self.refresh()
        self.assertEqual([r[1] for r in self.rows()][3:],['BBC THREE','UK | BBC FOUR UHD','UK | FIVE UHD'])
        self.assertEqual(self.rows()[1][1],self.data[1][1])
        pl.history(self.c,True)
        self.assertEqual(self.rows()[3][1],self.data[3][1])
        self.refresh()
        self.assertEqual(self.rows()[3][1],self.data[3][1])

    def test_conflict_rollback_and_history_bound(self):
        plan=self.plan([self.a,self.b],'rename',value='News')
        with self.c:self.c.execute("insert into aliases values(?,'Later edit')",(self.b,))
        with self.assertRaises(ValueError):pl.commit(self.c,plan)
        self.assertEqual(self.rows()[0][1],self.data[0][1])
        for i in range(21):pl.commit(self.c,self.plan([self.a],'rename',value=str(i)))
        self.assertEqual(self.c.execute('select count(*) from edit_history').fetchone()[0],20)

    def test_backup_restore_and_export(self):
        pl.commit(self.c,self.plan([self.f],'move',value='Cinema',save=True,group='Film'))
        out=library.ROOT/'test.relay'
        portable.backup(self.c,out)
        self.assertNotIn('example.invalid',out.read_text())
        pl.history(self.c,True)
        portable.restore(self.c,portable.read_backup(out))
        self.assertTrue(self.c.execute('select 1 from edit_rules').fetchone())
        self.assertFalse(self.c.execute('select 1 from edit_history').fetchone())
        self.assertEqual(portable.export(library.ROOT/'export.m3u','Group','Cinema',''),1)
        self.assertIn('group-title="Cinema"',(library.ROOT/'export.m3u').read_text())
