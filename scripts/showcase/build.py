"""Rebuild the localized app sites and store listings from the product repositories."""
import argparse
import json
import os
import re
import shutil
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from repositories import checkout

LANGS = json.loads((HERE / 'locales.json').read_text())
PAGES = ('', 'support', 'privacy', 'terms')
ORIGIN = 'https://zzdd.site'


def write(file, text):
    file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, dict):
        text = json.dumps(text, ensure_ascii=False, indent=2) + '\n'
    file.write_text(text, encoding='utf-8')


def language(code):
    return code if code.startswith('zh') else code.split('-')[0]


def route(slug, code, page=''):
    lang = language(code)
    prefix = {'en': '', 'zh-Hans': 'zh'}.get(lang, lang)
    return '/' + '/'.join(x for x in (slug, prefix, page) if x)


def page_html(slug, code, c, config, page):
    lang, t = language(code), LANGS[code]
    name = escape(c['name'])
    home = route(slug, code)
    url = route(slug, code, page)
    title = name + ' · ' + escape(t[page] if page else c['subtitle'])
    email = config['supportEmail']
    contact = f'<a href="mailto:{email}">{email}</a>'
    assets = f'/{slug}/assets'
    nav = ''.join(f'<a href="{home}/{p}">{t[p]}</a>' for p in PAGES[1:])
    switch = ''.join(f'<a lang="{language(k)}" href="{route(slug,k,page)}">{v["label"]}</a>'
                     for k, v in LANGS.items())
    alts = ''.join(f'<link rel="alternate" hreflang="{language(k)}" href="{ORIGIN}{route(slug,k,page)}">'
                   for k in LANGS)
    art = [f'<img src="{assets}/art{i}.png" alt="">' for i in range(4)]
    notice = escape(c['ads'])
    plans = f'<h2>{t["plans"]}</h2><p>{notice}</p><p>{t["renew"]}</p>'
    if page:
        contents = {
            'support': f'<p>{escape(c["tip"])}</p><p>{t["help"]}</p>{contact}',
            'privacy': f'<p>{escape(c["data"])}</p><p>{t["help"]}</p>{contact}',
            'terms': f'<p>{t["use"]}</p><p>{escape(c["tip"])}</p>{contact}',
        }
        main = f'<main class="prose"><div class="meta">{name} · {config["effectiveDate"]}</div><h1>{t[page]}</h1>{contents[page]}{plans}<p><a href="https://support.apple.com/118428">Apple · {t["support"]}</a></p></main>'
    else:
        cards = ''.join(f'<article>{art[i]}<div><h3>{escape(h)}</h3><p>{escape(body)}</p></div></article>'
                        for i, (h, body) in enumerate(c['features']))
        download = ''
        if config['appId']:
            download = f'<a href="https://apps.apple.com/app/id{int(config["appId"])}">App Store ↗</a>'
        main = f'''<main><section class="hero"><div><div class="meta">iPhone &amp; iPad · iOS 17+</div>
<h1>{escape(c["hero"])}</h1><p>{escape(c["intro"])}</p>
<div class="links">{download}<a href="#tour">{escape(c["subtitle"])} ↓</a><a href="{home}/support">{t["support"]} ↗</a></div></div>
<div class="scene" aria-hidden="true">{"".join(art)}</div></section>
<section id="tour"><h2>{escape(c["subtitle"])}</h2><div class="features">{cards}</div></section>
<aside>{plans}<a href="{home}/terms">{t["terms"]} →</a></aside></main>'''
    return f'''<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{escape(c['intro'] if not page else title)}">
<link rel="canonical" href="{ORIGIN}{url}">{alts}
<link rel="icon" href="{assets}/icon.png"><link rel="stylesheet" href="{assets}/site.css"></head>
<body class="{slug}"><header><a class="brand" href="{home}"><img src="{assets}/icon.png" alt="">{name}</a>
<nav>{nav}<details><summary>{t["label"]}</summary><div>{switch}</div></details></nav></header>
{main}
<footer><span>© 2026 {name}</span>{nav}{contact}</footer></body></html>
'''


def listing(app, code, c):
    lang, t = language(code), LANGS[code]
    home = ORIGIN + route(app.lower(), code)
    name, subtitle = c['name'], c['subtitle']
    description = '\n\n'.join([c['intro'], *[h+'\n'+p for h, p in c['features']], c['data'],
                                'iOS 17+ · iPadOS 17+', t['terms']+'  '+home+'/terms',
                                t['privacy']+'  '+home+'/privacy'])
    if (max(len(name), len(subtitle)) > 30 or len(c['keywords'].encode()) > 100
            or len(c['intro']) > 170 or len(description) > 4000 or len(c['features']) != 4):
        raise ValueError(f'{app} {code} listing length')
    group = name + ' Pro'
    return dict(language=lang, locale=code,
                appInfo=dict(name=name, subtitle=subtitle, privacyPolicyUrl=home+'/privacy'),
                version=dict(description=description, keywords=c['keywords'], promotionalText=c['intro'],
                             whatsNew='', supportUrl=home+'/support', marketingUrl=home),
                termsUrl=home+'/terms', subscriptions=dict(group=group,
                    weekly=dict(name=group, description=t['weekly']),
                    yearly=dict(name=group, description=t['yearly'])), art=c['features'])


def save_release(file, defaults):
    # Preserve App Store Connect settings entered after the first generation.
    if file.exists():
        saved = json.loads(file.read_text())
        if saved['bundleId'] != defaults['bundleId']:
            raise ValueError(f'Unexpected bundle ID in {file}')
        if saved.get('appId') and defaults['appId'] and str(saved['appId']) != str(defaults['appId']):
            raise ValueError(f'Conflicting App Store IDs in {file} and website/config.json')
        version = defaults['version']
        app_id = defaults['appId'] or saved.get('appId', '')
        defaults.update(saved, version=version, appId=str(app_id))
    write(file, defaults)


def build(app, site_only=False):
    repo = checkout(app, app.upper()+'_SOURCE', 'website/config.json')
    source, store, slug = repo/'website', repo/'AppStore', app.lower()
    target = ROOT/slug
    config = json.loads((source/'config.json').read_text())
    settings = dict(re.findall(r'^(\w+) = (.+)$', (repo/'Base.xcconfig').read_text(), re.M))
    records = {}
    for folder in [target/'assets', source/'preview/assets']:
        folder.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(HERE/'site.css', folder/'site.css')
        icon = next((repo/'App/Assets.xcassets/AppIcon.appiconset').glob('*.png'))
        shutil.copyfile(icon, folder/'icon.png')
        for i in range(4):
            shutil.copyfile(source/f'assets/art{i}.png', folder/f'art{i}.png')
    for code in LANGS:
        c = json.loads((source/'content'/(code+'.json')).read_text())
        if c['name'] != settings['APP_DISPLAY_NAME_ZH' if code.startswith('zh') else 'APP_DISPLAY_NAME']:
            raise ValueError(f'Unexpected name in {app} {code}')
        if not site_only:
            entry = records[code] = listing(app, code, c)
            write(store/f'metadata/{code}.json', entry)
            fields = {**entry['appInfo'], **entry['version'], 'termsUrl':entry['termsUrl']}
            write(store/f'reference/{code}/listing.txt','\n\n'.join(k+'\n'+v for k,v in fields.items() if v)+'\n')
        for page in PAGES:
            html = page_html(slug, code, c, config, page)
            path = route(slug, code, page)[1:]
            write(ROOT/path/'index.html', html)
            # An offline copy navigates between files even without a local server.
            def relative(m):
                file = m[1] if '/assets/' in m[1] else m[1]+'/index.html'
                return '="'+os.path.relpath(file, path)+'"'
            offline = re.sub(r'="/('+slug+r'[^"]*)"', relative, html)
            write(source/'preview'/Path(path).relative_to(slug)/'index.html', offline)
    if site_only:
        print(app, len(LANGS) * len(PAGES), 'pages, AppStore unchanged')
        return
    write(store/'index.html', (HERE/'gallery.html').read_text().replace('__DATA__',
          json.dumps(records,ensure_ascii=False).replace('<',r'\u003c')))
    save_release(store/'release.json',dict(appId=config['appId'],bundleId='com.zz.'+slug, platform='IOS',
          version=settings['MARKETING_VERSION'],firstRelease=True,suggestedPrimaryLocale='en-US',
          suggestedSkuIfNew=app.upper()+'-IOS-001', copyright='2026 '+app,
          primaryCategory='PRODUCTIVITY' if app=='DaySprout' else 'LIFESTYLE',secondaryCategory='UTILITIES',
          releaseType='MANUAL',supportEmail=config['supportEmail'],website=ORIGIN+'/'+slug,
          review=dict(contactEmail=config['supportEmail'],contactFirstName='',contactLastName='',
                      contactPhone='',demoAccountRequired=False),
          subscriptions=dict(weekly='',yearly=''),devices=dict(iPhone=dict(width=1290,height=2796,group=''),
                      iPad=dict(width=2048,height=2732,group='IPAD_13_PROFILE'))))
    print(app,len(records),'locales,',len(records)*4,'pages')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--site-only', action='store_true', help='Build website and offline previews, leave AppStore untouched')
    args = parser.parse_args()
    for name in ('DaySprout','FoldNest'):
        build(name, site_only=args.site_only)
