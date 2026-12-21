"""Render the profile from the SVGs produced by github-readme-stats-action."""
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

PROFILE = Path(__file__).resolve().parent / "profile"
MINT = "#65e4c4"
GOLD = "#f4c47c"
WHITE = "#f2f8ff"
MUTED = "#bbd1df"
PALETTE = (MINT, "#78baff", GOLD, "#c4a4fd", "#fe9283", "#74daef", "#f796c5", "#a3cc78")


def values(card, key):
    svg = ET.parse(PROFILE / f"{card}.svg")
    return ["".join(node.itertext()).strip()
            for node in svg.findall(f'.//*[@data-testid="{key}"]')]


def text(x, y, value, size=14, color=WHITE, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')


def card(name, title, height, body):
    body = body.replace("><", ">\n  <")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="356" height="{height}"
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


def activity():
    body = text(20, 29, "GitHub activity", 17, MINT, 700)
    body += '<path d="M20 43H336 M178 55V168 M20 110H336" stroke="#2a4351"/>'
    metrics = [("commits", "Commits"), ("stars", "Stars earned"),
               ("prs", "Pull requests"), ("issues", "Issues opened")]
    labels = []
    for i, (key, label) in enumerate(metrics):
        (number,) = values("stats", key)
        x, y = 20 + i % 2 * 178, 77 + i // 2 * 63
        body += text(x, y, number, 26, WHITE, 700)
        body += text(x, y + 19, label, 13, MUTED)
        labels.append(f"{label}: {number}")
    card("activity", ", ".join(labels), 184, body)


def languages():
    rows = values("top-langs", "lang-name")
    if not 1 <= len(rows) <= len(PALETTE):
        raise ValueError("Expected one to eight language shares")
    shares = [row.rsplit(maxsplit=1) for row in rows]
    numbers = [float(pct.rstrip("%")) for _, pct in shares]
    total = sum(numbers)
    if not 99.9 <= total <= 100.1:
        raise ValueError(f"Unexpected language total: {total}")
    body = text(20, 29, "Languages by code size", 17, MINT, 700)
    start = 20
    for i, (name, pct) in enumerate(shares):
        color = PALETTE[i]
        width = 316 * numbers[i] / total
        body += f'<rect x="{start:.2f}" y="44" width="{width:.2f}" height="10" fill="{color}"/>'
        start += width
        x, y = 20 + i % 2 * 168, 81 + i // 2 * 27
        body += f'<circle cx="{x+4}" cy="{y-4}" r="4" fill="{color}"/>'
        label = name if len(name) <= 12 else name[:11] + "…"
        body += text(x+15, y, label, 13 if len(label) <= 10 else 11)
        body += text(x+148, y, pct, 12, MUTED, anchor="end")
    card("languages", ", ".join(rows), 184, body)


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


def project(slug, title, first, second, stack):
    stars = values(f"pin-{slug}", "stargazers")
    body = text(19, 31, title, 17, WHITE, 700)
    body += text(19, 59, first, 14, MUTED) + text(19, 79, second, 14, MUTED)
    body += text(19, 110, stack, 13, MINT, 700)
    if stars:
        body += text(336, 30, f"★ {stars[0]}", 14, GOLD, anchor="end")
    card(f"work-{slug}", f"{title} — {first} {second}", 128, body)


if __name__ == "__main__":
    activity()
    languages()
    for project_info in PROJECTS:
        project(*project_info)
