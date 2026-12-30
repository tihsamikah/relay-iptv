# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline tests with an isolated library and generated data."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import library
import xtream


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        override = patch.object(library, "ROOT", self.root)
        override.start()
        self.addCleanup(override.stop)
        self.state = library.settings()
        self.addCleanup(self.state.close)
        self.source = self.root / "fixture.m3u"
        self.source.write_text("#EXTM3U\n" + "".join(
            f'#EXTINF:-1 group-title="Group {i % 2}",Demo {i}\n'
            f'https://example.invalid/{i}.ts\n' for i in range(130)))
        library.build("channels", str(self.source))

    def page(self, mode="All channels", group=None, term="", page=0):
        return library.query(mode, group, term, page, lambda: True)

    def test_page_and_search(self):
        self.assertEqual(len(self.page(page=2)[0]), 10)
        self.assertEqual(self.page(term="demo 129")[1], 1)
        self.assertEqual(self.page("Group", "Group 1")[1], 65)

    def test_hidden_and_custom_groups(self):
        key = self.page()[0][0][0]
        with self.state:
            self.state.execute("INSERT INTO hidden VALUES ('Group 0')")
            self.state.execute("INSERT INTO members VALUES ('Saved', ?)", (key,))
        self.assertEqual(self.page()[1], 65)
        self.assertEqual(self.page("Custom", "Saved")[1], 1)

    def test_failed_import_keeps_existing_library(self):
        self.source.write_text("#EXTM3U\n")
        with self.assertRaises(ValueError):
            library.build("channels", str(self.source))
        self.assertEqual(self.page()[1], 130)

    def test_streaming_json(self):
        data = b'[{"name":"' + b'x' * 70000 + b'"},{"name":"last"}]'
        self.assertEqual(list(xtream.items(io.BytesIO(data)))[1]["name"], "last")
        with self.assertRaises(ValueError):
            list(xtream.items(io.BytesIO(data[:-1])))
