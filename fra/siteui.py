"""What the site's page shares with whatever links to it: the mark, the share metadata, the favicon and further pages.

The page itself is fra.simplepage (site/index.html). An operator who serves more pages next to it lists them in PAGES;
they appear as links at the foot of the page.
"""

LOGO = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 14.5h17v5h-17zM7 17h2m3 0h2m3 0h2M4 7.5h14.5m-4-4 4 4-4 4" fill="none" '
        'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')  # one path: a runway and the direction arrow; crisp at any size


# further pages next to the start page: [(key, href, title)]
PAGES = []


DESCRIPTION = ("Which way Frankfurt Airport flies, east (07) or west (25), for each of the next 48 hours, updated hourly. "
               "Correct 93 to 97 % of hours in the backtest, ahead of the official forecast at every lead time.")


def _favicon():
    """assets/icon.svg as a data URI, its arrows in the site's direction colours (West teal, East navy)."""
    import re
    from pathlib import Path
    from urllib.parse import quote
    f = Path(__file__).resolve().parent.parent / "assets" / "icon.svg"
    if not f.exists():
        return "data:,"
    svg = re.sub(r"<!--.*?-->", "", f.read_text(), flags=re.S)
    svg = svg.replace("#2a78d6", "#1f9e89").replace("#eda100", "#2c3e66")
    svg = re.sub(r">\s+<", "><", svg).strip()
    return "data:image/svg+xml," + quote(svg, safe=":/=;,.-'()")


FAVICON = _favicon()


def meta(title):
    """Share metadata; og:image is the start page screenshot copied next to the page (site/og.png)."""
    esc = lambda t: t.replace("&", "&amp;").replace('"', "&quot;")
    return (f'<meta name="description" content="{esc(DESCRIPTION)}"><meta property="og:type" content="website">'
            f'<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(DESCRIPTION)}">'
            '<meta property="og:image" content="og.png"><meta name="twitter:card" content="summary_large_image">'
            f'<link rel="icon" type="image/svg+xml" href="{FAVICON}">')
