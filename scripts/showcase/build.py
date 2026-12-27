"""Rebuild the localized app sites and store listings from the product repositories."""
import argparse
import hashlib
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


def translations(repo, code):
    file = repo / 'Localization' / (language(code) + '.lproj') / 'Localizable.strings'
    return {key: json.loads(value) for key, value in re.findall(
        r'^"([^"]+)"\s*=\s*(".*");$', file.read_text(), re.M)}


def demo_html(slug, assets, copy, strings):
    def label(key):
        return escape(strings[key])

    def image(name):
        return f'<img src="{assets}/demo-{name}.png" width="540" height="540" alt="">'

    def intro():
        return f'<h2>{escape(copy["title"])}</h2><p>{escape(copy["body"])}</p>'

    if slug == 'daysprout':
        cards = []
        for motif, name, states in [('apple', '苹果树', '萌芽 幼苗 舒展 繁茂 开花 结果'),
                                     ('rabbit', '月光兔', '酣睡 睁眼 抬头 立耳 长大 抱月')]:
            frames = ''.join(
                f'<span class="stage{" active" if i == 0 else ""}">{image(f"{motif}-{i}")}<span>{label(key)}</span></span>'
                for i, key in enumerate(states.split()))
            cards.append(f'''<figure><div class="widget {motif}">{frames}
<strong>{label("一起去旅行")}</strong><div class="remaining" hidden></div>
<time hidden></time></div><figcaption>{label(name)}</figcaption></figure>''')
        return f'''<section id="demo" class="demo growth">
<div>{intro()}<p class="note">{escape(copy["note"])}</p></div>
<div class="simulator" data-today="{label('今天')}" data-unit="{label('天')}">
<div class="pair">{''.join(cards)}</div>
<div class="controls" hidden><button type="button" data-play="{escape(copy['play'])}" data-pause="{escape(copy['pause'])}" aria-label="{escape(copy['play'])}"></button>
<input type="range" min="0" max="100" step="1" value="0" aria-label="{label('成长阶段')}">
<output aria-live="off">0%</output></div></div></section>'''

    items = [
        ('coat', '羊毛大衣', [('oak', '我的衣柜')]),
        ('sweater', '条纹毛衣', [('closet', '客房衣柜'), ('box', '毛衣与围巾')]),
        ('dress', '吊带连衣裙', [('basket', '度假收纳')]),
    ]
    buttons, paths = [], []
    for i, (art, name, locations) in enumerate(items):
        buttons.append(f'''<button type="button" aria-pressed="{str(i == 0).lower()}" aria-controls="place-{i}">
{image(art)}<span>{label(name)}</span></button>''')
        steps = ''.join(f'<figure>{image(icon)}<figcaption>{label(title)}</figcaption></figure>' for icon, title in locations)
        hidden = ' hidden' if i else ''
        paths.append(f'<div class="route" id="place-{i}"{hidden}>{steps}</div>')
    return f'''<section id="demo" class="demo finder"><div><h2>{escape(copy["title"])}</h2>
<div class="outfits">{''.join(buttons)}</div></div>
<div class="storage" aria-live="off"><div class="meta">{label('存放位置')}</div>{''.join(paths)}</div></section>'''


def page_html(slug, code, c, config, page, strings):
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
    if page:
        heading = f'<h2>{escape(t["plans"])}</h2>'
        if page == 'privacy':
            body = (f'<p>{escape(c["data"])}</p>{heading}<p>{escape(t["privacyPlans"])}</p>'
                    '<p><a href="https://www.apple.com/legal/privacy/">Apple</a> · '
                    '<a href="https://policies.google.com/privacy">Google</a></p>')
        elif page == 'terms':
            body = (f'<p>{escape(t["use"])}</p>{heading}<p>{escape(t["rewardTerms"])}</p>'
                    f'<p>{escape(t["renew"])}</p><p><a href="https://apps.apple.com/account/subscriptions">'
                    f'{escape(t["manage"])} ↗</a></p>')
        else:
            body = f'<p>{escape(c["tip"])}</p>'
        main = (f'<main class="prose"><div class="meta">{name} · {config["effectiveDate"]}</div>'
                f'<h1>{escape(t[page])}</h1>{body}<p>{escape(t["help"])}</p>{contact}</main>')
    else:
        cards = ''.join(f'<article>{art[i]}<div><h3>{escape(h)}</h3><p>{escape(body)}</p></div></article>'
                        for i, (h, body) in enumerate(c['features']))
        download = ''
        if config['appId']:
            download = f'<a href="https://apps.apple.com/app/id{int(config["appId"])}">App Store ↗</a>'
        demo = demo_html(slug, assets, c["demo"], strings)
        main = f'''<main><section class="hero"><div><div class="meta">iPhone &amp; iPad · iOS 17+</div>
<h1>{escape(c["hero"])}</h1><p>{escape(c["intro"])}</p>
<div class="links">{download}<a href="#demo">{escape(c["subtitle"])} ↓</a><a href="{home}/support">{t["support"]} ↗</a></div></div>
<div class="scene" aria-hidden="true">{"".join(art)}</div></section>
{demo}
<section id="tour"><h2>{escape(c["subtitle"])}</h2><div class="features">{cards}</div></section>
</main><script defer src="{assets}/demo.js"></script>'''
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


def listing(app, code, c, saved=None):
    lang, t = language(code), LANGS[code]
    home = ORIGIN + route(app.lower(), code)
    # Use the website only to seed a new locale. Store copy is edited in AppStore/metadata.
    if saved is None:
        name, subtitle = c['name'], c['subtitle']
        promo, keywords, whats_new = c['intro'], c['keywords'], ''
        description = '\n\n'.join([promo, *[h+'\n'+p for h, p in c['features']], c['data'],
                                    'iOS 17+ · iPadOS 17+', t['terms']+'  '+home+'/terms',
                                    t['privacy']+'  '+home+'/privacy'])
    else:
        if saved['locale'] != code:
            raise ValueError(f'Unexpected store locale for {app} {code}')
        info, version = saved['appInfo'], saved['version']
        name, subtitle = info['name'], info['subtitle']
        promo, keywords = version['promotionalText'], version['keywords']
        description, whats_new = version['description'], version.get('whatsNew', '')
    if (not 2 <= len(name) <= 30 or not 1 <= len(subtitle) <= 30 or not 1 <= len(keywords.encode()) <= 100
            or not 1 <= len(promo) <= 170 or not 1 <= len(description) <= 4000 or len(c['features']) != 4):
        raise ValueError(f'{app} {code} listing length')
    group = c['name'] + ' Pro'
    subscriptions = saved['subscriptions'] if saved else dict(group=group,
        weekly=dict(name=group, description=t['weekly']),
        yearly=dict(name=group, description=t['yearly']))
    return dict(language=lang, locale=code,
                appInfo=dict(name=name, subtitle=subtitle, privacyPolicyUrl=home+'/privacy'),
                version=dict(description=description, keywords=keywords, promotionalText=promo,
                             whatsNew=whats_new, supportUrl=home+'/support', marketingUrl=home),
                termsUrl=home+'/terms', subscriptions=subscriptions, art=c['features'])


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
    product_ids = {'weekly': settings.get('PRO_WEEK_ID', ''), 'yearly': settings.get('PRO_YEAR_ID', '')}
    records = {}
    for folder in [target/'assets', source/'preview/assets']:
        folder.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(HERE/'site.css', folder/'site.css')
        shutil.copyfile(source/'demo.js', folder/'demo.js')
        for asset in (source/'assets').glob('demo-*.png'):
            shutil.copyfile(asset, folder/asset.name)
        icon = next((repo/'App/Assets.xcassets/AppIcon.appiconset').glob('*.png'))
        shutil.copyfile(icon, folder/'icon.png')
        for i in range(4):
            shutil.copyfile(source/f'assets/art{i}.png', folder/f'art{i}.png')
    # The public URL changes only when the deployed file changes. Keep file:// previews plain.
    versions = {name: hashlib.sha256((target/'assets'/name).read_bytes()).hexdigest()[:12]
                for name in ('site.css', 'demo.js')}
    for code in LANGS:
        c = json.loads((source/'content'/(code+'.json')).read_text())
        if c['name'] != settings['APP_DISPLAY_NAME_ZH' if code.startswith('zh') else 'APP_DISPLAY_NAME']:
            raise ValueError(f'Unexpected name in {app} {code}')
        if not site_only:
            metadata = store/f'metadata/{code}.json'
            saved = json.loads(metadata.read_text()) if metadata.exists() else None
            entry = records[code] = listing(app, code, c, saved)
            write(metadata, entry)
            fields = {**entry['appInfo'], **entry['version'], 'termsUrl':entry['termsUrl']}
            fields['subscriptions.group'] = entry['subscriptions']['group']
            for period in ('weekly', 'yearly'):
                fields[f'subscriptions.{period}.productId'] = product_ids[period]
                for field in ('name', 'description'):
                    fields[f'subscriptions.{period}.{field}'] = entry['subscriptions'][period][field]
            write(store/f'reference/{code}/listing.txt','\n\n'.join(k+'\n'+v for k,v in fields.items() if v)+'\n')
        strings = translations(repo, code)
        for page in PAGES:
            html = page_html(slug, code, c, config, page, strings)
            path = route(slug, code, page)[1:]
            public = html
            for name, version in versions.items():
                url = f'/{slug}/assets/{name}'
                public = public.replace(f'"{url}"', f'"{url}?v={version}"')
            write(ROOT/path/'index.html', public)
            # An offline copy navigates between files even without a local server.
            def relative(m):
                file = m[1] if '/assets/' in m[1] else m[1]+'/index.html'
                return '="'+os.path.relpath(file, path)+'"'
            offline = re.sub(r'="/('+slug+r'[^"]*)"', relative, html)
            write(source/'preview'/Path(path).relative_to(slug)/'index.html', offline)
    if site_only:
        print(app, len(LANGS) * len(PAGES), 'pages, AppStore unchanged')
        return
    write(store/'index.html', (HERE/'gallery.html').read_text().replace('__PRODUCT_IDS__', json.dumps(product_ids).replace('<',r'\u003c')).replace('__DATA__',
          json.dumps(records,ensure_ascii=False).replace('<',r'\u003c')))
    save_release(store/'release.json',dict(appId=config['appId'],bundleId='com.zz.'+slug, platform='IOS',
          version=settings['MARKETING_VERSION'],firstRelease=True,suggestedPrimaryLocale='en-US',
          suggestedSkuIfNew=app.upper()+'-IOS-001', copyright='2026 '+app,
          primaryCategory='PRODUCTIVITY' if app=='DaySprout' else 'LIFESTYLE',secondaryCategory='UTILITIES',
          releaseType='MANUAL',supportEmail=config['supportEmail'],website=ORIGIN+'/'+slug,
          review=dict(contactEmail=config['supportEmail'],contactFirstName='',contactLastName='',
                      contactPhone='',demoAccountRequired=False),
          subscriptions=product_ids,
          devices=dict(iPhone=dict(width=1290,height=2796,group=''),
                      iPad=dict(width=2048,height=2732,group='IPAD_13_PROFILE'))))
    print(app,len(records),'locales,',len(records)*4,'pages')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--site-only', action='store_true', help='Build website and offline previews, leave AppStore untouched')
    args = parser.parse_args()
    for name in ('DaySprout','FoldNest'):
        build(name, site_only=args.site_only)
