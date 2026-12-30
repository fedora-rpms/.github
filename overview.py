"""Generate the public fedora-rpms organization profile."""
import base64
import bz2
import gzip
import json
import lzma
import os
import re
import subprocess
import time
import tomllib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ORG = 'https://github.com/fedora-rpms'
API = 'https://api.github.com/repos/'
HOST = 'https://copr.fedorainfracloud.org'
PROJECT = 'vertigo-red/packages'
COPR = f'{HOST}/coprs/{PROJECT}'
DOWNLOAD = f'https://download.copr.fedorainfracloud.org/results/{PROJECT}'
TARGETS = {'F44': 'fedora-44-x86_64', 'F45': 'fedora-45-x86_64',
           'Rawhide': 'fedora-rawhide-x86_64'}
PROFILE = Path('profile/README.md')
PACKAGES = tomllib.loads(Path('packages.toml').read_text())
NUM = r'[0-9]+(?:\.[0-9]+)*'


def fetch(url):
    headers = {'User-Agent': 'fedora-rpms-package-overview/1.0'}
    if url.startswith(API) and os.getenv('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers=headers), timeout=15) as response:
                return response.read()
        except OSError as exc:
            if attempt == 2 or isinstance(exc, HTTPError) and exc.code < 500:
                raise
            time.sleep(2 ** attempt)


def data(url):
    return json.loads(fetch(url))


def version(tag):
    match = re.fullmatch(r'[vV]?(' + NUM + ')', tag.strip())
    if not match:
        raise ValueError(f'Unsupported version {tag!r}')
    return match[1]


def spec(name):
    item = data(f'{API}fedora-rpms/{name}/contents/{name}.spec')
    content = base64.b64decode(item['content']).decode()
    return version(re.findall(r'(?im)^Version:[ \t]*(\S+)', content)[0])


class Release(NamedTuple):
    number: str
    url: str
    prerelease: bool = False


def github_release(repo):
    releases = data(f'{API}{repo}/releases?per_page=30')
    published = (r for r in releases if not r['draft'] and r.get('published_at'))
    for item in sorted(published, key=lambda r: r['published_at'], reverse=True):
        tag = item['tag_name']
        match = re.fullmatch(
            rf'[vV]?({NUM})(?:[-._]?(?:pre(?:view)?|alpha|beta|rc|dev|nightly|canary)(?:[.-]?\d+)*)?',
            tag, re.I)
        if match:
            return Release(match[1], item['html_url'], item['prerelease'])


def upstream(cfg):
    if cfg.get('manual'):
        return None
    if 'github' in cfg:
        repo = cfg['github']
        release = github_release(repo)
        if release:
            return release
        tags = data(API + repo + '/tags?per_page=100')
        root = f'https://github.com/{repo}/tree/'
    else:
        repo = cfg['gitlab']
        tags = data('https://gitlab.gnome.org/api/v4/projects/' +
                    quote(repo, safe='') + '/repository/tags?per_page=100')
        root = f'https://gitlab.gnome.org/{repo}/-/tags/'
    stable = [t['name'] for t in tags if re.fullmatch('[vV]?' + NUM, t['name'])]
    if not stable and cfg.get('cmake_fallback') and 'github' in cfg:
        item = data(f'{API}{repo}/contents/CMakeLists.txt')
        content = base64.b64decode(item['content']).decode()
        match = re.search(r'(?im)^\s*project\(\s*[^\s)]+\s+VERSION\s+(' + NUM + r')(?=[\s)])', content)
        if not match:
            raise ValueError(f'No CMake project version in {repo}')
        return Release(version(match[1]), item['html_url'])
    tag = max(stable, key=lambda x: tuple(map(int, version(x).split('.'))))
    return Release(version(tag), root + quote(tag))


def compare(a, b):
    import rpm
    return rpm.labelCompare(a, b)


def primary(target):
    url = f'{DOWNLOAD}/{target}/'
    index = ET.fromstring(fetch(url + 'repodata/repomd.xml'))
    path = index.find("./{*}data[@type='primary']/{*}location").attrib['href']
    raw = fetch(url + path)
    if path.endswith('.zst'):
        raw = subprocess.check_output(['zstd', '-dc'], input=raw)
    for ext, decompress in [('.gz', gzip.decompress), ('.xz', lzma.decompress),
                            ('.bz2', bz2.decompress)]:
        if path.endswith(ext):
            raw = decompress(raw)
    root = ET.fromstring(raw)
    if root.tag.split('}')[-1] != 'metadata':
        raise ValueError('Unexpected primary XML')
    result = {}
    for pkg in root.findall('{*}package'):
        name = pkg.findtext('{*}name')
        if name not in PACKAGES or pkg.findtext('{*}arch') not in ('x86_64', 'noarch'):
            continue
        v = pkg.find('{*}version').attrib
        evr = (v.get('epoch','0'), v['ver'], v['rel'])
        location = pkg.find('{*}location').attrib['href']
        print(target, name, location)
        match = re.search(r'(?:^|/)(\d+)-', location)
        build = int(match[1]) if match else 0
        if name not in result or compare(evr, result[name][0]) > 0:
            result[name] = evr, build
    return result


def resolve(name, target, evr, candidates):
    for item in candidates:
        if target not in item.get('chroots', [target]):
            continue
        bid = int(item['id'])
        query = urlencode(dict(build_id=bid, chrootname=target))
        result = data(HOST + '/api_3/build-chroot/built-packages?' + query)
        for pkg in result.get('packages') or []:
            if (pkg['name'] == name and pkg['arch'] in ('noarch', 'x86_64')
                    and (str(pkg.get('epoch') or 0), pkg['version'], pkg['release']) == evr):
                return bid
    return 0


def builds(name, repos):
    params = urlencode(dict(ownername='vertigo-red', projectname='packages',
                            packagename=name, limit=5))
    items = data(HOST + '/api_3/build/list?' + params)['items']
    if not items:
        return {}
    for target, pkgs in repos.items():
        if pkgs and name in pkgs and not pkgs[name][1]:
            evr = pkgs[name][0]
            bid = attempt(resolve, name, target, evr, items)
            if bid:
                pkgs[name] = evr, bid
            else:
                print(f'Unresolved build: {name} {target} {evr}')
    bid = int(items[0]['id'])
    rows = data(f'{HOST}/api_3/build-chroot/list?build_id={bid}')['items']
    return {r['name']: (bid, r['state']) for r in rows}


def attempt(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:
        print(f'::warning::{fn.__name__} {args[0]} failed: {exc}')
        return None


def mark(v, latest):
    if not latest or not re.fullmatch(NUM, v):
        return '⚪ '
    diff = compare(('0', v, ''), ('0', latest, ''))
    return '🟡 ' if diff < 0 else '🟢 ' if diff == 0 else '🟣 '


def cell(name, target, packages, status, latest):
    page = f'{COPR}/package/{name}/'
    current = (packages or {}).get(name)
    published = 0
    text = 'Unknown' if packages is None else '—'
    if current:
        (_, v, _), published = current
        if published:
            page = f'{COPR}/build/{published}/'
        text = mark(v, latest) + re.sub(r'[^a-zA-Z0-9.+~^_-]', '?', v)
    result = f'[{text}]({page})'
    bid, state = (status or {}).get(target, (0, ''))
    if bid > published:
        if state == 'failed':
            result += f' [🔴 Failed]({DOWNLOAD}/{target}/{bid:08d}-{name}/builder-live.log.gz)'
        elif state in ('running', 'starting', 'pending', 'waiting', 'importing', 'forked'):
            result += f' [🔵 Building]({COPR}/build/{bid}/)'
    return result


def collect(name, repos):
    cfg = PACKAGES[name]
    if cfg.get('untracked'):
        return None, None, {}
    return attempt(spec, name), attempt(upstream, cfg), attempt(builds, name, repos)


def render(rows, repos):
    workflow = ORG + '/.github/actions/workflows/packages.yml'
    lines = ['# Fedora RPM Packages', '',
             'Unofficial RPM packages for Fedora Linux, built on Fedora Copr.', '',
             f'[Copr repository]({COPR}/) · [Build history]({COPR}/builds/) · [Last check]({workflow})', '',
             '```bash', 'sudo dnf copr enable vertigo-red/packages', '```', '',
             '## Package overview', '',
             'Published versions for x86_64, including noarch packages. Select a package for its sources or a version for build details.', '',
             '| Package | Latest | Spec | ' + ' | '.join(TARGETS) + ' |',
             '|---|---|---|---|---|---|']
    for name, cfg in PACKAGES.items():
        local, release, status = rows[name]
        link = f'{ORG}/{name}'
        fields = [f"[{cfg['title']}]({link})"]
        if cfg.get('untracked'):
            fields += ['Untracked', '—']
        else:
            if release:
                label = ' `pre-release`' if release.prerelease else ''
                fields.append(f'[{release.number}]({release.url}){label}')
            else:
                fields.append('Manual' if cfg.get('manual') else 'Unknown')
            prefix = mark(local, release.number) if local and release else ''
            fields.append(f"[{prefix}{local or 'Unknown'}]({link}/blob/HEAD/{name}.spec)")
        for target in TARGETS.values():
            fields.append('—' if cfg.get('untracked') else
                          cell(name, target, repos[target], status, release and release.number))
        lines.append('| ' + ' | '.join(fields) + ' |')
    lines += ['', 'Latest includes GitHub pre-releases. Colors compare numeric versions only.', '',
              '🟢 Matches upstream · 🟡 Behind · 🟣 Ahead · ⚪ No comparison', '',
              '🔴 Failed and 🔵 Building refer to a newer attempt. The version shown remains available.',
              '', '— Missing or untracked · Unknown = check unavailable. Versions exclude RPM release numbers.', '']
    if any(v[2] is None for v in rows.values()):
        lines += ['> Some build statuses are unavailable. Check the Copr build history.', '']
    lines += [f'[![Package overview]({workflow}/badge.svg)]({workflow}) · Scheduled every six hours.', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    with ThreadPoolExecutor(max_workers=4) as pool:
        repos = dict(zip(TARGETS.values(), pool.map(lambda t: attempt(primary, t), TARGETS.values())))
        rows = dict(zip(PACKAGES, pool.map(lambda n: collect(n, repos), PACKAGES)))
    if not any(repos.values()) and 'Last check' in PROFILE.read_text():
        raise SystemExit('No matching RPM metadata. Keeping previous profile.')
    PROFILE.write_text(render(rows, repos))
