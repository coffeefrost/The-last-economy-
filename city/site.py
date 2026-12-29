"""Manual export of public copy. Neither the company nor its agents can publish."""

from html import escape
import re

from .core import require, slug, number


def website(city, company, job, order_url=None):
    with city.transaction() as db:
        idea = db.execute("""SELECT ideas.* FROM companies JOIN ideas ON winner=ideas.id
                             WHERE name=?""", (slug(company),)).fetchone()
        require(idea, "Select a product first")
        row = db.execute("""SELECT title,output FROM jobs WHERE company=? AND id=?
                            AND state='accepted'""", (company, number(job, high=2**63-1))).fetchone()
        require(row, "Select an accepted job from this company")
        require(db.execute("SELECT 1 FROM editions WHERE job=?", (job,)).fetchone(),
                "Independent release review required")
    cta = '<span>Preview only · Orders closed</span>'
    if order_url is not None:
        require(re.fullmatch(r"https://buy\.stripe\.com/[A-Za-z0-9_-]{1,200}", order_url),
                "Use a plain hosted Stripe Payment Link without query parameters")
        cta = f'<a href="{escape(order_url)}" rel="noreferrer">Order on Stripe ↗</a>'
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{escape(idea['product'])} · {escape(company)}</title>
<style>
body{{margin:0;background:#f4f1e9;color:#132b25;font:18px/1.5 system-ui;overflow-wrap:anywhere}}
main{{width:min(1080px,90%);margin:5vh auto}}header{{font:bold 16px monospace;letter-spacing:3px;
text-transform:uppercase;padding:18px 0;border-bottom:2px solid}}
article{{display:grid;grid-template-columns:1fr 1fr;gap:6%;align-items:center;margin:10vh 0}}
h1{{font:normal clamp(48px,5vw,88px)/1 Georgia,serif;letter-spacing:-.05em;margin:20px 0}}
aside{{background:#11382e;color:#e0fbe6;padding:7%;border-radius:20px;min-width:0}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.7 monospace}}
a,span{{display:inline-block;padding:12px 22px;background:#d6f96c;border-radius:30px;
color:#163322;font-weight:bold;text-decoration:none;margin-top:16px}}
@media(max-width:780px){{article{{display:block}}aside{{margin-top:36px}}}}
</style><main><header>◈ {escape(company)}</header>
<article><div><b>For {escape(idea['buyer'])}</b>
<h1>{escape(idea['product'])}</h1><p>{escape(idea['offer'])}</p>{cta}</div>
<aside><small>WORK SAMPLE &nbsp; / &nbsp; {escape(row['title'])}</small>
<pre>{escape(row['output'])}</pre></aside></article></main></html>
"""
