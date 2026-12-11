"""Guard the served page."""

from __future__ import annotations

from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def test_page_defines_the_controls_the_script_uses() -> None:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for element in (
        'id="stage"', 'id="fixtureSel"', 'id="addShelf"', 'id="autofill"',
        'id="approve"', 'id="brandSel"', 'id="list"', 'id="q"',
    ):
        assert element in html, element
    assert "<script" in html
