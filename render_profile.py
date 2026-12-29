"""Build the GitHub profile SVGs from public data in GitHub Actions."""
from collections import Counter
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import textwrap
from typing import NamedTuple
import unicodedata
import urllib.error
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

REPO_THEMES = {
    "": (Palette("#0d1117", "#30363d", "#f0f6fc", "#c9d1d9", "#8b949e", "#b69bff"),
         "#ff759d", "#ff9a57"),
    "-light": (Palette("#ffffff", "#dedede", "#1f2328", "#24292f", "#57606a", "#6f43e9"),
               "#e92d60", "#d45a17"),
}

QUERY = """
query Profile($owner: String!, $cursor: String) {
  user(login: $owner) {
    name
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


class ReadmeBlocks(HTMLParser):
    """Collect headings and paragraphs from GitHub's rendered README."""

    HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
    SKIP = {"pre", "table", "details", "blockquote", "ol", "ul", "svg", "script", "style"}

    def __init__(self):
        super().__init__()
        self.blocks = []
        self.skip = []
        self.tag = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip.append(tag)
        elif not self.skip:
            if tag == "p" or tag in self.HEADINGS:
                self.tag, self.parts = tag, []
            elif tag == "br" and self.tag:
                self.parts.append(" ")

    def handle_data(self, data):
        if self.tag and not self.skip:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag == self.tag:
            value = re.sub(r"https?://\S+", "", "".join(self.parts)).strip()
            if value:
                self.blocks.append((tag, " ".join(value.split())))
            self.tag = None


RELEASE_NOTE = re.compile(
    r"^(?:release notes|changelog|release\b|cập nhật\b|"
    r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b|v?\d+\.\d+(?:\.\d+)?\s*[:—–])",
    re.I,
)
INTRO_HEADING = re.compile(
    r"^(?:\d+\.\s*)?(?:about|introduction|overview|project overview|what is\b|"
    r"giới thiệu|tổng quan|mục tiêu)(?:\b|$)",
    re.I,
)


def readme_excerpt(html, repo_name):
    parsed = ReadmeBlocks()
    parsed.feed(html)
    parsed.close()
    title, preamble, overview = "", [], []
    section = preamble
    for tag, value in parsed.blocks:
        if tag != "p":
            if tag == "h1" and not title:
                title = value
            else:
                section = overview if INTRO_HEADING.match(value) else None
        elif section is not None:
            section.append(value)

    for paragraphs in (overview, preamble):
        for paragraph in paragraphs:
            if RELEASE_NOTE.match(paragraph):
                break
            if len(paragraph) >= 20 and not paragraph.lower().startswith(("©", "copyright", "license:", "build status:")):
                return textwrap.shorten(paragraph, width=110, placeholder="…")

    title_key = re.sub(r"[\W_]+", "", title.casefold())
    repo_key = re.sub(r"[\W_]+", "", repo_name.casefold())
    if len(title) >= 8 and title_key != repo_key:
        return textwrap.shorten(title, width=110, placeholder="…")
    return ""


def public_readme_intro(repo):
    # The public README endpoint also works for pins owned by another account.
    name = urllib.parse.quote(repo["nameWithOwner"], safe="/")
    request = urllib.request.Request(
        f"https://api.github.com/repos/{name}/readme",
        headers={"Accept": "application/vnd.github.html+json", "User-Agent": "Khoa-Profile"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            html = response.read(262144).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        if error.code in (404, 415):
            return ""
        raise
    return readme_excerpt(html, repo["name"])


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
        "repos": len(repositories),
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
    for repo in featured:
        if not (repo["description"] or "").strip():
            repo["readme_intro"] = public_readme_intro(repo)
    return metrics, languages, featured


def text(x, y, value, size, color, weight=400, anchor="start", *, max_width=None):
    fit = ""
    if max_width is not None:
        width = sum(
            1 if char in "MWmw@" or unicodedata.east_asian_width(char) in {"W", "F"}
            else .31 if char in " fijlI1.,:;–'-"
            else .58 if char.isupper()
            else .54
            for char in value
        ) * size
        if width > max_width:
            fit = f' textLength="{max_width}" lengthAdjust="spacingAndGlyphs"'
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}"{fit}>{escape(value)}</text>')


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

REPO_MOTION = """
    @keyframes repo-icon-pulse {
      0%, 70%, 100% { transform: scale(1); opacity: 1; }
      84% { transform: scale(1.15); opacity: .72; }
    }
    @media (prefers-reduced-motion: no-preference) {
      .repo-icon {
        transform-box: fill-box;
        transform-origin: center;
        animation: repo-icon-pulse 4.2s ease-in-out infinite;
      }
    }
"""

STAR_ICON = "M10 1 12.7 6.8 19 7.6 14.4 12 15.6 18 10 15 4.4 18 5.6 12 1 7.6 7.3 6.8Z"
FORK_ICON = ("M5 6V8Q5 10 7 10H13Q15 10 15 8V6 M10 10V14 "
             "M3 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M13 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 "
             "M8 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0")
REPO_ICON = "M3 16V4Q3 2 5 2H16V18H5a2 2 0 0 1 0-4h11 M7 5v5"

# Paths on a 20px grid in the same order as the overview.
ROWS = (
    ("stars", "Stars", STAR_ICON),
    ("forks", "Forks", FORK_ICON),
    ("contributions", "All-time contributions", "M1 10h4l3-7 4 14 3-7h4"),
    ("commits", "Commits", "M1 10H6 M14 10H19 M6 10a4 4 0 1 0 8 0a4 4 0 1 0-8 0"),
    ("prs", "Pull requests", "M4 6v8 M10 4h4q2 0 2 2v8 M13 1l-3 3 3 3 "
     "M2 4a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M2 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0 "
     "M14 16a2 2 0 1 0 4 0a2 2 0 1 0-4 0"),
    ("issues", "Issues opened", "M2 10a8 8 0 1 0 16 0a8 8 0 1 0-16 0 M10 9v2 M9 10h2"),
    ("repos", "Public repositories", "M3 16V4Q3 2 5 2H16V18H5a2 2 0 0 1 0-4h11 M7 5v5"),
)


def profile_card(title, description, body, palette, height, motion=MOTION, *, corner_radius=12):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="448" height="{height}"
     viewBox="-4 -4 448 {height}" role="img" aria-labelledby="title desc"
     font-family="Segoe UI, Arial, sans-serif">
  <title id="title">{escape(title)}</title>
  <desc id="desc">{escape(description)}</desc>
  <style>{motion}  </style>
  <rect x=".5" y=".5" width="439" height="{height-9}" rx="{corner_radius}" fill="{palette.background}" stroke="{palette.border}"/>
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


def overview(metrics, palette):
    title = f"{metrics['name']}’s GitHub Statistics"
    heading = text(25, 37, title, 19, palette.heading, 600)
    divider = (f"<defs>\n    {divider_defs(palette.heading, 49, 3)}\n  </defs>\n"
               f"  {animated_divider(49, 3, 900)}")
    rows, labels = [heading, divider], []
    for i, (key, label, path) in enumerate(ROWS):
        value = f"{metrics[key]:,}"
        labels.append(f"{label}: {value}")
        y = 69 + i * 26
        icon = (f'<path transform="translate(25 {y-14}) scale(.9)" d="{path}" '
                f'fill="none" stroke="{palette.muted}" stroke-width="1.8" '
                'stroke-linejoin="round" stroke-linecap="round"/>')
        rows.append(row(i, icon + text(55, y, label, 16, palette.body)
                        + text(414, y, value, 16, palette.title, 600, "end")))
    return profile_card(title, ", ".join(labels), "\n  ".join(rows), palette, 254, MOTION + SWEEP_MOTION)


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
    chart = "".join(segments)
    bar = f"""<defs>
    <clipPath id="track"><rect x="25" y="56" width="390" height="10" rx="5"/></clipPath>
    {sweep_gradient("#ffffff")}
  </defs>
  <g clip-path="url(#track)">
    <g class="bar">{chart}</g>
    <g opacity=".48">{sweep_band(56, 10, 1550)}</g>
  </g>"""
    title = "Languages Used (By File Size)"
    heading = text(25, 37, title, 19, palette.title, 600)
    body = "\n  ".join([heading, bar, *rows])
    return profile_card(title, ", ".join(labels), body, palette, 254, MOTION + SWEEP_MOTION)


def repository_summary(repo):
    name = repo["name"]
    description = " ".join((repo["description"] or "").split())
    if not description:
        description = repo.get("readme_intro", "")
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


def repository_card(repo, theme, index):
    palette, icon_color, detail_color = theme
    name, description, language, stars, forks = repository_summary(repo)
    title = name if len(name) <= 36 else name[:35] + "…"
    heading = (f'<g class="repo-icon" style="animation-delay:{index * 240}ms">'
               + icon(REPO_ICON, 27, 20, icon_color) + "</g>"
               + text(53, 36, title, 20, palette.heading, 600, max_width=361))
    lines = textwrap.wrap(description, width=46, max_lines=2, placeholder="…")
    details = ""
    if lines:
        details = f'<path d="m36 53-7 11h4l-1 6 7-10h-4z" fill="{detail_color}"/>'
        details += "".join(text(49, 67 + 18 * i, line, 15, palette.body, max_width=365)
                           for i, line in enumerate(lines))
    footer = ""
    x = 25
    if language:
        color = (repo["primaryLanguage"]["color"] or "").lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", color):
            color = palette.heading
        short = language if len(language) <= 16 else language[:15] + "…"
        width = 29 + 8 * len(short)
        dot = f'<circle cx="{x+7}" cy="105" r="6" fill="{color}" stroke="{palette.muted}" stroke-opacity=".24"/>'
        footer = dot + text(x + 22, 110, short, 14, palette.body, max_width=width - 25)
        x += width + 8
    for key, path in (("stargazerCount", STAR_ICON), ("forkCount", FORK_ICON)):
        count = compact_count(repo[key])
        footer += icon(path, x, 95, icon_color) + text(x + 25, 110, count, 14, palette.body)
        x += 39 + 8 * len(count)
    rows = "\n    ".join(row(index + i, content)
                        for i, content in enumerate((heading, details, footer)) if content)
    body = f"""<defs>
    <clipPath id="panel"><rect x="1" y="1" width="438" height="125" rx="4"/></clipPath>
  </defs>
  <g clip-path="url(#panel)">
    {rows}
  </g>"""
    summary = " · ".join(value for value in (description, language, stars, forks) if value)
    return profile_card(name, summary, body, palette, 136, MOTION + REPO_MOTION, corner_radius=5)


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
        version = f"?v=repo-readme-{urllib.parse.quote(repo['nameWithOwner'], safe='')}"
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
        write_card("languages" + suffix, language_card(languages, palette))
        for index, repo in enumerate(repositories):
            write_card(f"work-{index + 1}{suffix}", repository_card(repo, REPO_THEMES[suffix], index))
    update_featured_section(repositories)


if __name__ == "__main__":
    render(*collect())
