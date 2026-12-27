from collections import defaultdict
from html import escape
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from showcase import build


class ProductWebsiteTest(unittest.TestCase):
    def test_store_copy_survives_website_changes(self):
        site = dict(name='DaySprout', subtitle='Website', keywords='calendar', intro='Start here',
                    features=[['title', 'body']] * 4, data='Data')
        entry = build.listing('DaySprout', 'en-US', site)
        entry['appInfo'].update(name='DaySprout - Countdown Widgets', subtitle='Birthday reminders')
        entry['subscriptions']['weekly'].update(name='DaySprout Pro Weekly', description='All designs')
        entry['version'].update(description='Store description', keywords='travel,exam',
                                promotionalText='Store promotion', whatsNew='Release notes')
        refreshed = build.listing('DaySprout', 'en-US', dict(site, intro='New intro'), entry)
        self.assertEqual(refreshed, entry)
        self.assertEqual(refreshed['subscriptions']['group'], 'DaySprout Pro')
        entry['version']['keywords'] = '日' * 34
        with self.assertRaises(ValueError):
            build.listing('DaySprout', 'en-US', site, entry)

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

    def test_site_only_preserves_metadata_and_limits_plans_to_policies(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'DaySprout'
            website = repo / 'website'
            for folder in ['App/Assets.xcassets/AppIcon.appiconset','website/content','website/assets','AppStore']:
                (repo / folder).mkdir(parents=True)
            (repo / 'Base.xcconfig').write_text('APP_DISPLAY_NAME = DaySprout\n')
            (repo / 'App/Assets.xcassets/AppIcon.appiconset/icon.png').touch()
            for i in range(4):
                (website / f'assets/art{i}.png').touch()
            (website / 'demo.js').touch()
            (website / 'config.json').write_text(json.dumps(dict(appId='', supportEmail='a@example.org', effectiveDate='2026-12-27')))
            (website / 'content/en-US.json').write_text(json.dumps(dict(name='DaySprout', subtitle='Demo',
                hero='Hello', intro='Intro', features=[], demo=dict(title='Time', body='Demo', note='Note', play='Play', pause='Pause'), tip='Tip', data='Data')))
            (repo / 'AppStore/release.json').write_text('preserved')
            with patch.object(build, 'ROOT', Path(tmp)), patch.object(build, 'checkout', return_value=repo), \
                    patch.object(build, 'translations', return_value=defaultdict(lambda: 'Label')), \
                    patch.object(build, 'LANGS', {'en-US': build.LANGS['en-US']}):
                build.build('DaySprout', site_only=True)
                home = Path(tmp) / 'daysprout/index.html'
                before = home.read_text()
                (website / 'demo.js').write_text('// changed')
                build.build('DaySprout', site_only=True)
                after = home.read_text()
                self.assertNotEqual(before.split('demo.js?v=')[1], after.split('demo.js?v=')[1])
                self.assertEqual(before.split('demo.js?v=')[0], after.split('demo.js?v=')[0])
                self.assertNotIn('?v=', (website / 'preview/index.html').read_text())
            self.assertEqual((repo / 'AppStore/release.json').read_text(), 'preserved')
            self.assertFalse((repo / 'AppStore/metadata').exists())
            for root in [Path(tmp) / 'daysprout', website / 'preview']:
                for page in build.PAGES:
                    html = (root / page / 'index.html').read_text()
                    text = build.LANGS['en-US']
                    self.assertEqual(escape(text['plans']) in html, page in ('privacy', 'terms'))
                    self.assertEqual(escape(text['privacyPlans']) in html, page == 'privacy')
                    self.assertEqual(escape(text['rewardTerms']) in html, page == 'terms')
                    self.assertEqual(escape(text['renew']) in html, page == 'terms')
                    self.assertEqual('demo.js' in html, not page)
                    self.assertEqual(html.count('class="stage'), 0 if page else 12)
