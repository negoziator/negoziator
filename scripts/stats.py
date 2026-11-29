#!/usr/bin/env python3
"""Render GitHub stats cards (light + dark SVG) including private contributions.

Private contributions are read from the public contribution calendar
(restrictedContributionsCount), so the workflow's built-in GITHUB_TOKEN is enough.
Requires "Include private contributions on my profile" to stay enabled.
"""
import json
import os
import sys
import urllib.request
from datetime import date, timedelta
from html import escape

USER = os.environ.get("STATS_USER", "negoziator")
TOKEN = os.environ["GITHUB_TOKEN"]
OUT = os.environ.get("STATS_OUT", "assets")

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


THEMES = {
    "light": {"title": "#2f80ed", "text": "#434d58", "muted": "#8b949e", "dot": "#2f80ed"},
    "dark": {"title": "#58a6ff", "text": "#c9d1d9", "muted": "#8b949e", "dot": "#58a6ff"},
}


def render(name, rows, theme):
    c = THEMES[theme]
    line_h, top = 26, 62
    height = top + line_h * len(rows) + 6
    items = []
    for i, (label, value) in enumerate(rows):
        y = top + i * line_h
        items.append(
            f'<g transform="translate(25,{y})">'
            f'<circle cx="5" cy="-5" r="4" fill="{c["dot"]}"/>'
            f'<text x="20" y="0" class="label">{escape(label)}</text>'
            f'<text x="300" y="0" class="value">{escape(value)}</text></g>'
        )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="420" height="{height}" viewBox="0 0 420 {height}" role="img" aria-label="{escape(name)}'s GitHub stats">
  <style>
    text {{ font-family: 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; }}
    .title {{ font-size: 18px; font-weight: 600; fill: {c["title"]}; }}
    .label {{ font-size: 14px; fill: {c["text"]}; }}
    .value {{ font-size: 14px; font-weight: 700; fill: {c["text"]}; }}
  </style>
  <text x="25" y="35" class="title">{escape(name)}'s GitHub Stats</text>
  {"".join(items)}
</svg>
"""


def main():
    user, stars = fetch()
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    rows = [
        ("Contributions (last year)", f"{cal['totalContributions']:,}"),
        ("…of which private", f"{cc['restrictedContributionsCount']:,}"),
        ("Current streak", f"{current_streak(days)} days"),
        ("Longest streak (last year)", f"{longest_streak(days)} days"),
        ("Total stars earned", f"{stars:,}"),
    ]
    name = (user["name"] or USER).split()[0]
    os.makedirs(OUT, exist_ok=True)
    for theme in THEMES:
        with open(os.path.join(OUT, f"stats-{theme}.svg"), "w") as f:
            f.write(render(name, rows, theme))
    for label, value in rows:
        print(f"{label}: {value}")


if __name__ == "__main__":
    main()
