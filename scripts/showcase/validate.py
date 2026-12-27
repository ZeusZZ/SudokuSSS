"""Offline checks for the Xcode localizations, store metadata, art and file previews."""
import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path
from html import escape
from build import ROOT, LANGS, PAGES, checkout, language, route


def dimensions(path):
    with path.open('rb') as f:
        if path.suffix == '.png':
            assert f.read(8) == b'\x89PNG\r\n\x1a\n', path
            f.seek(16)
            w, h, depth, kind = struct.unpack('>IIBB', f.read(10))
            assert kind == 2 and depth == 8, (path, depth, kind)
            return w, h
        assert f.read(2) == b'\xff\xd8', path
        while f.read(1) == b'\xff':
            marker = f.read(1)
            size = int.from_bytes(f.read(2), 'big')
            if marker in (b'\xc0', b'\xc2'):
                depth, h, w, channels = struct.unpack('>BHHB', f.read(6))
                assert depth == 8 and channels == 3, path
                return w, h
            f.seek(size - 2, 1)
    raise ValueError(path)


def strings(path):
    return json.loads(subprocess.check_output(['plutil','-convert','json','-o','-',str(path)]))


def verify(app):
    repo = checkout(app, app.upper() + '_SOURCE', 'website/config.json')
    store = repo/'AppStore'
    config = json.loads((repo/'website/config.json').read_text())
    lang_root = repo/'Localization'
    assert {p.stem for p in lang_root.glob('*.lproj')} == {language(k) for k in LANGS}
    assert {p.stem for p in (store/'metadata').glob('*.json')} == set(LANGS)
    assert dimensions(store/'creative/header.png') == (3840,1646)
    zh = strings(lang_root/'zh-Hans.lproj/Localizable.strings')
    for folder in ('App', 'Widget', 'Shared', 'website'):
        for file in (repo/folder).glob('*.swift'):
            literals = re.findall(r'"([^"\n]*[一-龿][^"\n]*)"', file.read_text())
            assert set(literals) <= zh.keys(), (file, set(literals)-zh.keys())
    for code in LANGS:
        lang = language(code)
        bundle = lang_root/(lang+'.lproj')
        data = strings(bundle/'Localizable.strings')
        info = strings(bundle/'InfoPlist.strings')
        assert data.keys() == zh.keys(), (app,lang)
        for key, value in data.items():
            assert value and key.count('%@') == value.count('%@'), (lang,key)
            if lang not in ('zh-Hans','zh-Hant','ja'):
                assert not re.search('[一-龿]',value), (lang,key,value)
        if app == 'FoldNest':
            assert info['NSCameraUsageDescription']
        entry = json.loads((store/f'metadata/{code}.json').read_text())
        expected = ('日芽' if app=='DaySprout' else '衣格') if lang.startswith('zh') else app
        assert info['CFBundleDisplayName'] == expected
        title = entry['appInfo']['name']
        assert title.startswith(expected) and 2 <= len(title) <= 30, (app, lang, title)
        assert data['日芽' if app=='DaySprout' else '衣格'] == expected
        for item, page in zip([entry['version']['marketingUrl'],entry['version']['supportUrl'],
                               entry['appInfo']['privacyPolicyUrl'],entry['termsUrl']], PAGES):
            assert item == 'https://zzdd.site' + route(app.lower(), code, page)
            preview = repo/'website/preview'/Path(route(app.lower(),code,page)[1:]).relative_to(app.lower())/'index.html'
            live = ROOT / route(app.lower(), code, page)[1:] / 'index.html'
            for source in (preview, live):
                html = source.read_text()
                assert not re.search('Firebase|AdMob', html), source
                for key, pages in [('privacyPlans', ['privacy']), ('rewardTerms', ['terms']), ('renew', ['terms'])]:
                    assert (escape(LANGS[code][key]) in html) == (page in pages), (source, key)
                assert ('demo.js' in html) == (not page), source
                if not page:
                    if config['appId']:
                        assert 'https://apps.apple.com/app/id' + str(config['appId']) in html, source
                    if app == 'DaySprout':
                        assert html.count('class="stage') == 12 and 'type="range"' in html, source
                    else:
                        hero, below = html.split('</section>', 1)
                        assert 'class="scene"' in hero and hero.count('assets/art') == 4, source
                        assert below.index('class="demo finder"') < below.index('id="tour"'), source
                        assert html.count('aria-controls="place-') == 3, source
            for link in re.findall(r'(?:src|href)="(/[^"]+/assets/[^"]+)"', live.read_text()):
                path, _, query = link.partition('?')
                asset = ROOT / path[1:]
                assert asset.is_file(), (live, link)
                if asset.suffix in ('.css', '.js'):
                    assert query == 'v=' + hashlib.sha256(asset.read_bytes()).hexdigest()[:12], (live, link)
            for link in re.findall(r'(?:href|src)="([^"]+)"',preview.read_text()):
                if not link.startswith(('https:', 'mailto:', '#')):
                    assert (preview.parent/link).is_file(), (preview,link)
        for device, size in [('iPhone',(1290,2796)),('iPad',(2048,2732))]:
            for i in range(1,5):
                assert dimensions(store/f'screenshots/{code}/{device}/0{i}.jpg') == size
        assert dimensions(store/f'creative/search/{code}.jpg') == (3840,2560)
    print(app, len(zh), 'keys, 14 languages, 112 posters, 15 creative assets and 56 previews verified')


if __name__ == '__main__':
    for app in ['FoldNest','DaySprout']:
        verify(app)
