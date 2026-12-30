# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import gi
gi.require_version("Gtk","4.0")
from connections import Connections
from diagnostics import export
from provider import Usage
from relay import Relay
from tuning import DEFAULTS, PROFILES, migrate, playback_options


class ReleaseTests(unittest.TestCase):
    def test_same_stream_survives_every_active_state(self):
        row=('a','Name')
        for state in ('checking','paused','retrying','playing','buffering'):
            app=SimpleNamespace(playing=row,player=SimpleNamespace(url='live',state=state),
                                resolving=False,request=3,tried={'other'})
            Relay.play(app,('a','Renamed'))
            self.assertEqual((app.request,app.tried),(3,{'other'}))
        app.resolving=True
        app.target_key='b'
        Relay.play(app,('b','Name'))
        self.assertEqual(app.request,3)
        app.manual_switch=True
        app.zap=1
        Relay.play(app,row)
        self.assertFalse(app.resolving)
        self.assertEqual(app.request,4)

    def test_terminal_retry_other_id_and_forced_restart(self):
        for url,key,force in [(None,'a',False),('live','b',False),('live','a',True)]:
            app=SimpleNamespace(playing=('a','Same'),player=SimpleNamespace(url=url),
                resolving=False,request=1,zap=1,mode='Group',group='Sports',
                prefs={'switch_ms':0},resolve_channel=Mock())
            Relay.play(app,(key,'Same'),force=force)
            app.resolve_channel.assert_called_once_with(2,(key,'Same'))

    def test_expiry_boundaries(self):
        for days,threshold in [(31,None),(30,30),(12,14),(7,7),(1,1),(0,None)]:
            account=Usage.parse({'user_info':{'status':'Active','exp_date':str(100+days*86400)}})
            self.assertEqual(account.reminder(100),threshold)
        for invalid in ('',0,None,'never','999999999999999'):
            self.assertIsNone(Usage.parse({'user_info':{'exp_date':invalid}}).expires)
        self.assertEqual(Usage.parse({'user_info':{'status':'private'}}).status,'Unknown')

    def test_no_duplicate_reminders(self):
        import time
        store={}
        app=SimpleNamespace(prefs={'expiry_alerts':True},read=store.get,
                            write=store.__setitem__,announce=Mock())
        usage=Usage(expires=int(time.time())+5000)
        for _ in range(3):Connections.expiry_notice(app,'xc:test',usage)
        app.announce.assert_called_once()

    def test_options(self):
        self.assertEqual(migrate({'hardware':False})['decoder'],2)
        self.assertTrue(PROFILES['Maximum stability']['adaptive'])
        options=playback_options(dict(DEFAULTS,decoder=1,aspect=3,audio_ms=-250))
        self.assertEqual((options['hwdec'],options['panscan'],options['audio-delay']),('nvdec',1,-.25))

    def test_diagnostics_excludes_private_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'report'
            export(path,{'mpv':'mpv v0.42.0 private','other':'private'},[(2,3.5,4)],
                   [(1,'Blocked'),(2,'https://private')])
            self.assertNotIn('private',path.read_text())
            self.assertEqual(json.loads(path.read_text())['versions'],{'mpv':'0.42.0'})
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
