# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for release handling, recovery, privacy and health."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch,Mock
import gi
gi.require_version('Gtk','4.0')
import diagnostics
import manage_install as install
import release
import support


class ReleaseTests(unittest.TestCase):
    def test_update_channels_and_tag_order(self):
        tags=['v0.9.0','v1.0.0-beta.1','v1.0.0-beta.11','v1.0.0-alpha.5','v1.0.0-beta.2','vbanana','v1.0.0-rc.1/other']
        self.assertEqual(release.candidate(tags,False),'v0.9.0')
        self.assertEqual(release.candidate(tags,True),'v1.0.0-beta.11')
        self.assertEqual(release.candidate(tags+['v1.0.0-rc.1','v1.0.0'],True),'v1.0.0')
        self.assertFalse(release.candidate(['v2.0.0-beta.1'],False))

    def test_remote_release_notes_are_version_specific(self):
        responses=['abc\trefs/tags/v2.1.0\n','','','## 2.1.0\n\nNew guide\n\n## 2.0.0\nPrevious']
        with patch('release.subprocess.check_output',side_effect=responses) as cmd:
            self.assertEqual(release.check(False),('v2.1.0','New guide'))
            self.assertTrue(all(c.kwargs['env']['GIT_TERMINAL_PROMPT']=='0' for c in cmd.call_args_list))

    def test_daily_check_is_opt_in_and_idle_only(self):
        state={}
        app=SimpleNamespace(read=state.get,playing=None,busy=False,capture=None,check_version=Mock())
        tick=lambda:support.Support.periodic_update(app)
        tick();state['notify_updates']=True;app.playing=('channel',);tick()
        app.playing=None;app.capture={'clip':True};tick()
        app.check_version.assert_not_called()
        app.capture=None;tick()
        state['release_result']={'time':10**10};tick()
        app.check_version.assert_called_once()

    def test_help_search(self):
        self.assertTrue(any('buffer' in title.lower() for title,_ in support.topics('HELP.md','BuFFerING')))
        self.assertTrue(release.notes((release.HERE/'CHANGELOG.md').read_text(),release.VERSION))
        self.assertFalse(list(support.topics('README.md','no-such-text-12345')))

    def test_numeric_export_omits_unknown_properties(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'report'
            private='https://example.invalid/private-token'
            diagnostics.export(output,{'mpv':'mpv v0.42.0 '+private},[(1,2,3)],[(0,private),(1,'Blocked')],
                {'provider':private,'local_streams':1,'rss_mib':private,'cpu_percent':2.5},
                {'elapsed_s':120,'notes':private,'username':1234,'reconnects':1})
            data=json.loads(output.read_text())
            self.assertNotIn(private,output.read_text())
            self.assertEqual(data['live'],dict(local_streams=1,cpu_percent=2.5))
            self.assertEqual(data['stability'],dict(elapsed_s=120,reconnects=1))
            self.assertEqual(data['events'],[[1,'Blocked']])
            self.assertEqual(output.stat().st_mode&0o777,0o600)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=self.root=Path(tmp.name)
        for obj,key,value in [(install,'ROOT',root),(install,'MARK',root/'.installed-version'),
                              (support,'ROOT',root),(install,'MENU',root/'menu'),(install,'LOGIN',root/'login')]:
            p=patch.object(obj,key,value)
            p.start();self.addCleanup(p.stop)
        with closing(sqlite3.connect(root/'settings.db')) as c,c:
            c.execute('create table test(value)');c.execute('insert into test values(17)')

    def test_backup_before_migration_only_once(self):
        with patch.object(install,'HERE',self.root/'app'):
            install.before_start();install.before_start()
        self.assertEqual(len(list(self.root.glob('rollback-*'))),1)

    def test_data_rollback_and_tamper_detection(self):
        saved=install.snapshot(False)
        with closing(sqlite3.connect(self.root/'settings.db')) as c,c:
            c.execute('delete from test')
        install.restore(saved,True)
        with closing(sqlite3.connect(self.root/'settings.db')) as c:
            self.assertEqual(c.execute('select * from test').fetchall(),[(17,)])
        (saved/'settings.db').write_bytes(b'damaged')
        with self.assertRaises(ValueError):install.restore(saved,True)

    def test_uninstall_preserves_recordings(self):
        app=self.root/'app';app.mkdir()
        for file in ['relay.py','video.so','style.css']:(app/file).touch()
        clip=self.root/'file.ts';clip.touch()
        install.launcher();install.uninstall()
        self.assertFalse(install.MENU.exists())
        self.assertTrue((self.root/'settings.db').exists())
        install.uninstall(True)
        self.assertFalse((self.root/'settings.db').exists());self.assertTrue(clip.exists())

    def test_local_checks_do_not_fetch_listings(self):
        with patch('support.probe',return_value=dict.fromkeys(['mpv','ffmpeg','GPU / driver','MPV backends'],'Available')),patch('urllib.request.urlopen') as network:
            results=dict(support.inspect_local(self.root))
            network.assert_not_called()
            self.assertEqual(results['Preferences'],'Integrity verified')
            self.assertEqual(results['EPG'],'Not imported')
            self.assertIn('Writable',results['Recording directory'])
