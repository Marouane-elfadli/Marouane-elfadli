"""Refreshes the numbers of the profile from public GitHub pages. Needs Python only, no other package, no login.

    python refresh.py             fetch, then rebuild merged*.svg and the lines between the markers of README.md
    python refresh.py --offline   rebuild from data/*.json without the network

It looks for README.md and assets/ in the folder above this one. If GitHub cannot be read, or a page has changed
so that the data looks wrong, it stops and leaves every file as it was.
"""
import datetime as dt, json, math, os, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ASSETS, DATA = ROOT / 'assets', HERE / 'data'
USER = 'Marouane-elfadli'

# How a project is written, and the order on the dial. A new project goes just before Filee by itself.
NAMES = {'ClickHouse/ClickHouse': 'ClickHouse', 'apache/datafusion': 'Apache DataFusion', 'tobymao/sqlglot': 'SQLGlot',
         'files-community/Files': 'Files', 'JustVugg/colibri': 'colibri', 'KnifeLemon/Filee': 'Filee'}
LAST = 'KnifeLemon/Filee'
MAX_ROWS = 8

# ---------------------------------------------------------------- the look
OBSIDIAN, PANEL = '#000000', '#09090a'
IVORY, CHAMPAGNE, SOFT, WHITE = '#f3ead6', '#d9bf8c', '#a99a7c', '#fff6df'
HALO = ('<radialGradient id="halo"><stop offset="0" stop-color="#fff"/><stop offset=".028" stop-color="#fff8e8"/><stop offset=".06" stop-color="#ffe6b8" stop-opacity=".78"/>'
        '<stop offset=".11" stop-color="#f8cd90" stop-opacity=".44"/><stop offset=".19" stop-color="#eab377" stop-opacity=".25"/><stop offset=".32" stop-color="#d99c62" stop-opacity=".125"/>'
        '<stop offset=".52" stop-color="#cc8c55" stop-opacity=".05"/><stop offset=".76" stop-color="#c4834e" stop-opacity=".014"/><stop offset="1" stop-color="#c4834e" stop-opacity="0"/></radialGradient>')
CALM = '@media (prefers-reduced-motion:reduce){*{animation:none!important}}'   # everything rests in its final, readable state

GLYPHS = json.loads((HERE / 'glyphs.json').read_text(encoding='utf-8')) if (HERE / 'glyphs.json').exists() else {}


def n(v, d=1):
    s = f'{v:.{d}f}'.rstrip('0').rstrip('.') if d else str(round(v))
    return '0' if s in ('-0', '') else s


def width(text, size, font='text', track=0):
    f = GLYPHS[font]; k = size / f['upm']; w = 0
    for i, c in enumerate(text):
        w += f['adv'][c] * k + track + f['kern'].get(text[i:i + 2], 0) * k
    return w - track


def outline(text, x, y, size, font='text', anchor='start', track=0, d=1):
    """The outlines of a line of text as path data: pictures on GitHub cannot load a font."""
    f = GLYPHS[font]; k = size / f['upm']
    x -= {'start': 0, 'middle': .5, 'end': 1}[anchor] * width(text, size, font, track)
    out = []
    for i, c in enumerate(text):
        for cmd, *pts in f['path'][c]:
            out.append(cmd + ' '.join(n((x + p * k) if j % 2 == 0 else (y - p * k), d) for j, p in enumerate(pts)))
        x += f['adv'][c] * k + track + f['kern'].get(text[i:i + 2], 0) * k
    return ''.join(out)


def txt(text, x, y, size, fill, font='text', anchor='start', track=0, extra=''):
    return f'<path fill="{fill}" {extra}d="{outline(text, x, y, size, font, anchor, track)}"/>'


def svg(w, h, title, desc, defs, css, body, rx=16):
    """One obsidian panel. The same panel is used on the dark and on the light theme of GitHub."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{title}">'
            f'<title>{title}</title><desc>{desc}</desc><defs><clipPath id="panel"><rect width="{w}" height="{h}" rx="{rx}"/></clipPath>{defs}</defs>'
            f'<style>{css}{CALM}</style><g clip-path="url(#panel)">{body}</g>'
            f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{rx - 1}" fill="none" stroke="{CHAMPAGNE}" stroke-opacity=".2" stroke-width="2"/></svg>')


# ---------------------------------------------------------------- data
def get(url, accept='text/html', login=True):
    h = {'User-Agent': 'profile-refresh', 'Accept': accept}
    token = os.environ.get('GITHUB_TOKEN')
    if login and token and url.startswith('https://api.github.com/'):   # only inside GitHub Actions, for the higher rate limit
        h['Authorization'] = 'Bearer ' + token
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
        return r.read().decode('utf-8')


def published():
    """The number that the README shows now."""
    m = re.search(r'\*\*(\d+) pull requests? merged\*\*', (ROOT / 'README.md').read_text(encoding='utf-8'))
    return int(m[1]) if m else 0


def fetch_merged():
    """Tries again when GitHub is busy. The last try is without the token. A number that went down is not believed."""
    why = ''
    for wait, login in ((0, True), (20, True), (40, False)):
        time.sleep(wait)
        try:
            data = ask_merged(login)
            if data['total'] >= published():
                return data
            why = f'GitHub says {data["total"]}, the README already shows {published()}'
        except (OSError, ValueError, KeyError) as e:
            why = f'{type(e).__name__}: {e}'
    raise SystemExit(f'Nothing was changed. {why}')


def ask_merged(login):
    q = urllib.parse.quote(f'author:{USER} type:pr is:merged')
    count, page, total = {}, 1, None
    while total is None or sum(count.values()) < total:
        d = json.loads(get(f'https://api.github.com/search/issues?q={q}&per_page=100&page={page}', 'application/vnd.github+json', login))
        total = d['total_count']
        if d.get('incomplete_results') or not d['items']:
            break
        for i in d['items']:
            repo = i['repository_url'].split('/repos/')[1]
            count[repo] = count.get(repo, 0) + 1
        page += 1
    if not total or sum(count.values()) != total:
        raise ValueError('GitHub gave an incomplete list of pull requests')
    return {'date': dt.date.today().isoformat(), 'total': total, 'projects': count}


# ---------------------------------------------------------------- merged pull requests: one mark for each, around the ring
def ordered(data):
    return sorted(data['projects'].items(), key=lambda kv: (kv[0] == LAST, list(NAMES).index(kv[0]) if kv[0] in NAMES else 99, -kv[1]))


def merged_svg(data, phone=False):
    items = ordered(data)
    if len(items) > MAX_ROWS:
        keep, rest = items[:MAX_ROWS - 2] + items[-1:], items[MAX_ROWS - 2:-1]
        items = keep[:-1] + [('Other projects', sum(v for _, v in rest))] + keep[-1:]
    rows = [(NAMES.get(r, r.split('/')[-1]), v) for r, v in items]
    total, T, gap = data['total'], 9.0, 1.0
    unit = 360 / (total + gap * len(rows))

    if phone:
        W, cx, cy, R, left, right, size, pitch = 720, 360, 336, 236, 56, 664, 50, 84
        top = 720; H = top + pitch * (len(rows) - 1) + 62
    else:
        W, cx, cy, R, left, right, size = 1660, 420, 360, 246, 850, 1560, 52
        H = 720; pitch = min(94, 560 / len(rows)); top = H / 2 - pitch * (len(rows) - 1) / 2 + 17

    css = [f'.o{{animation:o {T}s linear infinite}}@keyframes o{{from{{transform:rotate(0);opacity:1}}to{{transform:rotate(360deg);opacity:1}}}}'
           f'.t{{animation:t {T}s linear infinite both}}@keyframes t{{0%{{opacity:.34;transform:none}}2%{{opacity:1;transform:translateY(-12px)}}12%{{opacity:1;transform:none}}46%,100%{{opacity:.34;transform:none}}}}'
           f'.r{{opacity:0}}']
    ticks, index, a = [], [], unit * gap / 2
    for i, (name, count) in enumerate(rows):
        a0 = a
        for _ in range(count):
            mid = a + unit / 2
            ticks.append(f'<g transform="rotate({n(mid, 2)})"><g class="t" style="animation-delay:{n(mid / 360 * T - T, 2)}s">'
                         f'<path d="M0 {-R}V{-R - 40}" stroke="url(#mark)" stroke-width="7" stroke-linecap="round"/></g></g>')
            a += unit
        a1 = a; a += unit * gap
        # the line of the project is bright while the light is on its marks
        p0, p1 = a0 / 3.6, a1 / 3.6
        css.append(f'.r{i}{{animation:r{i} {T}s linear infinite}}@keyframes r{i}{{0%,{n(p0, 2)}%{{opacity:0}}{n(p0 + 2.5, 2)}%,{n(max(p1, p0 + 2.6), 2)}%{{opacity:1}}'
                   f'{n(min(p1 + 7, 99.6), 2)}%,100%{{opacity:0}}}}')
        y = top + i * pitch
        fit = min(1, (right - left - width(str(count), size * 1.04, 'digits') - 24) / width(name, size, 'display'))   # a very long name gets smaller
        line = outline(name, left, y, size * fit, 'display') + outline(str(count), right, y, size * 1.04, 'digits', 'end')
        index.append(f'<path fill="{CHAMPAGNE}" stroke="{CHAMPAGNE}" stroke-width="1.3" d="{line}"/><path class="r r{i}" fill="{WHITE}" stroke="{WHITE}" stroke-width="1.3" d="{line}"/>')
        if i < len(rows) - 1:
            ly = n(y + pitch / 2 - size * .32)
            index.append(f'<path d="M{left} {ly}H{right}" stroke="{CHAMPAGNE}" stroke-opacity=".2" stroke-width="2"/>')

    defs = (HALO +
            f'<linearGradient id="mark" gradientUnits="userSpaceOnUse" x1="0" y1="{-R}" x2="0" y2="{-R - 40}"><stop stop-color="#c9a769"/><stop offset="1" stop-color="#fff0cb"/></linearGradient>'
            f'<radialGradient id="glow"><stop offset=".55" stop-color="#8a6c38" stop-opacity=".26"/><stop offset=".72" stop-color="#8a6c38" stop-opacity=".1"/><stop offset="1" stop-color="#8a6c38" stop-opacity="0"/></radialGradient>')
    body = (f'<rect width="{W}" height="{H}" fill="{PANEL}"/><g transform="translate({cx} {cy})">'
            f'<circle r="{R * 1.5:.0f}" fill="url(#glow)"/><circle r="{R - 26}" fill="{OBSIDIAN}" stroke="{CHAMPAGNE}" stroke-opacity=".5" stroke-width="2"/>'
            f'<g class="o" opacity="0"><circle cy="{-(R - 26)}" r="190" fill="url(#halo)"/></g>{"".join(ticks)}'
            f'<circle r="{R - 27}" fill="{OBSIDIAN}"/>'
            + txt(str(total), -4, 42, 214, IVORY, 'digits', 'middle') + txt('merged', 0, 100, 40, CHAMPAGNE, 'text', 'middle', 1) + '</g>' + ''.join(index))
    desc = ', '.join(f'{a} {b}' for a, b in rows)
    return svg(W, round(H), f'{total} merged pull requests: {desc}', 'One mark on the ring for each merged pull request.', defs, ''.join(css), body)


# ---------------------------------------------------------------- the lines of text in README.md
def put(readme, name, text):
    new, hits = re.subn(rf'(<!-- {name}:start -->).*?(<!-- {name}:end -->)', lambda m: m[1] + '\n' + text + '\n' + m[2], readme, flags=re.S)
    if hits != 1:
        raise SystemExit(f'README.md must contain <!-- {name}:start --> and <!-- {name}:end --> once.')
    return new


def lines(merged):
    link = f'https://github.com/search?q=author%3A{USER}+type%3Apr+is%3Amerged&type=pullrequests'
    a = (f'**{merged["total"]} pull requests merged** in {len(merged["projects"])} projects as of {dt.date.fromisoformat(merged["date"]):%B %Y}. '
         f'[See the live list on GitHub]({link}).')
    return a


def write(merged):
    ASSETS.mkdir(exist_ok=True)
    out = {'merged.svg': merged_svg(merged), 'merged-phone.svg': merged_svg(merged, True)}
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    a = lines(merged)
    readme = put(readme, 'merged', a)
    alt = f'{merged["total"]} merged pull requests: ' + ', '.join(f'{NAMES.get(r, r.split("/")[-1])} {v}' for r, v in ordered(merged))
    readme = re.sub(r'alt="\d+ merged pull requests[^"]*"', f'alt="{alt}"', readme)
    for name, text in out.items():
        (ASSETS / name).write_text(text, encoding='utf-8', newline='\n')
    (ROOT / 'README.md').write_text(readme, encoding='utf-8', newline='\n')
    print(a)


if __name__ == '__main__':
    DATA.mkdir(exist_ok=True)
    if '--offline' in sys.argv:
        m = json.loads((DATA / 'merged.json').read_text(encoding='utf-8'))
    else:
        m = fetch_merged()
        (DATA / 'merged.json').write_text(json.dumps(m, indent=1), encoding='utf-8', newline='\n')
    write(m)
