"""Refreshes the numbers of the profile from public GitHub pages. Needs Python only, no other package, no login.

    python refresh.py             fetch, then rebuild merged*.svg, snake*.svg and their words in README.md
    python refresh.py --offline   rebuild from data/*.json without the network

It looks for README.md and assets/ in the folder above this one. The merged pull requests and the calendar with the
snake are two separate parts: if GitHub cannot be read, or a page has changed so that the data looks wrong, that part
keeps its old files and the other one is still refreshed. Files are written only if a number has changed, and then all
of them, so that a new merge also brings the calendar up to date. A new day or month alone changes nothing.
"""
import datetime as dt, hashlib, json, math, os, re, sys, time, urllib.parse, urllib.request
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
    raise ValueError(why)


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


# ---------------------------------------------------------------- the last twelve months: a gold snake that is the ring of the eclipse
LEVELS = ['#1a1814', '#6d5a34', '#a18349', '#d3b06a', '#ffe9b8']                # a day without contributions, then the four levels of GitHub
LENGTH = 335                                                                  # the resting snake fills this many degrees of the ring


def fetch_calendar():
    try:
        return ask_calendar()
    except (OSError, ValueError, TypeError):                                  # TypeError: a part of the page is missing
        time.sleep(15)
        return ask_calendar()


def ask_calendar():
    """The last twelve months as GitHub shows them to everybody. The page has no stable format: anything unexpected on it is an error."""
    h = get(f'https://github.com/users/{USER}/contributions')
    head = re.search(r'<h2[^>]*>\s*([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year\s*</h2>', h)
    if not head:
        raise ValueError('the calendar page has no heading with the total')
    total, tips, days = int(head[1].replace(',', '')), dict(re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]*)', h)), []
    for t in re.findall(r'<td[^>]*data-date[^>]*>', h):
        m = re.match(r'\s*([\d,]+) contribution', tips.get(re.search(r'\bid="([^"]+)"', t)[1], ''))
        days.append([re.search(r'data-date="([^"]+)"', t)[1], int(re.search(r'data-level="([0-4])"', t)[1]), int(m[1].replace(',', '')) if m else 0])
    days.sort()
    if not 360 <= len(days) <= 378:
        raise ValueError(f'the calendar page shows {len(days)} days')
    first, now = dt.date.fromisoformat(days[0][0]), dt.datetime.now(dt.timezone.utc).date()
    if [d[0] for d in days] != [(first + dt.timedelta(days=i)).isoformat() for i in range(len(days))] or abs((now - dt.date.fromisoformat(days[-1][0])).days) > 1:
        raise ValueError('the calendar page does not have each day up to today once')
    if not total or sum(d[2] for d in days) != total or any((d[1] > 0) != (d[2] > 0) for d in days):
        raise ValueError(f'the days of the calendar do not match its total of {total}')
    if (days[-1][0], total) < shown():                                        # the page comes from several caches, and some are late
        raise ValueError(f'GitHub gave an older copy: {total} up to {days[-1][0]}, the README already shows {shown()[1]} up to {shown()[0]}')
    return {'total': total, 'days': days}


def shown():
    """The last day and the total of the calendar that the README shows now."""
    old = ASSETS / 'snake.svg'
    m = re.search(r'<title>([\d,]+) .*?</title><desc>.*? up to ([\d-]+)', old.read_text(encoding='utf-8')) if old.exists() else None
    return (m[2], int(m[1].replace(',', ''))) if m else ('', 0)


def key_of(cal):
    """Changes with the contributions and with this file, but not when only a day has passed."""
    facts = [cal['total'], [d for d in cal['days'] if d[1]], Path(__file__).read_text(encoding='utf-8'), GLYPHS]
    return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:16]


def rows_of(columns, wave):
    """The row on which the snake passes from one week to the next, for weeks given in its direction. In each week it moves only
    up or only down and covers all active days, so its way can never cross itself. Between them it follows a long wave."""
    best = {i / 4: (0, None) for i in range(25)}
    for i, active in enumerate(columns):
        new, need = {}, active[-1] - active[0] if active else 0
        for b in best:
            ok = [(c + abs(b - a) + 1.2 * max(0, abs(b - a) - need) ** 2 + .5 * ((a + b) / 2 - wave(i)) ** 2, a, way) for a, (c, way) in best.items()
                  if not active or min(a, b) <= active[0] and max(a, b) >= active[-1]]
            if ok:
                c, a, way = min(ok, key=lambda o: o[:2]); new[b] = (c, (way, a))
        best = new
    y = min(best, key=lambda b: (best[b][0], b)); way, ys = best[y][1], [y]
    while way: way, y = way; ys.append(y)
    return ys[::-1]


def bend(p, u, q, v):
    """A soft curve from p, in the direction u, to q, in the direction v."""
    k = math.dist(p, q) * .42; a, b = (p[0] + u[0] * k, p[1] + u[1] * k), (q[0] - v[0] * k, q[1] - v[1] * k)
    return [tuple((1 - t) ** 3 * p[j] + 3 * (1 - t) ** 2 * t * a[j] + 3 * (1 - t) * t * t * b[j] + t ** 3 * q[j] for j in (0, 1)) for t in (i / 24 for i in range(25))]


def even(pts, step):
    """The same line with points at equal distances of about this step, from its first point to its last."""
    whole = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])); step = whole / round(whole / step); out, rest = [pts[0]], step
    for a, b in zip(pts, pts[1:]):
        d = math.dist(a, b)
        while rest <= d:
            out.append((a[0] + (b[0] - a[0]) * rest / d, a[1] + (b[1] - a[1]) * rest / d)); rest += step
        rest -= d
    return out[:round(whole / step)] + [pts[-1]]


def soften(pts, sigma):
    """Gaussian mean of the points. sigma(i) says how soft each place is; the ends stay where they are."""
    out, last = [], len(pts) - 1
    for i in range(last + 1):
        s = sigma(i); r = min(round(s * 2.6), i, last - i); w = [math.exp(-(j / s) ** 2 / 2) for j in range(-r, r + 1)]; t = sum(w)
        out.append(tuple(sum(a * p[j] for a, p in zip(w, pts[i - r:i + r + 1])) / t for j in (0, 1)))
    return out


def mix(stops, u):
    """The colour at u between colours that stand at given places."""
    for (a, x), (b, y) in zip(stops, stops[1:]):
        if u <= b: return '#' + ''.join(f'{round(int(x[i:i + 2], 16) * (b - u) / (b - a) + int(y[i:i + 2], 16) * (u - a) / (b - a)):02x}' for i in (1, 3, 5))
    return stops[-1][1]


def snake_way(active, phone, blocks, show, pad, spot, ring, P):
    """All points of the way, at equal distances: out of the ring, through all active days, home along the edge, into the ring again.
    Also the place on it for every active day, and the places where the way leaves the ring, turns home and reaches the ring."""
    cx, cy, R = ring; step = P / 12; rest = 315; leave, enter = (450, 270) if phone else (398, 180)   # degrees, clockwise from the top
    at = lambda t: (cx + R * math.sin(math.radians(t)), cy - R * math.cos(math.radians(t)))
    to = lambda t: (math.cos(math.radians(t)), math.sin(math.radians(t)))
    arc = lambda a, b: even([at(a + (b - a) * i / 720) for i in range(721)], step)
    sway = lambda t: .2 * P * math.sin(math.pi * t) ** .5 * math.sin(2 * math.pi * t * (3 if phone else 7))
    left, right = spot(-pad, 0)[0] - P, spot(show - 1 - pad, 0)[0] + P
    way = []
    for b in range(blocks):                                                   # a phone has three rows of weeks: to the left, to the right, to the left
        cols = list(range(b * show - pad, (b + 1) * show - pad)); back = phone and (blocks - b) % 2 == 1
        if back: cols.reverse()
        ys = rows_of([sorted(active.get(c, [])) for c in cols], lambda i: 3 - 3 * math.cos(2 * math.pi * (i + 1.5) / (12 if phone else 13.4)))
        x0, y0 = spot(cols[0], 0); dy = lambda r: y0 + r * P
        way.append((right if back else left, dy(ys[0])))
        for c, a, z in zip(cols, ys, ys[1:]):                                 # a small step becomes a slant, a large one a straight climb
            x, days = spot(c, 0)[0], active.get(c, []); way += [(x, dy(days[0] if days else (a + z) / 2))] if abs(z - a) <= 1 and len(days) < 2 else [(x, dy(a)), (x, dy(z))]
        way.append((left if back else right, dy(ys[-1])))
    if phone:
        edge = left - P; low, high = way[-1][1], spot(-pad, 0)[1] - .4 * P; way += [(edge, low)] + [(edge + sway(t), low + (high - low) * t) for t in (i / 200 for i in range(1, 200))]
        out, home = bend(at(leave), to(leave), (right, high), (0, 1)), bend((edge, high), (0, -1), at(enter), to(enter))
    else:
        lane = spot(0, 0)[1] + 7.3 * P; way += [(right, lane)] + [(right + (left - right) * t, lane + sway(t)) for t in (i / 300 for i in range(6, 300))]
        out, home = bend(at(leave), to(leave), way[0], (1, 0)), bend((left, lane), (-1, 0), at(enter), to(enter))
    body, days = round(math.radians(LENGTH) * R / step), [(c, r) for c in active for r in active[c]]
    tail = rest - math.degrees(body * step / R)                               # the end of the way is exactly the place of the resting head
    ring1, free, ring2 = arc(tail, leave), even(out + way + home, step), arc(enter, rest + 360)
    for tight in (.62, .45, .32, .2):                                             # soft turns, and long waves where no active day and no climb is near
        gap = [0 if abs(q[0] - p[0]) < step * .3 or any(math.dist(p, spot(*d)) < .8 * P for d in days) else 10 ** 6 for p, q in zip(free, free[1:] + free[-1:])]
        for i in range(1, len(gap)): gap[i] = min(gap[i], gap[i - 1] + 1)
        for i in range(len(gap) - 2, -1, -1): gap[i] = min(gap[i], gap[i + 1] + 1)
        soft = lambda i: (tight + 1.1 * min(1, max(0, gap[i] - 12) / 48)) * 12
        pts = even(ring1 + soften(free, soft)[1:] + ring2[1:], step)            # softer is shorter: the distances are made equal again
        close = min(math.dist(pts[i], pts[j]) for i in range(0, len(pts), 3) for j in range(i + 27, min(i + body, len(pts)), 3)) / P
        reach = {d: min(range(len(ring1), len(pts) - len(ring2)), key=lambda i: round(math.dist(pts[i], spot(*d)), 2)) for d in days}
        miss = max(math.dist(pts[i], spot(*d)) for d, i in reach.items()) / P
        if close > .8 and miss < .56: return pts, reach, body, len(ring1), len(pts) - len(ring2), (close, miss, tight)
    raise ValueError(f'no clean way for the snake (closest {close:.2f}, farthest day {miss:.2f})')


def snake_svg(cal, phone=False):
    """The snake rests as a ring around the total. It leaves, eats the active days, and lights them again on its way home.
    Without animations, and in the first moment, the whole calendar is there and the snake is the ring."""
    days = [(dt.date.fromisoformat(d), level) for d, level, _ in cal['days']]
    first = days[0][0] - dt.timedelta(days=(days[0][0].weekday() + 1) % 7)     # weeks start on Sunday, as on GitHub
    weeks = (days[-1][0] - first).days // 7 + 1
    if phone:                                                                 # rows of 18 weeks, the ring above them
        W, P, S, show, x0, ring, small, big = 720, 32, 25.6, 18, 86, (360, 186, 122), 27, 112
        top, drop, blocks = 438, 7 * P + 74, -(-weeks // show); H = round(top + drop * blocks - 74 + 104)
    else:                                                                     # one row, the ring on the left
        W, H, P, S, show, ring, small, big = 1660, 392, 23.2, 18.6, weeks, (190, 196, 112), 24, 102
        x0, top, drop, blocks = W - 62 - weeks * P, ring[1] - 3 * P - S / 2, 0, 1
    cx, cy, R = ring; pad = show * blocks - weeks                             # the current week is always the last one
    spot = lambda col, row: (x0 + (col + pad) % show * P + S / 2, top + (col + pad) // show * drop + row * P + S / 2)
    cells = [((d - first).days // 7, (d.weekday() + 1) % 7, level) for d, level in days]
    active = {}
    for col, row, level in cells:
        if level: active.setdefault(col, []).append(row)
    pts, reach, body, out, home, _ = snake_way(active, phone, blocks, show, pad, spot, ring, P)
    last = len(pts) - 1

    # the time: one steady speed in weeks per second. A very full year is eaten faster, never in more than 48 seconds
    speed = max(9.4, (last - body) / 12 / 48); clock = [max(0, i - body) / 12 / speed for i in range(last + 1)]
    T = clock[-1]; pc = lambda t: n(min(t, T) / T * 100, 3) + '%'

    # the days: each active one flares, goes out, and is lit again when the snake passes it on the way home
    r = S * .21; i = n(S - 2 * r); q = n(r)
    square = lambda x, y: f'M{n(x - S / 2 + r)} {n(y - S / 2)}h{i}a{q} {q} 0 0 1 {q} {q}v{i}a{q} {q} 0 0 1-{q} {q}h-{i}a{q} {q} 0 0 1-{q}-{q}v-{i}a{q} {q} 0 0 1 {q}-{q}z'
    css, lit, flare = [], [], []
    for k, (col, row, level) in enumerate(c for c in cells if c[2]):
        x, y = spot(col, row); eat = clock[reach[col, row] - 4]
        back = min(range(max(reach.values()) + 30, home), key=lambda j: round(abs(pts[j][1] - y) if phone else abs(pts[j][0] - x), 2))   # rounded: the same choice on every computer
        again = max(clock[back] + .1 + .05 * ((col + pad) % show if phone else 6 - row), clock[min(last, reach[col, row] + body)])   # never under the tail
        css.append(f'.d{k}{{animation-name:d{k}}}@keyframes d{k}{{0%,{pc(eat)}{{opacity:1;transform:none;fill:{LEVELS[level]}}}{pc(eat + .1)}{{opacity:1;transform:scale(1.25);fill:#fffaf0}}'
                   f'{pc(eat + .7)},{pc(again)}{{opacity:0;transform:scale(.8);fill:{LEVELS[level]}}}{pc(again + .7)},100%{{opacity:1;transform:none;fill:{LEVELS[level]}}}}}')
        lit.append(f'<path class="d d{k}" fill="{LEVELS[level]}" d="{square(x, y)}"/>')
        if sum(map(len, active.values())) <= 180: flare.append(f'<circle class="f" cx="{n(x)}" cy="{n(y)}" r="{n(P * 2)}" fill="url(#halo)" opacity="0" style="animation-delay:{n(eat - T, 3)}s"/>')

    # the way of the head: where it is and where it looks. A moment is written only where a straight step from the last one would show
    turns = [0.0]
    for j in range(1, last + 1):
        a, b = pts[max(0, j - 2)], pts[min(last, j + 2)]; now = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        turns.append(turns[-1] + (now - turns[-1] + 180) % 360 - 180)
    turns[last] = turns[body] + round((turns[last] - turns[body]) / 360) * 360
    state, moves, j = [(*p, t) for p, t in zip(pts, turns)], [], body
    while j is not None:
        moves.append(f'{pc(clock[j])}{{transform:translate({n(pts[j][0])}px,{n(pts[j][1])}px) rotate({n(turns[j])}deg)}}'); far = j
        while far < min(last, j + 60) and all(abs(state[m][v] - state[j][v] - (state[far + 1][v] - state[j][v]) * (m - j) / (far + 1 - j)) < most
                                              for m in range(j + 1, far + 1) for v, most in enumerate((.2, .2, 2))): far += 1
        j = far if far > j else None
    pose = lambda j: f'transform="translate({n(pts[j][0])} {n(pts[j][1])}) rotate({n(turns[j])})"'

    # the snake: small parts from the tail to the head, that all make the way of the head, each a moment later.
    # Three layers: a dark edge, the gold body, and the black pattern on its back
    skin = [(0, '#fff3d4'), (.1, '#ffe2a6'), (.4, '#d9ae5f'), (.75, '#94703a'), (1, '#5a4422')]
    wide = lambda u: P * .7 * (1 - u ** 2.4) ** .75 + 1.4                     # u: 0 at the head, 1 at the tip of the tail
    long = body / 12 * P; parts = round(long / P / .3)
    def part(u, size, w, colour):
        behind = round(body * u)
        return f'<path class="h" style="animation-delay:{n(behind / 12 / speed - T, 3)}s" {pose(body - behind)} d="M{n(-size / 2)} 0h{n(size)}" stroke="{colour}" stroke-width="{n(w)}"/>'
    places = [(k - .3) / parts for k in range(parts, 0, -1)]
    snake = ''.join(part(u, long / parts * 1.6, wide(u) * 1.3, PANEL) for u in places[::2])
    snake += ''.join(part(u, long / parts, wide(u), mix(skin, u)) for u in places)
    snake += ''.join(part(u, P * .13, wide(u) * .38, '#120d05') for u in places[::2] if .05 < u < .87)
    s = P / 21                                                               # the head, seen from above: it looks to the right
    face = (f'<g transform="scale({n(s, 3)})"><g class="g" opacity="0"><path d="M18 0h9m0 0l5-3.4m-5 3.4l5 3.4" fill="none" stroke="#ffe9b8" stroke-width="1.7" stroke-linecap="round"/></g>'
            f'<path d="M-15 0C-15-6.4-11-8.4-6-11.2C0-14.4 7-12.4 13-7.6C17.6-4.4 20.4-2.6 20.4 0C20.4 2.6 17.6 4.4 13 7.6C7 12.4 0 14.4-6 11.2C-11 8.4-15 6.4-15 0Z" fill="url(#face)" stroke="{PANEL}" stroke-width="2.4" paint-order="stroke"/>'
            f'<path d="M-9-4.4C-4-3 1-2.4 6-2.6M-9 4.4C-4 3 1 2.4 6 2.6" fill="none" stroke="#8a6c38" stroke-width="1.5" stroke-linecap="round"/>'
            f'<ellipse cx="6.4" cy="-7.4" rx="3.3" ry="2.1" transform="rotate(28 6.4 -7.4)" fill="#120d05"/><ellipse cx="6.4" cy="7.4" rx="3.3" ry="2.1" transform="rotate(-28 6.4 7.4)" fill="#120d05"/></g>')

    # the words: the total in the ring, the months, the last day and the scale
    count, last_day = f'{cal["total"]:,}', days[-1][0]
    wmax = 1.46 * R; big *= min(1, wmax / width(count, big, 'digits'))
    words, seen = [], None
    for col in range(weeks):                                                  # a month name stands over the first week that starts in it
        d = first + dt.timedelta(days=7 * col)
        if d.month != seen:
            nxt = next((c for c in range(col + 1, weeks) if (first + dt.timedelta(days=7 * c)).month != d.month), weeks)
            x, y = spot(col, 0); seen = d.month; room = show - (col + pad) % show
            if min(nxt - col, room) * P > width(f'{d:%b}', small) + 12: words.append(outline(f'{d:%b}', x - S / 2, y - S / 2 - (18 if phone else 16), small))
    base = H - (34 if phone else 36); lx = spot(weeks - 1, 0)[0] + S / 2 - width('More', small); box = lx - 14 - 5 * P + (P - S)
    left = spot(0 if not phone else pad and show - pad, 0)[0] - S / 2
    words += [outline('More', lx, base, small), outline('Less', box - 14, base, small, 'text', 'end'), outline(('To ' if phone else 'The 12 months up to ') + f'{last_day.day} ' + format(last_day, '%b %Y' if phone else '%B %Y'), left, base, small)]
    scale = ''.join(f'<path fill="{LEVELS[l]}" d="{square(box + l * P + S / 2, base - small * .34)}"/>' for l in range(5))

    css = (f'.d,.f{{transform-box:fill-box;transform-origin:center}}.d{{animation:{T:.3f}s cubic-bezier(.23,1,.32,1) infinite both}}'
           f'.f{{animation:f {T:.3f}s linear infinite}}@keyframes f{{0%{{opacity:0;transform:scale(.4)}}{pc(.14)}{{opacity:.95;transform:none}}{pc(1.1)},100%{{opacity:0;transform:scale(1.25)}}}}'
           f'.h{{animation:h {T:.3f}s linear infinite}}@keyframes h{{{"".join(moves)}}}'
           f'.c{{animation:c {T:.3f}s ease-in-out infinite}}@keyframes c{{0%,100%{{opacity:1}}{pc(clock[out] + 1.5)},{pc(clock[home])}{{opacity:.4}}}}'
           f'.g{{animation:g 3.7s linear infinite}}@keyframes g{{0%,86%{{opacity:0;transform:scaleX(.55)}}88%,91%{{opacity:1;transform:none}}92.5%{{opacity:1;transform:scaleX(.7)}}94%,97%{{opacity:1;transform:none}}100%{{opacity:0;transform:scaleX(.55)}}}}'
           + ''.join(css))
    defs = (f'<!-- key {key_of(cal)} -->{HALO}<radialGradient id="glow"><stop offset=".5" stop-color="#8a6c38" stop-opacity=".34"/><stop offset=".7" stop-color="#8a6c38" stop-opacity=".12"/><stop offset="1" stop-color="#8a6c38" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="face"><stop stop-color="#ffe2a6"/><stop offset="1" stop-color="#fffaf0"/></linearGradient>')
    words_in = txt(count, cx, cy + big * .22, big, IVORY, 'digits', 'middle') + txt('contributions', cx, cy + big * .22 + small * 1.5, small * .94, CHAMPAGNE, 'text', 'middle')
    drawing = (f'<rect width="{W}" height="{H}" fill="{PANEL}"/><circle class="c" cx="{cx}" cy="{cy}" r="{n(R * 1.62)}" fill="url(#glow)"/>'
               f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="{OBSIDIAN}" stroke="{CHAMPAGNE}" stroke-opacity=".34" stroke-width="1.6"/>{words_in}'
               f'<path fill="{SOFT}" d="{"".join(words)}"/>{scale}<path fill="{LEVELS[0]}" d="{"".join(square(*spot(c, w)) for c, w, _ in cells)}"/>{"".join(flare)}{"".join(lit)}'
               f'<g class="h" {pose(body)}><circle r="{n(P * 3.4)}" fill="url(#halo)" opacity=".8"/></g>'
               f'<g fill="none" stroke-linecap="round">{snake}</g><g class="h" {pose(body)}>{face}</g>')
    return svg(W, H, f'{count} contributions in the last year', f'Contribution calendar of {USER} up to {last_day.isoformat()}, public activity. A gold snake eats the active days and lights them again.', defs, css, drawing)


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


def merged_part(readme, merged):
    alt = f'{merged["total"]} merged pull requests: ' + ', '.join(f'{NAMES.get(r, r.split("/")[-1])} {v}' for r, v in ordered(merged))
    readme = re.sub(r'alt="\d+ merged pull requests[^"]*"', f'alt="{alt}"', put(readme, 'merged', lines(merged)))
    return readme, {'merged.svg': merged_svg(merged), 'merged-phone.svg': merged_svg(merged, True)}


def calendar_part(readme, cal):
    alt = f'{cal["total"]:,} contributions in the last year, shown as a calendar. A gold snake eats the active days, then lights them again.'
    return re.sub(r'alt="[\d,]+ contributions in the last year[^"]*"', f'alt="{alt}"', readme), {'snake.svg': snake_svg(cal), 'snake-phone.svg': snake_svg(cal, True)}


# ---------------------------------------------------------------- everything is made first and written at the end
def news(path, text):
    """True if the file would say something new. The month in README.md and the last day of the calendar do not count."""
    says = lambda t: (re.search(r'<!-- key \w+ -->', t) or [re.sub(r' as of \w+ \d{4}', '', t)])[0]
    return not path.exists() or says(path.read_text(encoding='utf-8')) != says(text)


def main(offline):
    readme, files, copies, problems = (ROOT / 'README.md').read_text(encoding='utf-8'), {}, {}, []
    for title, file, fetch, part in (('merged pull requests', 'merged.json', fetch_merged, merged_part), ('calendar', 'calendar.json', fetch_calendar, calendar_part)):
        try:
            data = json.loads((DATA / file).read_text(encoding='utf-8')) if offline else fetch()
            readme, pictures = part(readme, data)
        except (Exception, SystemExit) as e:                                  # whatever GitHub sends, the old files of this part stay
            problems.append(f'The {title} could not be refreshed, the old version stays. {type(e).__name__}: {" ".join(str(e).split())}')
            continue
        files |= {ASSETS / name: text for name, text in pictures.items()}
        copies[DATA / file] = json.dumps(data, indent=1 if file == 'merged.json' else None)
        print(f'{title}: {data["total"]}')
    if len(problems) == 2:
        raise SystemExit('Nothing was changed.\n' + '\n'.join(problems))
    files[ROOT / 'README.md'] = readme
    if not any(news(path, text) for path, text in files.items()):
        print('No new number: the README and its pictures stay as they are.'); files = {}
    for path, text in (files | copies).items():
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
    for p in problems:
        print('::warning::' + p)                                              # GitHub shows it on the page of the run


if __name__ == '__main__':
    main('--offline' in sys.argv)
