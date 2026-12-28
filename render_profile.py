"""Collect public GitHub data and render cards using my github-readme-stats deployment."""
from html import escape
import json
import os
from pathlib import Path
import re
import urllib.request
from typing import NamedTuple
from xml.etree import ElementTree as ET

PROFILE = Path(__file__).resolve().parent / "profile"
RENDERER = "https://github-readme-stats-ten-liard-57.vercel.app/api/profile"
OWNER = "TranDangKhoaAutomation"


class Palette(NamedTuple):
    background: str
    border: str
    title: str
    body: str
    muted: str
    gold: str
    colors: tuple[str, ...]


THEMES = {
    "": Palette("#101c27", "#2a404f", "#f2f8ff", "#cedeeb", "#aac1d1", "#ffcb77",
                ("#54dfc3", "#80baff", "#ffc267", "#c1a2ff",
                 "#ff9185", "#65d4f5", "#f796c5", "#a3d47d")),
    "-light": Palette("#f8fafc", "#d5e0e8", "#112b3c", "#344f63", "#496378", "#a95800",
                      ("#00796e", "#2168c4", "#a75400", "#7850bf",
                       "#d74847", "#09809b", "#b7387d", "#558228")),
}

# Colors in the compact language chart returned by /api/profile, in size order.
CHART_COLORS = ("#65e4c4", "#78baff", "#f4c47c", "#c4a4fd",
                "#fe9283", "#74daef", "#f796c5", "#a3cc78")
ET.register_namespace("", "http://www.w3.org/2000/svg")

QUERY = """
query Profile($owner: String!, $cursor: String) {
  user(login: $owner) {
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    contributionsCollection { totalPullRequestReviewContributions }
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, privacy: PUBLIC) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name isFork stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


def request(url, body=None, *, github=False):
    headers = {"Accept": "application/json", "User-Agent": "Khoa-Profile"}
    if github:
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    if body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def collect():
    stars, sizes = {}, {}
    cursor = None
    while True:
        result = request("https://api.github.com/graphql", {
            "query": QUERY, "variables": {"owner": OWNER, "cursor": cursor}
        }, github=True)
        if result.get("errors"):
            raise ValueError([err["message"] for err in result["errors"]])
        user = result["data"]["user"]
        repos = user["repositories"]
        for repo in repos["nodes"]:
            stars[repo["name"].lower()] = repo["stargazerCount"]
            if not repo["isFork"]:
                for edge in repo["languages"]["edges"]:
                    name = edge["node"]["name"]
                    sizes[name] = sizes.get(name, 0) + edge["size"]
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]

    commits = request(f"https://api.github.com/search/commits?q=author:{OWNER}&per_page=1",
                      github=True)
    if commits.get("incomplete_results") or not commits["total_count"]:
        raise ValueError("Incomplete commit search")
    top = sorted(sizes.items(), key=lambda row: (-row[1], row[0]))[:8]
    return {
        "commits": commits["total_count"],
        "stars": sum(stars.values()),
        "prs": user["pullRequests"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "reviews": user["contributionsCollection"]["totalPullRequestReviewContributions"],
        "followers": user["followers"]["totalCount"],
        "languages": [{"name": name, "size": size} for name, size in top],
    }, stars


def validate(svg, field, expected):
    root = ET.fromstring(svg)
    if root.get("viewBox") != "0 0 440 190" or root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("Unexpected card size or format")
    allowed = {"svg", "g", "path", "title", "desc", "style", "rect", "text", "circle", "mask"}
    for node in root.iter():
        if node.tag.split("}")[-1] not in allowed or any(
            attr.lower().startswith("on") or "href" in attr.lower() for attr in node.attrib
        ):
            raise ValueError("Unexpected SVG element or attribute")
    if re.search(r"@import|url\(\s*[^#]|<!DOCTYPE|<\?", svg, re.I):
        raise ValueError("External SVG resource")
    nodes = root.findall(f'.//*[@data-testid="{field}"]')
    if len(nodes) != expected:
        raise ValueError(f"Missing {field} values")
    return "\n".join(line.rstrip() for line in svg.strip().splitlines()) + "\n"


def align_languages(root, palette):
    """Balance two legend columns across the 390px bar inside the 440px card."""
    namespace = "http://www.w3.org/2000/svg"
    legend = root.find('.//*[@data-testid="lang-items"]')
    colors = dict(zip(CHART_COLORS, palette.colors))
    for node in legend.iter():
        if node.get("fill") in colors:
            node.set("fill", colors[node.get("fill")])
    columns = legend.findall("./{*}g/{*}g")
    if len(columns) != 2:
        raise ValueError("Unexpected language legend")
    labels = []
    for offset, column in zip((0, 210), columns):
        column.set("transform", f"translate({offset}, 0)")
        for node in column.findall('.//*[@data-testid="lang-name"]'):
            name, pct = node.text.strip().rsplit(" ", 1)
            labels.append(f"{name} {pct}")
            node.text = name if len(name) <= 13 else name[:12] + "…"
            part = ET.SubElement(node, f"{{{namespace}}}tspan",
                                 {"x": "180", "text-anchor": "end", "fill": palette.muted})
            part.text = pct
    root.find("{*}title").text = "Languages by code size"
    root.find("{*}desc").text = ", ".join(labels)


def stats_card(svg, palette):
    root = ET.fromstring(svg)
    root.set("viewBox", "-4 -4 448 198")
    root.set("width", "448")
    root.set("height", "198")
    bg = root.find('.//*[@data-testid="card-bg"]')
    bg.attrib.update(fill=palette.background, stroke=palette.border, height="189")
    accent = palette.colors[0]
    style = root.find("{*}style")
    style.text += f"""
    .header {{ font: 700 21px 'Segoe UI', Arial, sans-serif; fill: {palette.title}; }}
    .stat, .lang-name {{ font: 400 16px 'Segoe UI', Arial, sans-serif; fill: {palette.body}; }}
    .stat[data-testid] {{ font-weight: 700; fill: {palette.title}; }}
    .icon, .rank-text {{ fill: {accent}; }}
    .rank-circle, .rank-circle-rim {{ stroke: {accent}; }}
  """
    if root.find('.//*[@data-testid="lang-items"]') is not None:
        align_languages(root, palette)
    else:
        labels = {"Total Stars Earned:": "Stars earned", "Total Commits:": "Commits",
                  "Total PRs:": "Pull requests", "Total Issues:": "Issues opened"}
        for node in root.findall(".//{*}text"):
            if node.text in labels:
                node.text = labels[node.text]
            if node.get("data-testid") in ("stars", "commits", "prs", "issues"):
                node.set("x", "229")
                node.set("text-anchor", "end")
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def text(x, y, value, size, color, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')


def write_card(name, svg):
    ET.fromstring(svg)
    with (PROFILE / f"{name}.svg").open("w", encoding="utf-8", newline="\n") as out:
        out.write(svg)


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


def project_card(title, first, second, stack, icon, stars, palette, accent):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="448" height="174"
     viewBox="-4 -4 448 174" role="img" aria-labelledby="title desc"
     font-family="Segoe UI, Arial, sans-serif">
  <title id="title">{escape(title)}</title>
  <desc id="desc">{escape(first)} {escape(second)} {escape(stack)}. Stars: {stars}</desc>
  <rect x=".5" y=".5" width="439" height="165" rx="14" fill="{palette.background}" stroke="{palette.border}"/>
  <rect x="24" y="19" width="38" height="38" rx="10" fill="{accent}" opacity=".12"/>
  <g stroke-linejoin="round" stroke-linecap="round" fill="none" stroke-width="2">
    <path transform="translate(31 26)" d="{icon}" stroke="{accent}"/>
    <path transform="translate(397 135)" d="M1 13L14 0M3 0H14V11" stroke="{palette.muted}"/>
    <path transform="translate({388 - 10 * len(stars)} 29)" d="M9 1 11.5 6.3 17.5 7 13 11 14.2 17 9 14 3.8 17 5 11 .5 7 6.5 6.3Z"
          stroke="{palette.gold}" stroke-width="1.6" fill="{palette.gold}" fill-opacity=".16"/>
  </g>
  {text(76, 45, title, 21, palette.title, 700)}
  {text(414, 44, stars, 17, palette.body, 600, "end")}
  {text(25, 84, first, 17, palette.body)}
  {text(25, 107, second, 17, palette.body)}
  {text(25, 145, stack, 16, accent, 600)}
</svg>
"""


def render(metrics, stars):
    # Only public aggregates go to the renderer. The GitHub token stays on the runner.
    response = request(RENDERER, metrics)
    activity = validate(response["activity"], "commits", 1)
    languages = validate(response["languages"], "lang-name", len(metrics["languages"]))
    activity_root = ET.fromstring(activity)
    for key in ("stars", "commits", "prs", "issues"):
        node = activity_root.find(f'.//*[@data-testid="{key}"]')
        if node is None or int(node.text.replace(",", "")) != metrics[key]:
            raise ValueError(f"Unexpected value for {key}")
    names = {"robot-dhtd18a2hn-2025": "robot_dhtd18a2hn_2025"}
    for suffix, palette in THEMES.items():
        for name, svg in (("activity", activity), ("languages", languages)):
            write_card(name + suffix, stats_card(svg, palette))
        for index, (slug, *info) in enumerate(PROJECTS):
            count = stars[names.get(slug, slug)]
            svg = project_card(*info, str(count), palette, palette.colors[index])
            write_card(f"work-{slug}{suffix}", svg)


if __name__ == "__main__":
    render(*collect())
