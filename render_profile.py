"""Build the GitHub profile SVGs from public data in GitHub Actions."""
from collections import Counter
from html import escape
import json
import os
from pathlib import Path
import re
import textwrap
from typing import NamedTuple
import urllib.parse
import urllib.request
from xml.etree import ElementTree as ET

PROFILE = Path(__file__).resolve().parent / "profile"
OWNER = "TranDangKhoaAutomation"
README = PROFILE.parent / "README.md"
RAW_PROFILE = f"https://raw.githubusercontent.com/{OWNER}/{OWNER}/main/profile/"
PROJECTS_START = "<!-- featured-repositories:start -->"
PROJECTS_END = "<!-- featured-repositories:end -->"


class Palette(NamedTuple):
    background: str
    border: str
    title: str
    body: str
    muted: str
    heading: str


THEMES = {
    "": Palette("#101c27", "#2a404f", "#f2f8ff", "#cedeeb", "#aac1d1", "#58a6ff"),
    "-light": Palette("#f8fafc", "#d5e0e8", "#112b3c", "#344f63", "#496378", "#0969da"),
}

QUERY = """
query Profile($owner: String!, $cursor: String) {
  user(login: $owner) {
    name
    followers { totalCount }
    contributionsCollection { contributionYears }
    pinnedItems(first: 6, types: REPOSITORY) {
      nodes { ...CardRepository }
    }
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, privacy: PUBLIC) {
      pageInfo { hasNextPage endCursor }
      nodes {
        ...CardRepository
        languages(first: 100, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
fragment CardRepository on Repository {
  name nameWithOwner url description stargazerCount forkCount isPrivate isFork isArchived isEmpty pushedAt
  primaryLanguage { name color }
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


def featured_repositories(pinned, repositories):
    profile_repo = f"{OWNER}/{OWNER}".lower()
    public_pins = [
        repo for repo in pinned
        if repo and not repo["isPrivate"] and repo["nameWithOwner"].lower() != profile_repo
    ]
    if public_pins:
        return public_pins

    recent = [
        repo for repo in repositories
        if not (repo["isPrivate"] or repo["isFork"] or repo["isArchived"] or repo["isEmpty"])
        and repo["nameWithOwner"].lower() != profile_repo
    ]
    return sorted(recent, key=lambda repo: (repo["pushedAt"] or "", repo["nameWithOwner"]),
                  reverse=True)[:4]


def collect():
    repositories, colors = [], {}
    sizes = Counter()
    cursor = None
    while True:
        user = github(QUERY, cursor=cursor)
        repos = user["repositories"]
        repositories.extend(repos["nodes"])
        for repo in repos["nodes"]:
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
        "stars": sum(repo["stargazerCount"] for repo in repositories),
        "forks": sum(repo["forkCount"] for repo in repositories),
        "contributions": sum(totals.values()),
        "commits": totals["totalCommitContributions"],
        "prs": totals["totalPullRequestContributions"],
        "issues": totals["totalIssueContributions"],
        "source_repos": sum(not repo["isFork"] for repo in repositories),
        "followers": user["followers"]["totalCount"],
        "repos": len(repositories),
        "language_count": len(sizes),
    }
    if not metrics["commits"] or not sizes.total():
        raise ValueError("Missing contribution or language data")
    # Use every language in the denominator, including the tail grouped as Other.
    languages = [(name, size, colors[name]) for name, size in
                 sorted(sizes.items(), key=lambda item: (-item[1], item[0]))]
    if len(languages) > 12:
        other = sum(size for _, size, _ in languages[11:])
        languages = languages[:11] + [("Other", other, "#8b949e")]
    featured = featured_repositories(user["pinnedItems"]["nodes"], repositories)
    return metrics, languages, featured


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

SWEEP_MOTION = """
    @keyframes sweep {
      0% { transform: translateX(-115px); }
      72%, 100% { transform: translateX(390px); }
    }
    @media (prefers-reduced-motion: no-preference) {
      .sweep { animation: sweep 4.2s linear infinite; }
    }
"""

STAR_ICON = "M10 1 12.7 6.8 19 7.6 14.4 12 15.6 18 10 15 4.4 18 5.6 12 1 7.6 7.3 6.8Z"
FORK_ICON = ("M5 6V8Q5 10 7 10H13Q15 10 15 8V6 M10 10V14 "
             "M3 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M13 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 "
             "M8 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0")
ACTIVITY_ICON = "M1 10h4l3-7 4 14 3-7h4"
REPO_ICON = "M3 16V4Q3 2 5 2H16V18H5a2 2 0 0 1 0-4h11 M7 5v5"
CODE_ICON = "M6 6l-4 4 4 4 M14 6l4 4-4 4 M12 3 8 17"
FILES_ICON = "M6 2h6l4 4v11H6z M12 2v5h4 M3 5v14h10"
CHART_ICON = "M2 2v16h16 M6 14v-4 M11 14V6 M16 14V2"
CLOCK_ICON = "M2 10a8 8 0 1 0 16 0 8 8 0 1 0-16 0 M10 5v5l3 2"

# Paths on a 20px grid in the same order as the overview.
ROWS = (
    ("commits", "Commits", "M1 10H6 M14 10H19 M6 10a4 4 0 1 0 8 0a4 4 0 1 0-8 0"),
    ("forks", "Forks", FORK_ICON),
    ("prs", "Pull requests", "M4 6v8 M10 4h4q2 0 2 2v8 M13 1l-3 3 3 3 "
     "M2 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M2 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0 "
     "M14 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0"),
    ("issues", "Issues opened", "M2 10a8 8 0 1 0 16 0a8 8 0 1 0-16 0 M10 6v5 M10 14h.01"),
    ("source_repos", "Original repos", "M3 16V4Q3 2 5 2H16V18H5a2 2 0 0 1 0-4h11 M7 5l-1 2 1 2 M11 5l1 2-1 2"),
    ("followers", "Followers", "M2 17v-2a3 3 0 0 1 3-3h6a3 3 0 0 1 3 3v2 M16 12a3 3 0 0 1 2 3v2 M5 6a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M14 3a3 3 0 0 1 0 6"),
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


def sweep_gradient(color):
    return f"""<linearGradient id="highlight">
      <stop stop-color="{color}" stop-opacity="0"/>
      <stop offset=".55" stop-color="{color}"/>
      <stop offset="1" stop-color="{color}" stop-opacity="0"/>
    </linearGradient>"""


def sweep_band(y, height, delay):
    return f"""<rect class="sweep" x="25" y="{y}" width="115" height="{height}" fill="url(#highlight)"
          transform="translate(-115 0)" style="animation-delay:{delay}ms"/>"""


def divider_defs(color, y, height):
    return f"""<clipPath id="divider"><rect x="25" y="{y}" width="390" height="{height}" rx="{height / 2:g}"/></clipPath>
    <linearGradient id="track">
      <stop stop-color="{color}" stop-opacity=".75"/>
      <stop offset="1" stop-color="{color}" stop-opacity=".20"/>
    </linearGradient>
    {sweep_gradient(color)}"""


def animated_divider(y, height, delay):
    return f"""<g clip-path="url(#divider)">
    <rect x="25" y="{y}" width="390" height="{height}" fill="url(#track)"/>
    {sweep_band(y, height, delay)}
  </g>"""


def icon(path, x, y, color):
    return (f'<path d="{path}" transform="translate({x} {y})" fill="none" stroke="{color}" '
            'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')


def stats_heading(title, path, palette):
    return (f'<rect x="25" y="20" width="32" height="32" rx="8" fill="{palette.heading}" fill-opacity=".12"/>'
            + icon(path, 31, 26, palette.heading)
            + text(68, 43, title, 19, palette.title, 600))


def summary_tile(x, width, value, label, path, palette):
    return (f'<rect x="{x}" y="65" width="{width}" height="57" rx="8" '
            f'fill="{palette.heading}" fill-opacity=".065" stroke="{palette.border}"/>'
            + icon(path, x + 11, 76, palette.heading)
            + text(x + 38, 92, value, 22, palette.title, 700)
            + text(x + 11, 112, label, 13, palette.body, 600))


def overview(metrics, palette):
    title = f"{metrics['name']}’s GitHub Statistics"
    heading = stats_heading(title, CHART_ICON, palette)
    divider = (f"<defs>\n    {divider_defs(palette.heading, 136, 3)}\n  </defs>\n"
               f"  {animated_divider(136, 3, 900)}")
    rows, labels = [heading], []
    for i, (key, label, path) in enumerate((
        ("contributions", "Contributions", ACTIVITY_ICON),
        ("stars", "Stars earned", STAR_ICON),
        ("repos", "Public repositories", REPO_ICON),
    )):
        value = f"{metrics[key]:,}"
        full_label = "All-time contributions" if key == "contributions" else label
        labels.append(f"{full_label}: {value}")
        rows.append(row(i, summary_tile(25 + 132 * i, 126, value, label, path, palette)))
    rows.append(divider)
    for y in (190, 234):
        rows.append(f'<path d="M25 {y}h177 m35 0h178" stroke="{palette.border}"/>')
    for i, (key, label, path) in enumerate(ROWS):
        value = f"{metrics[key]:,}"
        labels.append(f"{label}: {value}")
        line, column = divmod(i, 2)
        x, y = 25 + 212 * column, 173 + 44 * line
        rows.append(row(i + 3, icon(path, x, y - 15, palette.heading)
                        + text(x + 28, y, label, 16, palette.body)
                        + text(x + 177, y, value, 17, palette.title, 600, "end")))
    return profile_card(title, ", ".join(labels), "\n  ".join(rows), palette, 290, MOTION + SWEEP_MOTION)


def language_card(languages, language_count, palette):
    total = sum(size for _, size, _ in languages)
    code_size = f"{total / (1024 * 1024):,.1f} MiB"
    segments, rows, labels = [], [], []
    offset = 25
    for i, (name, size, color) in enumerate(languages):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Invalid language color")
        width = 390 * size / total
        pct = f"{size / total:.2%}"
        labels.append(f"{name} {pct}")
        segments.append(f'<rect x="{offset:.3f}" y="135" width="{width:.3f}" height="10" fill="{color}"/>')
        offset += width
        column, line = divmod(i, 6)
        x, y = 25 + 210 * column, 167 + 20 * line
        dot = f'<circle cx="{x+6}" cy="{y-5}" r="5.5" fill="{color}"/>'
        short = name if len(name) <= 12 else name[:11] + "…"
        rows.append(row(2 * line + column + 2, dot + text(x+19, y, short, 15, palette.title, 600)
                        + text(x+180, y, pct, 15, palette.muted, 400, "end")))
    chart = "".join(segments)
    bar = f"""<defs>
    <clipPath id="track"><rect x="25" y="135" width="390" height="10" rx="5"/></clipPath>
    {sweep_gradient("#ffffff")}
  </defs>
  <g clip-path="url(#track)">
    <g class="bar">{chart}</g>
    <g opacity=".48">{sweep_band(135, 10, 1550)}</g>
  </g>"""
    title = "Languages Used (By File Size)"
    heading = stats_heading(title, CODE_ICON, palette)
    tiles = [
        row(0, summary_tile(25, 188, f"{language_count:,}", "Languages detected", CODE_ICON, palette)),
        row(1, summary_tile(227, 188, code_size, "Total source size", FILES_ICON, palette)),
    ]
    description = ", ".join([f"{language_count:,} languages", f"{code_size} total source size", *labels])
    body = "\n  ".join([heading, *tiles, bar, *rows])
    return profile_card(title, description, body, palette, 290, MOTION + SWEEP_MOTION)


def repository_summary(repo):
    name = repo["name"]
    description = " ".join((repo["description"] or "").split())
    if not description and repo["pushedAt"]:
        description = f"Last push · {repo['pushedAt'][:10]}"
    language = (repo["primaryLanguage"] or {}).get("name", "")
    stars = repo["stargazerCount"]
    forks = repo["forkCount"]
    star_count = f"{stars:,} {'star' if stars == 1 else 'stars'}"
    fork_count = f"{forks:,} {'fork' if forks == 1 else 'forks'}"
    return name, description, language, star_count, fork_count


def compact_count(value):
    for scale, suffix in ((1_000_000, "m"), (1_000, "k")):
        if value >= scale:
            return f"{value / scale:.1f}".removesuffix(".0") + suffix
    return str(value)


def repository_card(repo, palette, index):
    name, description, language, stars, forks = repository_summary(repo)
    title = name if len(name) <= 36 else name[:35] + "…"
    heading = icon(REPO_ICON, 25, 21, palette.heading) + text(55, 37, title, 19, palette.heading, 600)
    lines = textwrap.wrap(description, width=43, max_lines=2, placeholder="…")
    details = ""
    if lines:
        description_icon = FILES_ICON if (repo["description"] or "").strip() else CLOCK_ICON
        details = icon(description_icon, 25, 66, palette.muted)
        details += "".join(text(55, 81 + 21 * i, line, 16, palette.body)
                           for i, line in enumerate(lines))
    footer = ""
    if language:
        color = (repo["primaryLanguage"]["color"] or "").lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", color):
            color = palette.heading
        short = language if len(language) <= 16 else language[:15] + "…"
        footer = f'<circle cx="31" cy="131" r="5.5" fill="{color}" stroke="{palette.muted}" stroke-opacity=".32"/>'
        footer += text(44, 136, short, 15, palette.body, 600)
    stars_x = 191 if language else 25
    fork_x = stars_x + 96
    footer += (icon(STAR_ICON, stars_x, 121, palette.heading)
               + text(stars_x + 25, 136, compact_count(repo["stargazerCount"]), 15, palette.body, 600)
               + icon(FORK_ICON, fork_x, 121, palette.heading)
               + text(fork_x + 25, 136, compact_count(repo["forkCount"]), 15, palette.body, 600))
    rows = "\n    ".join(row(index + i, content)
                        for i, content in enumerate((heading, details, footer)) if content)
    body = f"""<defs>
    <clipPath id="panel"><rect x="1" y="1" width="438" height="156" rx="11"/></clipPath>
    {divider_defs(palette.heading, 51, 4)}
  </defs>
  {animated_divider(51, 4, index * 190)}
  <g clip-path="url(#panel)">
    {rows}
  </g>"""
    summary = " · ".join(value for value in (description, language, stars, forks) if value)
    return profile_card(name, summary, body, palette, 167, MOTION + SWEEP_MOTION)


def update_featured_section(repositories):
    readme = README.read_text(encoding="utf-8")
    before, start, rest = readme.partition(PROJECTS_START)
    if not start or rest.count(PROJECTS_START) or rest.count(PROJECTS_END) != 1:
        raise ValueError("Expected one featured repository section in README.md")
    _, end, after = rest.partition(PROJECTS_END)

    images = ['<p align="center">'] if repositories else []
    for index, repo in enumerate(repositories, start=1):
        name, description, language, stars, forks = repository_summary(repo)
        alt = escape(" · ".join(value for value in (name, description, language, stars, forks) if value))
        version = f"?v=repo-card-v2-{urllib.parse.quote(repo['nameWithOwner'], safe='')}"
        asset = f"{RAW_PROFILE}work-{index}"
        dark = f"{asset}.svg{version}"
        light = f"{asset}-light.svg{version}"
        images.append(f"""  <a href="{escape(repo['url'])}"><picture><source
    media="(prefers-color-scheme: dark)" srcset="{dark}" /><source
    media="(prefers-color-scheme: light)" srcset="{light}" /><img
    width="412" src="{light}" alt="{alt}" /></picture></a>""")
        if index % 2 == 0 and index < len(repositories):
            images.append("  <br />")
    if images:
        images.append("</p>")
    section = "\n".join([start, *images, end])
    README.write_text(before + section + after, encoding="utf-8", newline="\n")


def render(metrics, languages, repositories):
    for suffix, palette in THEMES.items():
        write_card("activity" + suffix, overview(metrics, palette))
        write_card("languages" + suffix, language_card(languages, metrics["language_count"], palette))
        for index, repo in enumerate(repositories):
            write_card(f"work-{index + 1}{suffix}", repository_card(repo, palette, index))
    update_featured_section(repositories)


if __name__ == "__main__":
    render(*collect())
