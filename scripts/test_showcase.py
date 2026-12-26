import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from showcase import build


class ProductWebsiteTest(unittest.TestCase):
    def test_keep_release_settings_on_refresh(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / 'release.json'
            saved = dict(bundleId='com.zz.daysprout', appId='123', version='1.0', firstRelease=False,
                         review={'contactPhone': 'example'}, subscriptions={'yearly': 'example'})
            file.write_text(json.dumps(saved))
            defaults = dict(bundleId=saved['bundleId'], version='1.1', appId='', firstRelease=True)
            build.save_release(file, defaults.copy())
            self.assertEqual(json.loads(file.read_text()), dict(saved, version='1.1'))
            with self.assertRaises(ValueError):
                build.save_release(file, dict(defaults, appId='999'))

    def test_site_only_preserves_metadata_and_applies_notice_to_both_outputs(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'DaySprout'
            website = repo / 'website'
            for folder in ['App/Assets.xcassets/AppIcon.appiconset','website/content','website/assets','AppStore']:
                (repo / folder).mkdir(parents=True)
            (repo / 'Base.xcconfig').write_text('APP_DISPLAY_NAME = DaySprout\n')
            (repo / 'App/Assets.xcassets/AppIcon.appiconset/icon.png').touch()
            for i in range(4):
                (website / f'assets/art{i}.png').touch()
            (website / 'config.json').write_text(json.dumps(dict(appId='', supportEmail='a@example.org', effectiveDate='2026-12-27')))
            (website / 'content/en-US.json').write_text(json.dumps(dict(name='DaySprout', subtitle='Demo',
                hero='Hello', intro='Intro', features=[], ads='AdMob & Firebase', tip='Tip', data='Data')))
            (repo / 'AppStore/release.json').write_text('preserved')
            with patch.object(build, 'ROOT', Path(tmp)), patch.object(build, 'checkout', return_value=repo), \
                    patch.object(build, 'LANGS', {'en-US': build.LANGS['en-US']}):
                build.build('DaySprout', site_only=True)
            self.assertEqual((repo / 'AppStore/release.json').read_text(), 'preserved')
            self.assertFalse((repo / 'AppStore/metadata').exists())
            for root in [Path(tmp) / 'daysprout', website / 'preview']:
                for page in build.PAGES:
                    self.assertIn('AdMob &amp; Firebase', (root / page / 'index.html').read_text())
