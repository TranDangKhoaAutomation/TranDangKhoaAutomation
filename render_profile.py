"""Build the GitHub profile SVGs from public data in GitHub Actions."""
from collections import Counter
from html import escape
import json
import os
from pathlib import Path
import re
from typing import NamedTuple
import urllib.request
from xml.etree import ElementTree as ET

PROFILE = Path(__file__).resolve().parent / "profile"
OWNER = "TranDangKhoaAutomation"


class Palette(NamedTuple):
    background: str
    border: str
    title: str
    body: str
    muted: str
    colors: tuple[str, ...]
    heading: str


THEMES = {
    "": Palette("#101c27", "#2a404f", "#f2f8ff", "#cedeeb", "#aac1d1",
                ("#54dfc3", "#80baff", "#ffc267", "#c1a2ff"), "#58a6ff"),
    "-light": Palette("#f8fafc", "#d5e0e8", "#112b3c", "#344f63", "#496378",
                      ("#00796e", "#2168c4", "#a75400", "#7850bf"), "#0969da"),
}

QUERY = """
query Profile($owner: String!, $cursor: String) {
  user(login: $owner) {
    name
    contributionsCollection { contributionYears }
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, privacy: PUBLIC) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name isFork stargazerCount forkCount
        languages(first: 100, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""

CONTRIBUTIONS = """
query Contributions($owner: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $owner) {
    contributionsCollection(from: $from, to: $to) {
      totalRepositoryContributions
      totalIssueContributions
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
    }
  }
}
"""


def github(query, **variables):
    headers = {"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
               "Content-Type": "application/json", "User-Agent": "Khoa-Profile"}
    body = json.dumps({"query": query, "variables": {"owner": OWNER, **variables}})
    request = urllib.request.Request("https://api.github.com/graphql", body.encode(), headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise ValueError([err["message"] for err in result["errors"]])
    return result["data"]["user"]


def collect():
    stars, colors = {}, {}
    sizes = Counter()
    forks = 0
    cursor = None
    while True:
        user = github(QUERY, cursor=cursor)
        repos = user["repositories"]
        for repo in repos["nodes"]:
            stars[repo["name"].lower()] = repo["stargazerCount"]
            forks += repo["forkCount"]
            if not repo["isFork"]:
                for edge in repo["languages"]["edges"]:
                    name = edge["node"]["name"]
                    sizes[name] += edge["size"]
                    colors[name] = edge["node"]["color"] or "#8b949e"
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]

    # As in jstrieb/github-stats, sum GitHub's five contribution types by year.
    # The workflow's repository token only sees public activity outside this repo.
    totals = Counter()
    for year in user["contributionsCollection"]["contributionYears"]:
        dates = {"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"}
        totals.update(github(CONTRIBUTIONS, **dates)["contributionsCollection"])
    metrics = {
        "name": user["name"] or OWNER,
        "stars": sum(stars.values()),
        "forks": forks,
        "contributions": sum(totals.values()),
        "commits": totals["totalCommitContributions"],
        "prs": totals["totalPullRequestContributions"],
        "issues": totals["totalIssueContributions"],
        "repos": len(stars),
    }
    if not metrics["commits"] or not sizes.total():
        raise ValueError("Missing contribution or language data")
    # Use every language in the denominator, including the tail grouped as Other.
    languages = [(name, size, colors[name]) for name, size in
                 sorted(sizes.items(), key=lambda item: (-item[1], item[0]))]
    if len(languages) > 12:
        other = sum(size for _, size, _ in languages[11:])
        languages = languages[:11] + [("Other", other, "#8b949e")]
    return metrics, languages, stars


def text(x, y, value, size, color, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')


def write_card(name, svg):
    ET.fromstring(svg)
    with (PROFILE / f"{name}.svg").open("w", encoding="utf-8", newline="\n") as out:
        out.write(svg)


# A short entrance on load, with readable static defaults for reduced motion,
# image previews and clients without animation support.
MOTION = """
    @keyframes enter {
      from { transform: translateX(-82px); opacity: 0; }
      to { transform: translateX(0); opacity: 1; }
    }
    @keyframes reveal {
      from { transform: scaleX(0); }
      to { transform: scaleX(1); }
    }
    @media (prefers-reduced-motion: no-preference) {
      .row { animation: enter .85s cubic-bezier(.2,.7,.25,1) both; }
      .bar { transform-origin: 25px 0; animation: reveal 1.2s ease-in-out both; }
    }
"""

PROJECT_MOTION = """
    @keyframes sweep {
      0% { transform: translateX(-115px); }
      72%, 100% { transform: translateX(390px); }
    }
    @media (prefers-reduced-motion: no-preference) {
      .sweep { animation: sweep 4.2s linear infinite; }
    }
"""

STAR_ICON = "M10 1 12.7 6.8 19 7.6 14.4 12 15.6 18 10 15 4.4 18 5.6 12 1 7.6 7.3 6.8Z"

# Paths on a 20px grid in the same order as the overview.
ROWS = (
    ("stars", "Stars", STAR_ICON),
    ("forks", "Forks", "M5 6V8Q5 10 7 10H13Q15 10 15 8V6 M10 10V14 "
     "M3 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M13 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 "
     "M8 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0"),
    ("contributions", "All-time contributions", "M1 10h4l3-7 4 14 3-7h4"),
    ("commits", "Commits", "M1 10H6 M14 10H19 M6 10a4 4 0 1 0 8 0a4 4 0 1 0-8 0"),
    ("prs", "Pull requests", "M4 6v8 M10 4h4q2 0 2 2v8 M13 1l-3 3 3 3 "
     "M2 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M2 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0 "
     "M14 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0"),
    ("issues", "Issues opened", "M2 10a8 8 0 1 0 16 0a8 8 0 1 0-16 0 M10 9v2 M9 10h2"),
    ("repos", "Public repositories", "M3 16V4Q3 2 5 2H16V18H5a2 2 0 0 1 0-4h11 M7 5v5"),
)


def profile_card(title, description, body, palette, height, motion=MOTION):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="448" height="{height}"
     viewBox="-4 -4 448 {height}" role="img" aria-labelledby="title desc"
     font-family="Segoe UI, Arial, sans-serif">
  <title id="title">{escape(title)}</title>
  <desc id="desc">{escape(description)}</desc>
  <style>{motion}  </style>
  <rect x=".5" y=".5" width="439" height="{height-9}" rx="12" fill="{palette.background}" stroke="{palette.border}"/>
  {body}
</svg>
"""


def row(index, body):
    return f'<g class="row" style="animation-delay:{index * 150}ms">{body}</g>'


def overview(metrics, palette):
    title = f"{metrics['name']}’s GitHub Statistics"
    rows, labels = [text(25, 37, title, 19, palette.heading, 600)], []
    for i, (key, label, path) in enumerate(ROWS):
        value = f"{metrics[key]:,}"
        labels.append(f"{label}: {value}")
        y = 69 + i * 26
        icon = (f'<path transform="translate(25 {y-14}) scale(.9)" d="{path}" '
                f'fill="none" stroke="{palette.muted}" stroke-width="1.8" '
                'stroke-linejoin="round" stroke-linecap="round"/>')
        rows.append(row(i, icon + text(55, y, label, 16, palette.body)
                        + text(414, y, value, 16, palette.title, 600, "end")))
    return profile_card(title, ", ".join(labels), "\n  ".join(rows), palette, 254)


def language_card(languages, palette):
    total = sum(size for _, size, _ in languages)
    segments, rows, labels = [], [], []
    offset = 25
    for i, (name, size, color) in enumerate(languages):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Invalid language color")
        width = 390 * size / total
        pct = f"{size / total:.2%}"
        labels.append(f"{name} {pct}")
        segments.append(f'<rect x="{offset:.3f}" y="56" width="{width:.3f}" height="10" fill="{color}"/>')
        offset += width
        column, line = divmod(i, 6)
        x, y = 25 + 210 * column, 95 + 26 * line
        dot = f'<circle cx="{x+6}" cy="{y-5}" r="5.5" fill="{color}"/>'
        short = name if len(name) <= 12 else name[:11] + "…"
        rows.append(row(2 * line + column, dot + text(x+19, y, short, 15, palette.title, 600)
                        + text(x+180, y, pct, 15, palette.muted, 400, "end")))
    bar = ('<clipPath id="track"><rect x="25" y="56" width="390" height="10" rx="5"/></clipPath>\n'
           '  <g clip-path="url(#track)"><g class="bar">' + "".join(segments) + "</g></g>")
    title = "Languages Used (By File Size)"
    heading = text(25, 37, title, 19, palette.title, 600)
    body = "\n  ".join([heading, bar, *rows])
    return profile_card(title, ", ".join(labels), body, palette, 254)


PROJECTS = [
    ("agrisort-ai", "AGRISORT-AI", "Embedded control for a produce sorter",
     "with QR codes for traceability.", "Automation  ·  UNETI 115",
     "M4 21L15 10 M6 19C-1 4 14 7 20 3C21 16 16 21 6 19Z"),
    ("motor-control-deck", "Motor Control Deck", "Test up to four motors from a PC over",
     "USB CDC or UART.", "STM32  ·  Python",
     "M3.5 18a10 10 0 1 1 17 0H3.5Z M12 14l5-6 M5 12h1 M12 5v1 M18 12h1"),
    ("robot-dhtd18a2hn-2025", "Robot DHTD18A2HN", "A Bluetooth-controlled robot with a",
     "servo arm for a student robotics event.", "ESP32  ·  Robotics",
     "M4 10q0-3 3-3h10q3 0 3 3v7q0 3-3 3H7q-3 0-3-3Z M12 7V3h-2 M9 12v2 M15 12v2 M2 12v3 M22 12v3"),
    ("codex-plugin-bridge", "Codex Plugin Bridge", "Connect AI assistants to engineering",
     "tools on Windows with scoped access.", "MCP  ·  Windows",
     "M9 8l-5 4 5 4 M15 8l5 4-5 4 M14 4l-4 16"),
]


def project_card(title, first, second, stack, icon, stars, palette, index):
    count = f"{stars:,}"
    accent = palette.colors[index]
    heading = (
        '<g fill="none" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">'
        f'<path transform="translate(25 21) scale(.75)" d="{icon}" stroke="{accent}"/>'
        f'<path transform="translate({390 - 10 * len(count)} 23) scale(.8)" '
        f'd="{STAR_ICON}" stroke="{palette.muted}"/></g>'
        + text(55, 37, title, 19, palette.heading, 600)
        + text(414, 37, count, 16, palette.title, 600, "end")
    )
    description = text(25, 79, first, 16, palette.body) + text(25, 101, second, 16, palette.body)
    footer = (
        f'<circle cx="30.5" cy="131" r="5.5" fill="{accent}"/>'
        + text(44, 136, stack, 15, palette.title, 600)
        + f'<path d="M402 137l11-11 M404 126h9v9" fill="none" stroke="{palette.muted}" '
          'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    body = f"""<defs>
    <clipPath id="panel"><rect x="1" y="1" width="438" height="156" rx="11"/></clipPath>
    <clipPath id="divider"><rect x="25" y="51" width="390" height="4" rx="2"/></clipPath>
    <linearGradient id="track">
      <stop stop-color="{accent}" stop-opacity=".75"/>
      <stop offset="1" stop-color="{accent}" stop-opacity=".20"/>
    </linearGradient>
    <linearGradient id="highlight">
      <stop stop-color="{accent}" stop-opacity="0"/>
      <stop offset=".55" stop-color="{accent}"/>
      <stop offset="1" stop-color="{accent}" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <g clip-path="url(#divider)">
    <rect x="25" y="51" width="390" height="4" fill="url(#track)"/>
    <rect class="sweep" x="25" y="51" width="115" height="4" fill="url(#highlight)"
          transform="translate(-115 0)" style="animation-delay:{index * 190}ms"/>
  </g>
  <g clip-path="url(#panel)">
    {row(index, heading)}
    {row(index + 1, description)}
    {row(index + 2, footer)}
  </g>"""
    summary = f"{first} {second} {stack}. Stars: {count}"
    return profile_card(title, summary, body, palette, 167, MOTION + PROJECT_MOTION)


def render(metrics, languages, stars):
    names = {"robot-dhtd18a2hn-2025": "robot_dhtd18a2hn_2025"}
    for suffix, palette in THEMES.items():
        write_card("activity" + suffix, overview(metrics, palette))
        write_card("languages" + suffix, language_card(languages, palette))
        for index, (slug, *info) in enumerate(PROJECTS):
            count = stars[names.get(slug, slug)]
            svg = project_card(*info, count, palette, index)
            write_card(f"work-{slug}{suffix}", svg)


if __name__ == "__main__":
    render(*collect())
