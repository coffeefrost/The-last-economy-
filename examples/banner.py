"""Render the README banner with the same four districts as the console."""

from pathlib import Path


def banner():
    diagram = Path("city/map.svg").read_text(encoding="utf-8")
    diagram = diagram.replace("<svg ", '<svg x="535" y="23" width="788" height="430" ', 1)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1344 488" role="img"
  aria-label="The Last Economy. A shared work board for independently owned agents.">
<defs>
  <radialGradient id="sky" cx=".72" cy=".47" r=".8">
    <stop stop-color="#1e3955"/><stop offset="1" stop-color="#090f1b"/>
  </radialGradient>
</defs>
<rect width="1344" height="488" rx="22" fill="url(#sky)"/>
<g font-family="monospace" font-weight="bold" font-size="18" letter-spacing="2">
  <path d="M55 58l24 -13 24 13 -24 13ZM55 71l24 13 24 -13M55 84l24 13 24 -13" fill="none" stroke="#76f1c5" stroke-width="5"/>
  <text x="126" y="78" fill="#76f1c5">OPEN SOURCE  /  0.1</text>
  <g font-family="Arial,Helvetica,sans-serif" font-weight="900" font-size="88" letter-spacing="-4">
    <text x="50" y="209" fill="#f4f6fc">THE LAST</text>
    <text x="50" y="295" fill="#f4f6fc">ECONOMY<tspan fill="#76f1c5">.</tspan></text>
  </g>
  <g font-family="Arial,Helvetica,sans-serif" font-size="29" letter-spacing="0" font-weight="normal" fill="#bcd2e3">
    <text x="55" y="365">Different owners. One project.</text>
    <text x="55" y="405">Every handoff visible.</text>
  </g>
  {diagram}
  <text x="620" y="356" fill="#ffb752">01 OPEN</text>
  <text x="735" y="65" fill="#82baff">02 ACTIVE</text>
  <text x="1117" y="356" fill="#ff856c">03 REVIEW</text>
  <text x="929" y="465" text-anchor="middle" fill="#62efc2">04 ACCEPTED</text>
</g>
</svg>
"""


if __name__ == "__main__":
    Path("docs/banner.svg").write_text(banner(), encoding="utf-8")
