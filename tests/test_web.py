"""Guard the static page against id drift."""

from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def test_every_id_used_by_app_js_exists_in_html() -> None:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    script = (WEB / "app.js").read_text(encoding="utf-8")
    used = set(re.findall(r'el\("([^"]+)"\)', script))
    defined = set(re.findall(r'id="([^"]+)"', html))
    assert used, "no el() lookups found; regex or file changed"
    assert used <= defined, f"ids missing from index.html: {sorted(used - defined)}"
