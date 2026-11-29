#!/usr/bin/env python3
"""Render HomeSec-style SVGs for the profile README: the stats card (incl. private
contributions) and the ABOUT/STACK/STATS section headers.

JetBrains Mono subsets in assets/fonts are embedded under the SIL OFL (assets/fonts/OFL.txt).

Private contributions are read from the public contribution calendar
(restrictedContributionsCount), so the workflow's built-in GITHUB_TOKEN is enough.
Requires "Include private contributions on my profile" to stay enabled.
"""
import base64
import json
import os
import sys
import urllib.request
from datetime import date, timedelta
from html import escape

USER = os.environ.get("STATS_USER", "negoziator")
TOKEN = os.environ["GITHUB_TOKEN"]
OUT = os.environ.get("STATS_OUT", "assets")
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts")

QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    name
    repositories(first: 100, after: $after, ownerAffiliations: OWNER, privacy: PUBLIC) {
      pageInfo { hasNextPage endCursor }
      nodes { stargazerCount }
    }
    contributionsCollection {
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def gql(variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req) as resp:
        body = json.load(resp)
    if "errors" in body:
        sys.exit(f"GraphQL error: {body['errors']}")
    return body["data"]["user"]


def fetch():
    user, stars, after = None, 0, None
    while True:
        page = gql({"login": USER, "after": after})
        user = user or page
        repos = page["repositories"]
        stars += sum(r["stargazerCount"] for r in repos["nodes"])
        if not repos["pageInfo"]["hasNextPage"]:
            break
        after = repos["pageInfo"]["endCursor"]
    return user, stars


def longest_streak(days):
    best = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] > 0 else 0
        best = max(best, run)
    return best


def current_streak(days):
    counts = {d["date"]: d["contributionCount"] for d in days}
    day = date.fromisoformat(max(counts))
    if counts.get(day.isoformat(), 0) == 0:  # today not started yet
        day -= timedelta(days=1)
    streak = 0
    while counts.get(day.isoformat(), 0) > 0:
        streak += 1
        day -= timedelta(days=1)
    return streak


# HomeSec SOC palette (matches the github-actions-homesec Stylus skin)
C = {
    "panel": "#10171c", "head": "#141d23", "line": "#1f2a31", "fg": "#c9d4da",
    "dim": "#6f808b", "cyan": "#22c3dc", "green": "#00f20c",
}
HEAT = ["#16212a", "rgba(34,195,220,.28)", "rgba(34,195,220,.5)", "rgba(34,195,220,.75)", "#22c3dc"]
W, PAD = 848, 24  # README content width on github.com; the img is scaled to 100% anyway
CH = 11 * 0.6 + 1.5  # advance of an 11px JetBrains Mono glyph with 1.5px letter-spacing
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def text_w(t, size=11, spacing=1.5):
    return len(t) * (size * 0.6 + spacing)


def font_face(weight, fname):
    with open(os.path.join(FONTS, fname), "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return (f"@font-face {{ font-family: 'JBM'; font-weight: {weight}; "
            f"src: url(data:font/woff2;base64,{data}) format('woff2'); }}")


def heat_levels(days):
    nonzero = sorted(d["contributionCount"] for d in days if d["contributionCount"] > 0)
    if not nonzero:
        return lambda n: 0
    q = [nonzero[int(len(nonzero) * f)] for f in (0.25, 0.5, 0.75)]
    return lambda n: 0 if n == 0 else 1 + sum(n > t for t in q)


def heatmap(weeks, days, y0):
    """Full-width heatmap with month labels; returns (svg, bottom y)."""
    level = heat_levels(days)
    cell = 12
    step = (W - 2 * PAD - cell) / (len(weeks) - 1)
    labels_h = 18
    out, last_month = [], None
    for wi, week in enumerate(weeks):
        x = PAD + wi * step
        first = date.fromisoformat(week["contributionDays"][0]["date"])
        if first.month != last_month:
            if last_month is not None and wi < len(weeks) - 2:
                out.append(f'<text x="{x:.1f}" y="{y0 + 10}" class="dim">{MONTHS[first.month - 1]}</text>')
            last_month = first.month
        for d in week["contributionDays"]:
            row = (date.fromisoformat(d["date"]).weekday() + 1) % 7  # Sunday first, like GitHub
            y = y0 + labels_h + row * step
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="2" '
                       f'fill="{HEAT[level(d["contributionCount"])]}"/>')
    return "".join(out), y0 + labels_h + 6 * step + cell


def brackets(x, y, w, h, leg=14, width=2):
    r, b = x + w, y + h
    paths = [f"M{x},{y + leg} V{y} H{x + leg}", f"M{r - leg},{y} H{r} V{y + leg}",
             f"M{x},{b - leg} V{b} H{x + leg}", f"M{r - leg},{b} H{r} V{b - leg}"]
    return "".join(f'<path d="{p}" fill="none" stroke="{C["cyan"]}" stroke-width="{width}"/>' for p in paths)


def style(extra=""):
    return f"""<style>
    {font_face(400, "jbm-Regular.woff2")}
    {font_face(700, "jbm-Bold.woff2")}
    text {{ font-family: 'JBM', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .title {{ font-size: 12px; font-weight: 700; letter-spacing: 2px; fill: {C["fg"]}; }}
    .label {{ font-size: 11px; letter-spacing: 1.5px; fill: {C["dim"]}; }}
    .big {{ font-size: 28px; font-weight: 700; fill: {C["fg"]}; }}
    .accent {{ fill: {C["cyan"]}; }}
    .dim {{ font-size: 11px; fill: {C["dim"]}; letter-spacing: 1.5px; }}{extra}
  </style>"""


def tile(x, y, w, h, label, value, sub, accent=False):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{C["head"]}" stroke="{C["line"]}"/>'
            f'<path d="M{x},{y + 8} V{y} H{x + 8}" fill="none" stroke="{C["cyan"]}" stroke-width="2"/>'
            f'<text x="{x + 16}" y="{y + 26}" class="label">{escape(label)}</text>'
            f'<text x="{x + 16}" y="{y + 62}" class="big{" accent" if accent else ""}">{escape(value)}</text>'
            f'<text x="{x + 16}" y="{y + 84}" class="dim">{escape(sub)}</text>')


def render(login, tiles, weeks, days, updated):
    head_h = 44
    gap, th = 12, 100
    tw = (W - 2 * PAD - gap * (len(tiles) - 1)) / len(tiles)
    ty = head_h + 24
    tiles_svg = "".join(tile(round(PAD + i * (tw + gap), 1), ty, round(tw, 1), th, *t) for i, t in enumerate(tiles))
    sep = ty + th + 24
    grid, grid_end = heatmap(weeks, days, sep + 18)
    legend_y = grid_end + 24
    sw_end = W - PAD - text_w("MORE") - 6
    sw_start = sw_end - (len(HEAT) - 1) * 14 - 10
    legend = "".join(
        f'<rect x="{sw_start + i * 14:.1f}" y="{legend_y - 9}" width="10" height="10" rx="2" fill="{c}"/>'
        for i, c in enumerate(HEAT))
    sync = f"SYNC {updated}"
    H = legend_y + 20
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub stats for {escape(login)}">
  {style()}
  <defs>
    <pattern id="grid" width="16" height="16" patternUnits="userSpaceOnUse">
      <path d="M16 0H0V16" fill="none" stroke="rgba(34,195,220,.035)" stroke-width="1"/>
    </pattern>
  </defs>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" fill="{C["panel"]}" stroke="{C["line"]}"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" fill="url(#grid)"/>
  <rect x="1" y="1" width="{W - 2}" height="{head_h}" fill="{C["head"]}"/>
  <line x1="1" y1="{head_h + 1}" x2="{W - 1}" y2="{head_h + 1}" stroke="{C["line"]}"/>
  <rect x="{PAD}" y="17" width="3" height="13" fill="{C["cyan"]}"/>
  <text x="{PAD + 12}" y="28" class="title">GITHUB // {escape(login.upper())}</text>
  <circle cx="{W - PAD - text_w(sync) - 8:.1f}" cy="24" r="3.5" fill="{C["green"]}"/>
  <text x="{W - PAD}" y="28" class="dim" text-anchor="end">{sync}</text>
  {tiles_svg}
  <line x1="{PAD}" y1="{sep}" x2="{W - PAD}" y2="{sep}" stroke="{C["line"]}"/>
  {grid}
  <text x="{PAD}" y="{legend_y}" class="dim">LAST 52 WEEKS</text>
  <text x="{sw_start - 8:.1f}" y="{legend_y}" class="dim" text-anchor="end">LESS</text>
  {legend}
  <text x="{W - PAD}" y="{legend_y}" class="dim" text-anchor="end">MORE</text>
  {brackets(0.5, 0.5, W - 1, H - 1)}
</svg>
"""


def section_header(title, index):
    """A HomeSec panel-header bar used as a README heading (GitHub strips CSS, so it's an image)."""
    H = 40
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(title)}">
  {style(f" .h {{ font-size: 13px; font-weight: 700; letter-spacing: 3px; fill: {C['fg']}; }}")}
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" fill="{C["head"]}" stroke="{C["line"]}"/>
  <rect x="{PAD}" y="13" width="3" height="14" fill="{C["cyan"]}"/>
  <text x="{PAD + 12}" y="25" class="h">{escape(title)}</text>
  <text x="{W - PAD}" y="25" class="dim" text-anchor="end">// {index:02d}</text>
  {brackets(0.5, 0.5, W - 1, H - 1, leg=10)}
</svg>
"""


def main():
    user, stars = fetch()
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    weeks = cal["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    total, private = cal["totalContributions"], cc["restrictedContributionsCount"]
    cur, best = current_streak(days), longest_streak(days)
    tiles = [
        ("CONTRIBUTIONS", f"{total:,}", "LAST 365 DAYS"),
        ("PRIVATE", f"{private:,}", f"{round(100 * private / total) if total else 0}% OF TOTAL", True),
        ("STREAK", f"{cur} d", f"BEST {best} D"),
        ("STARS", f"{stars:,}", "PUBLIC REPOS"),
    ]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "stats.svg"), "w") as f:
        f.write(render(USER, tiles, weeks, days, date.today().isoformat()))
    for i, title in enumerate(["ABOUT", "STACK", "STATS"], 1):
        with open(os.path.join(OUT, f"header-{title.lower()}.svg"), "w") as f:
            f.write(section_header(title, i))
    for t in tiles:
        print(f"{t[0]}: {t[1]} ({t[2]})")


if __name__ == "__main__":
    main()
