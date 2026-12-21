"""Collect public GitHub data and render cards using my github-readme-stats deployment."""
from html import escape
import json
import os
from pathlib import Path
import re
import urllib.request
from xml.etree import ElementTree as ET

PROFILE = Path(__file__).resolve().parent / "profile"
RENDERER = "https://github-readme-stats-ten-liard-57.vercel.app/api/profile"
OWNER = "TranDangKhoaAutomation"
MINT = "#65e4c4"
GOLD = "#f4c47c"
WHITE = "#f2f8ff"
MUTED = "#bbd1df"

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


def align_languages(svg):
    """Balance two legend columns across the 390px bar inside the 440px card."""
    namespace = "http://www.w3.org/2000/svg"
    ET.register_namespace("", namespace)
    root = ET.fromstring(svg)
    legend = root.find('.//*[@data-testid="lang-items"]')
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
                                 {"x": "180", "text-anchor": "end", "fill": MUTED})
            part.text = pct
    root.find("{*}title").text = "Languages by code size"
    root.find("{*}desc").text = ", ".join(labels)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def text(x, y, value, size=14, color=WHITE, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')


def card(name, title, height, body):
    body = body.replace("><", ">\n  <")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="420" height="{round(height * 420 / 356)}"
     viewBox="0 0 356 {height}" role="img" aria-labelledby="title"
     font-family="Arial, sans-serif">
  <title id="title">{escape(title)}</title>
  <rect x=".5" y=".5" width="355" height="{height-1}" rx="12" fill="#0e2130" stroke="#294452"/>
  {body}
</svg>
"""
    ET.fromstring(svg)
    with (PROFILE / f"{name}.svg").open("w", encoding="utf-8", newline="\n") as out:
        out.write(svg)


PROJECTS = [
    ("agrisort-ai", "AGRISORT-AI", "Embedded control for a produce sorter",
     "with QR codes for traceability.", "Automation  /  UNETI 115"),
    ("motor-control-deck", "Motor Control Deck", "Test up to four motors from a PC over",
     "USB CDC or UART.", "STM32  /  Python"),
    ("robot-dhtd18a2hn-2025", "Robot DHTD18A2HN", "A Bluetooth-controlled robot with a",
     "servo arm for a student robotics event.", "ESP32  /  Robotics"),
    ("codex-plugin-bridge", "Codex Plugin Bridge", "Connect AI assistants to engineering",
     "tools on Windows with scoped access.", "MCP  /  Windows"),
]


def project(slug, title, first, second, stack, stars):
    body = text(19, 31, title, 17, WHITE, 700)
    body += text(19, 59, first, 14, MUTED) + text(19, 79, second, 14, MUTED)
    body += text(19, 110, stack, 13, MINT, 700)
    body += text(336, 30, f"★ {stars}", 14, GOLD, anchor="end")
    card(f"work-{slug}", f"{title} — {first} {second}", 128, body)


def render(metrics, stars):
    # Only public aggregates go to the renderer. The GitHub token stays on the runner.
    response = request(RENDERER, metrics)
    activity = validate(response["activity"], "commits", 1)
    languages = validate(response["languages"], "lang-name", len(metrics["languages"]))
    languages = align_languages(languages)
    for key in ("stars", "commits", "prs", "issues"):
        node = ET.fromstring(activity).find(f'.//*[@data-testid="{key}"]')
        if node is None or int(node.text.replace(",", "")) != metrics[key]:
            raise ValueError(f"Unexpected value for {key}")
    names = {"robot-dhtd18a2hn-2025": "robot_dhtd18a2hn_2025"}
    for info in PROJECTS:
        project(*info, stars[names.get(info[0], info[0])])
    for name, svg in (("activity", activity), ("languages", languages)):
        with (PROFILE / f"{name}.svg").open("w", encoding="utf-8", newline="\n") as out:
            out.write(svg)


if __name__ == "__main__":
    render(*collect())
