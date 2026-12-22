"""Render public GitHub activity only; no personal token or external service."""
import argparse
import datetime as dt
import html
from html.parser import HTMLParser
import json
import pathlib
import re
import urllib.request

USER = 'leticiabsouza09'
ROOT = pathlib.Path(__file__).resolve().parents[1]
PALETTE = ['#40354c', '#786285', '#a48ca7', '#d0a889', '#f6d69c']


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Profile-Public-Activity/1.0', 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=40) as response:
        return response.read().decode('utf-8')


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cells = {}
        self.tooltips = {}
        self.tooltip_targets = {}
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('data-date') and 'ContributionCalendar-day' in a.get('class', ''):
            date = a['data-date']
            self.cells[date] = (int(a.get('data-level', 0)), a.get('aria-labelledby', ''), a.get('id', ''), a.get('aria-label', '') or a.get('title', ''))
        if tag == 'tool-tip' and (a.get('id') or a.get('for')):
            self.current = a.get('id') or a.get('for')
            self.tooltips[self.current] = ''
            if a.get('for'):
                self.tooltip_targets[a['for']] = self.current

    def handle_data(self, data):
        if self.current:
            self.tooltips[self.current] += data

    def handle_endtag(self, tag):
        if tag == 'tool-tip':
            self.current = None

    def snapshot(self, repos):
        records = []
        for date, (level, tip, cell_id, label) in sorted(self.cells.items()):
            label = self.tooltips.get(tip) or self.tooltips.get(self.tooltip_targets.get(cell_id, '')) or label
            match = re.search(r'([\d,]+)\s+contributions?\b', label, re.I)
            if level and not match:
                raise ValueError(f'Missing public count for {date}')
            count = int(match.group(1).replace(',', '')) if match else 0
            if (count > 0) != (level > 0):
                raise ValueError(f'Inconsistent public count for {date}')
            records.append([date, count, level])
        return {'days': records, 'public_repos': int(repos), 'as_of': records[-1][0] if records else ''}


def current_snapshot():
    parser = CalendarParser()
    # The public contribution view is used deliberately: no private repository data.
    parser.feed(fetch(f'https://github.com/users/{USER}/contributions'))
    user = json.loads(fetch(f'https://api.github.com/users/{USER}'))
    if user.get('login', '').lower() != USER.lower():
        raise ValueError('Unexpected account')
    return parser.snapshot(user['public_repos'])


def render(data):
    rows = sorted(data['days'])
    if not 350 <= len(rows) <= 375 or len({r[0] for r in rows}) != len(rows):
        raise ValueError('Annual calendar missing or incomplete')
    dates = [dt.date.fromisoformat(r[0]) for r in rows]
    if (dates[-1] - dates[0]).days != len(dates)-1 or dates[-1].isoformat() != data['as_of']:
        raise ValueError('Calendar dates inconsistent')
    if any(not isinstance(n, int) or n < 0 or not 0 <= level <= 4 or (n > 0) != (level > 0) for _, n, level in rows):
        raise ValueError('Invalid public values')
    if not isinstance(data['public_repos'], int) or data['public_repos'] < 0:
        raise ValueError('Invalid repository count')
    total = sum(r[1] for r in rows)
    active = sum(r[1] > 0 for r in rows)
    # Align chronological weeks with Sunday as the first row.
    origin = dates[0] - dt.timedelta(days=(dates[0].weekday()+1)%7)
    cols = (dates[-1]-origin).days//7 + 1
    step, x0, y0 = 16, 50, 144
    if cols > 54:
        raise ValueError('Unexpected calendar width')
    e = html.escape
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="300" viewBox="0 0 960 300" role="img" aria-labelledby="t d">',
           '<title id="t">Atividade pública no GitHub</title>',
           f'<desc id="d">{total} contribuições exibidas no calendário público, {active} dias ativos e {data["public_repos"]} repositórios públicos.</desc>',
           '<style>@media (prefers-reduced-motion:reduce){.snake{display:none}}@media (prefers-color-scheme:light){rect[fill="#282337"]{fill:#F8F0E6}rect[fill="#40354c"]{fill:#E4D8E8}rect[fill="#786285"]{fill:#C0A9C8}rect[fill="#a48ca7"]{fill:#9673A6}rect[fill="#d0a889"]{fill:#795689}rect[fill="#f6d69c"]{fill:#51355D}g[fill="#f4dfba"],text[fill="#d4c5dc"],g[fill="#d4c5dc"]{fill:#523952}rect[stroke="#65556e"],path[stroke="#65556e"]{stroke:#AF97AC}}</style>',
           '<rect x="1" y="1" width="958" height="298" rx="8" fill="#282337" stroke="#AA8F72" stroke-width="2"/>',
           '<rect x="9" y="9" width="942" height="282" rx="4" fill="none" stroke="#65556e"/>',
           '<g font-family="monospace" fill="#f4dfba"><text x="32" y="32" font-size="17" font-weight="bold" letter-spacing="1">✦ ATIVIDADE NO GITHUB</text>']
    for x, value, label in [(32,total,'contribuições'),(326,active,'dias ativos'),(620,data['public_repos'],'repositórios públicos')]:
        out.append(f'<text x="{x}" y="79" font-size="40" font-weight="bold">{value}</text><text x="{x}" y="100" font-size="17" fill="#d4c5dc">{label}</text>')
    out += ['</g>', '<path d="M30 113h900" stroke="#65556e"/>']
    labels = set()
    month = ['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez']
    for (s,n,level), date in zip(rows,dates):
        idx = (date-origin).days
        col, row = divmod(idx,7)
        x,y = x0+col*step,y0+row*step
        out.append(f'<rect x="{x}" y="{y}" width="13" height="13" rx="2" fill="{PALETTE[level]}"><title>{s}: {n}</title></rect>')
        marker=(date.year,date.month)
        if marker not in labels:
            labels.add(marker)
            # Avoid clipping a partial final month.
            if col < 51 and not (date == dates[0] and date.day > 14):
                out.append(f'<text x="{x}" y="135" font-family="monospace" font-size="11" fill="#d4c5dc">{month[date.month-1]}</text>')
    # A gentle recurring pixel snake moves across the real grid; the data remain visible.
    xleft, xright = x0+6, x0+(cols-1)*step+6
    points=[]
    for i in range(7):
        y=y0+i*step+6
        points.extend([(xleft,y),(xright,y)] if i%2==0 else [(xright,y),(xleft,y)])
    path='M'+' L'.join(f'{x},{y}' for x,y in points)
    out.append(f'<g class="snake" opacity=".95"><g stroke="#282337" stroke-width="1.5"><rect x="-24" y="-5" width="9" height="10" rx="2" fill="#b9a0cc"/><rect x="-15" y="-6" width="10" height="12" rx="2" fill="#d2acd1"/><rect x="-5" y="-7" width="14" height="14" rx="3" fill="#ffe1a9"/><rect x="3" y="-4" width="2" height="2" fill="#282337" stroke="none"/></g><animateMotion dur="48s" repeatCount="indefinite" rotate="auto" path="{path}"/></g>')
    out.append('<g font-family="monospace" font-size="12" fill="#d4c5dc"><text x="32" y="282">Menos</text>')
    for i,c in enumerate(PALETTE):
        out.append(f'<rect x="83" y="271" width="11" height="11" rx="2" transform="translate({i*14} 0)" fill="{c}"/>')
    out.append(f'<text x="158" y="282">Mais</text><text x="928" y="282" text-anchor="end">Dados públicos · {e(data["as_of"])}</text></g></svg>')
    return ''.join(out)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--snapshot', type=pathlib.Path, help='Render a verified public snapshot instead of fetching live data')
    args=ap.parse_args()
    data=json.loads(args.snapshot.read_text()) if args.snapshot else current_snapshot()
    svg=render(data)
    destination=ROOT/'assets'/'v3'/'activity.svg'
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(svg, encoding='utf-8')
    print('Rendered public activity:', sum(r[1] for r in data['days']), 'contributions')


if __name__ == '__main__':
    main()
