# SPDX-License-Identifier: GPL-3.0-or-later
import io
import unittest
from unittest.mock import patch

from provider import Usage, fetch, identity


class ConnectionTests(unittest.TestCase):
    def test_single_connection_in_use(self):
        usage = Usage.parse({'user_info': {'active_cons': '1', 'max_connections': '1'}})
        self.assertIn('Limit reached', usage.reason(1, True))
        self.assertIn('Limit reached', usage.reason(5, True))

    def test_local_cap_and_free_slot(self):
        self.assertIsNone(Usage(0, 1).reason(1, True))
        self.assertIsNone(Usage(1, 2).reason(2, True))
        self.assertIsNotNone(Usage(1, 2).reason(1, True))

    def test_unknown_values_are_not_zero_usage(self):
        for active in (None, '', -1, False, 'not available'):
            usage = Usage.parse({'user_info': {'active_cons': active}})
            self.assertIsNone(usage.active)
            self.assertIsNotNone(usage.reason(1, True))
            self.assertIsNone(usage.reason(1, False))
        self.assertEqual(Usage(0, 0).effective(1), 1)

    def test_denied_even_when_unknown_allowed(self):
        self.assertIsNotNone(Usage.parse({'user_info': {'auth': 0}}).reason(1, False))
        self.assertIsNotNone(Usage.parse({'user_info': {'status': 'Expired'}}).reason(1, False))

    def test_account_info_request(self):
        with patch('xtream.lookup', return_value=('https://example.invalid', 'demo', 'a+b')), \
             patch('urllib.request.urlopen', return_value=io.BytesIO(
                 b'{"user_info":{"active_cons":"0","max_connections":1}}')) as request:
            self.assertEqual(fetch('xc:test'), Usage(0, 1))
            self.assertEqual(request.call_args.args[0].full_url,
                             'https://example.invalid/player_api.php?username=demo&password=a%2Bb')

    def test_timeout_and_private_playlist_identity(self):
        with patch('xtream.lookup', side_effect=TimeoutError):
            self.assertEqual(fetch('xc:test'), Usage())
        self.assertNotIn('private', identity('https://example.invalid/private'))
        self.assertNotEqual(identity('xc:a'), identity('xc:b'))
