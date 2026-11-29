#!/usr/bin/env python3
"""Render a HomeSec-style GitHub stats card (SVG) including private contributions.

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
W, PAD = 500, 24
CH = 11 * 0.6 + 1.5  # advance of an 11px JetBrains Mono glyph with 1.5px letter-spacing


def text_w(t):
    return len(t) * CH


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
    level = heat_levels(days)
    cell, gap = 7, 1.5
    out = []
    for wi, week in enumerate(weeks):
        for d in week["contributionDays"]:
            row = (date.fromisoformat(d["date"]).weekday() + 1) % 7  # Sunday first, like GitHub
            x = PAD + wi * (cell + gap)
            y = y0 + row * (cell + gap)
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="1" '
                       f'fill="{HEAT[level(d["contributionCount"])]}"/>')
    return "".join(out), y0 + 7 * (cell + gap)


def brackets(w, h, leg=14, inset=0.5):
    a, b = inset, inset
    r, t = w - inset, h - inset
    paths = [f"M{a},{b + leg} V{b} H{a + leg}", f"M{r - leg},{b} H{r} V{b + leg}",
             f"M{a},{t - leg} V{t} H{a + leg}", f"M{r - leg},{t} H{r} V{t - leg}"]
    return "".join(f'<path d="{p}" fill="none" stroke="{C["cyan"]}" stroke-width="2"/>' for p in paths)


def render(login, rows, weeks, days, updated):
    head_h = 44
    row_h, rows_top = 26, head_h + 30
    items = []
    for i, (label, value, sub) in enumerate(rows):
        y = rows_top + i * row_h
        lx = PAD + (14 if sub else 0)
        prefix = (f'<path d="M{PAD + 3},{y - 16} V{y - 4} H{PAD + 10}" fill="none" stroke="{C["dim"]}"/>'
                  if sub else "")
        items.append(
            f'{prefix}<text x="{lx}" y="{y}" class="label">{escape(label)}</text>'
            f'<text x="{W - PAD}" y="{y}" class="value{" accent" if sub else ""}" text-anchor="end">{escape(value)}</text>'
        )
    sep = rows_top + (len(rows) - 1) * row_h + 18
    grid, grid_end = heatmap(weeks, days, sep + 18)
    legend_y = grid_end + 16
    sw_end = W - PAD - text_w("MORE") - 6
    sw_start = sw_end - (len(HEAT) - 1) * 10 - 7
    legend = "".join(
        f'<rect x="{sw_start + i * 10:.1f}" y="{legend_y - 8}" width="7" height="7" rx="1" fill="{c}"/>'
        for i, c in enumerate(HEAT))
    sync = f"SYNC {updated}"
    H = legend_y + 16
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub stats for {escape(login)}">
  <style>
    {font_face(400, "jbm-Regular.woff2")}
    {font_face(700, "jbm-Bold.woff2")}
    text {{ font-family: 'JBM', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .title {{ font-size: 12px; font-weight: 700; letter-spacing: 2px; fill: {C["fg"]}; }}
    .label {{ font-size: 11px; letter-spacing: 1.5px; fill: {C["dim"]}; }}
    .value {{ font-size: 14px; font-weight: 700; fill: {C["fg"]}; }}
    .accent {{ fill: {C["cyan"]}; }}
    .dim {{ font-size: 11px; fill: {C["dim"]}; letter-spacing: 1.5px; }}
  </style>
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
  {"".join(items)}
  <line x1="{PAD}" y1="{sep}" x2="{W - PAD}" y2="{sep}" stroke="{C["line"]}"/>
  {grid}
  <text x="{PAD}" y="{legend_y}" class="dim">52W</text>
  <text x="{sw_start - 6:.1f}" y="{legend_y}" class="dim" text-anchor="end">LESS</text>
  {legend}
  <text x="{W - PAD}" y="{legend_y}" class="dim" text-anchor="end">MORE</text>
  {brackets(W, H)}
</svg>
"""


def main():
    user, stars = fetch()
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    weeks = cal["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    rows = [
        ("CONTRIBUTIONS · 1Y", f"{cal['totalContributions']:,}", False),
        ("PRIVATE", f"{cc['restrictedContributionsCount']:,}", True),
        ("STREAK · CURRENT", f"{current_streak(days)} d", False),
        ("STREAK · LONGEST", f"{longest_streak(days)} d", False),
        ("STARS", f"{stars:,}", False),
    ]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "stats.svg"), "w") as f:
        f.write(render(USER, rows, weeks, days, date.today().isoformat()))
    for label, value, _ in rows:
        print(f"{label}: {value}")


if __name__ == "__main__":
    main()
