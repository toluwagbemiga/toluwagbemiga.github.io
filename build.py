"""Builds index.html (and the CV PDF) from data/profile.json.

Run:  python build.py            # rebuild index.html
      python build.py --pdf      # also re-print assets/Tolulope_Gbenga_CV.pdf from cv.html
      python build.py --og       # also re-render assets/og-image.png from og-image.html

Every fact on the site comes from data/profile.json. Edit that file, rebuild, commit.
"""
import argparse
import json
import re
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).parent
SITE = "https://toluwagbemiga.github.io"
CV_FILE = "Tolulope_Gbenga_CV.pdf"

# Which projects lead the grid, and how they're grouped.
FEATURED = {
    "Campaign website: custom WordPress child theme",
    "Fort Kovant Legal Practitioners website",
    "Atlas Meridian Homes website",
}
TAG_RULES = [
    ("AI & ML", r"\b(ai|llm|qwen|fraud|machine learning|memory agent)\b"),
    ("Mobile & fintech", r"\b(android|kotlin|compose|pos|banking|payments?|afripay|bivio)\b"),
    ("Web3", r"\b(web3|solidity|crypto|on-chain|paycircle|blockchain)\b"),
    ("Platforms & APIs", r"\b(saas|microservice|api|marketplace|platform|shortener|email marketing|school)\b"),
    ("Client sites", r"\b(website|wordpress|foundation|directory|legal|consult)\b"),
]


def tags_for(project: dict) -> list[str]:
    """Tags set in profile.json win; otherwise guess them from the project's text."""
    if project.get("tags"):
        return list(project["tags"])
    text = f"{project['name']} {project.get('description', '')} {' '.join(project.get('highlights', []))}".lower()
    found = [tag for tag, pattern in TAG_RULES if re.search(pattern, text)]
    return found or ["Platforms & APIs"]


def split_certification(text: str) -> dict:
    """"Name — Issuer, Date" -> parts, and flag ones that aren't earned yet."""
    name, _, meta = text.partition("—")
    scheduled = "scheduled" in text.lower()
    meta = re.sub(r"\(exam scheduled[^)]*\)", "", meta, flags=re.I).strip(" ,")
    return {"name": name.strip(), "meta": meta, "scheduled": scheduled}


def short_description(text: str, limit: int = 160) -> str:
    """Meta description: whole words only, so search results never end mid-word."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"



def build(profile: dict) -> str:
    env = Environment(loader=FileSystemLoader(ROOT / "_templates"), autoescape=select_autoescape(["html"]), trim_blocks=True, lstrip_blocks=True)
    # keep the strongest few bullets per role: the CV carries the full list
    experience = [{**e, "highlights": e["highlights"][:4]} for e in profile["experience"] if e.get("highlights")]
    # featured first, then the order profile.json lists them in (sorted() is stable)
    projects = sorted(
        ({**p, "tags": tags_for(p), "featured": p["name"] in FEATURED} for p in profile["public_projects"]),
        key=lambda p: not p["featured"],
    )
    tags = ["All"] + list(dict.fromkeys(t for p in projects for t in p["tags"]))
    summary = profile["summary"]
    sentences = re.split(r"(?<=\.)\s+", summary)
    about = [" ".join(sentences[:2]), " ".join(sentences[2:])] if len(sentences) > 2 else [summary]
    json_ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Person",
            "name": profile["name"],
            "jobTitle": profile["headline"],
            "email": f"mailto:{profile['contact']['email']}",
            "url": SITE,
            "address": {"@type": "PostalAddress", "addressLocality": profile["contact"]["location"]},
            "sameAs": [profile["contact"]["linkedin"], profile["contact"]["github"]],
            "knowsAbout": [i for g in profile["skills"] for i in g["items"]][:25],
        },
        indent=1,
    )
    return env.get_template("index.html.j2").render(
        p=profile,
        site=SITE,
        cv_file=CV_FILE,
        year=date.today().year,
        intro=sentences[0] if sentences else summary,
        meta_description=short_description(summary),
        about=[a for a in about if a],
        experience_summary=profile["experience_summary"],
        focus=profile["focus"],
        core_stack=profile["core_stack"],
        stats=[
            {"value": str(profile["web_since"]), "label": "Building client websites since"},
            {"value": str(sum(1 for p in profile["public_projects"] if p.get("wordpress_site"))), "label": "Live WordPress sites I built"},
            {"value": str(len(profile["public_projects"])), "label": "Projects on this page"},
        ],
        experience=experience,
        projects=projects,
        tags=tags,
        certifications=[split_certification(c) for c in profile["certifications"]],
        open_roles=", ".join(profile["open_to"]["roles"][:4]),
        json_ld=json_ld,
    )


def _chromium(p):
    """The job-bot's Edge fallback helper on the Windows machine, plain Chromium anywhere else."""
    import sys

    helper = Path(r"D:\development\job-bot\backend")
    if helper.exists():
        sys.path.insert(0, str(helper))
        from app.browser import launch

        return launch(p)
    return p.chromium.launch()


def print_cv() -> None:
    """cv.html -> assets/<CV_FILE>. Playwright (Chromium) if it runs here, WeasyPrint otherwise."""
    out = ROOT / "assets" / CV_FILE
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = _chromium(p)
            page = browser.new_page()
            page.goto((ROOT / "cv.html").as_uri(), wait_until="networkidle")
            page.pdf(path=str(out), format="A4", print_background=True)
            browser.close()
    except Exception as err:  # no browser installed, or Playwright missing
        print(f"Playwright unavailable ({type(err).__name__}); printing with WeasyPrint")
        from weasyprint import HTML

        HTML(filename=str(ROOT / "cv.html")).write_pdf(str(out))


def render_og_image() -> None:
    """og-image.html -> assets/og-image.png at 1200x630 (WeasyPrint + pdftoppm from poppler)."""
    import subprocess
    import tempfile

    from weasyprint import CSS, HTML

    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "og.pdf"
        HTML(filename=str(ROOT / "og-image.html")).write_pdf(str(pdf), stylesheets=[CSS(string="@page { size: 1200px 630px; margin: 0 }")])
        # 72 dpi makes one CSS pixel (0.75pt) come out at 0.75 px, so scale to 96 dpi for 1200x630
        subprocess.run(["pdftoppm", "-png", "-r", "96", "-singlefile", str(pdf), str(ROOT / "assets" / "og-image")], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", action="store_true", help="also re-print the CV PDF")
    parser.add_argument("--og", action="store_true", help="also re-render the social preview image")
    args = parser.parse_args()
    profile = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    (ROOT / "index.html").write_text(build(profile), encoding="utf-8")
    print("wrote index.html")
    if args.pdf:
        print_cv()
        print("wrote assets/" + CV_FILE)
    if args.og:
        render_og_image()
        print("wrote assets/og-image.png")
