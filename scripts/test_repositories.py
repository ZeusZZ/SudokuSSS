from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from repositories import checkout


class RepositoriesTests(unittest.TestCase):
    def test_layouts_and_override(self):
        with TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True):
            site = Path(temp).resolve() / 'project folder/SudokuSSS'
            site.mkdir(parents=True)
            near, far = site.parent / 'DocStore', site.parent.parent / 'DocStore'
            def resolve():
                return checkout('DocStore', 'DOCSTORE_SOURCE', 'package.json', site)
            for directory in (near, far):
                directory.mkdir()
                (directory / 'package.json').touch()
                self.assertEqual(resolve(), directory)
                (directory / 'package.json').unlink()
            (near / 'package.json').touch()
            (far / 'package.json').touch()
            with self.assertRaises(SystemExit):
                resolve()
            os.environ['DOCSTORE_SOURCE'] = str(far)
            self.assertEqual(resolve(), far)
            os.environ['DOCSTORE_SOURCE'] = str(site)
            with self.assertRaises(SystemExit):
                resolve()
