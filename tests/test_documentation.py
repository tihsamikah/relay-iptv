# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep developer entry points and packaged references usable across releases."""
import ast
from pathlib import Path
import re
import unittest

import manage_install
import release

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ('ARCHITECTURE.md', 'CONTRIBUTING.md', 'DATABASE.md',
          'DEVELOPMENT.md', 'SECURITY.md')


class DocumentationTests(unittest.TestCase):
    def test_local_links(self):
        for page in ('README.md', *GUIDES):
            content = (ROOT / page).read_text()
            for target in re.findall(r'\]\(([^)]+)\)', content):
                if '://' not in target and not target.startswith('#'):
                    with self.subTest(page=page, link=target):
                        self.assertTrue((ROOT / target.split('#')[0]).is_file())

    def test_per_user_assets(self):
        for name in (*GUIDES, 'LICENSE'):
            self.assertIn(name, manage_install.ASSETS)
            self.assertGreater((ROOT / name).stat().st_size, 0)

    def test_application_module_descriptions(self):
        for path in ROOT.glob('*.py'):
            with self.subTest(module=path.name):
                self.assertTrue(ast.get_docstring(ast.parse(path.read_text())))

    def test_current_release_notes(self):
        content = (ROOT / 'CHANGELOG.md').read_text()
        self.assertEqual(content.split('## ', 1)[1].splitlines()[0], release.VERSION)
        self.assertTrue(release.notes(content, 'v' + release.VERSION))
