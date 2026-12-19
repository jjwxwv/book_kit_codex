"""Check the release unpacked under .test-output/release150, using python-pptx and Playwright."""

import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(".test-output/release150").resolve()
sys.path.insert(0, str(root / "tests"))
import make_fixture as fx
import probe_140 as probe


def check():
    assert Path(fx.REPO).resolve() == root
    with zipfile.ZipFile("book-kit-codex-1.5.0.zip") as z:
        assert all(
            (root / k).read_bytes() == z.read(k) == Path(k).read_bytes() for k in z.namelist()
        )
    with tempfile.TemporaryDirectory(prefix="review140-v150-") as tmp:
        base = Path(tmp)
        data = probe.chart(base / "chart")
        assert data["value_in_markdown"] == [True, True] and data["read_ranges"] == ["s.1-2"]
        assert data["last_lines"][2].endswith("D1=100, D2=[blank], D3=300")
        audit = probe.recheck(base / "audit")
        assert audit["stale_after"] and not audit["scope_verified"] and "ch-4" not in audit["parts"]
        project = probe.project(base / "display", 1)
        fx.set_config(str(project), palette="ocean", raw={"content": {"recall_questions": False}})
        assert not probe.scan(project)["audit"]["review_id"]
        probe.call(project, "build_book")
        assert probe.call(project, "validate_book")["status"] == "PASS"
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path=os.environ["BOOKKIT_BROWSER"])
            results = []
            errors = []
            for width, scheme in ((390, "dark"), (1280, "light")):
                pg = br.new_page(
                    offline=True, viewport={"width": width, "height": 820}, color_scheme=scheme
                )
                pg.on("pageerror", lambda err: errors.append(str(err)))
                for f in sorted((root / "preview").glob("level-*/*.html")):
                    pg.goto(f.as_uri())
                    pg.evaluate("document.fonts.ready")
                    assert pg.locator("#toc a").count() and pg.locator("#progress").count()
                    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert pg.evaluate("window.BOOK.kit") == "1.5.0"
                    results.append((width, scheme, f.relative_to(root).as_posix()))
                pg.close()
            assert len(results) == 20 and not errors
            pg = br.new_page(offline=True)
            pg.goto((project / "book/ch-1.html").as_uri())
            assert (
                pg.locator(".callout.recall").count() == 1
                and not pg.locator(".callout.recall").is_visible()
            )
            palette = pg.locator("html").get_attribute("data-palette")
            assert palette == "ocean"
            draft = project / ".book-state/drafts/L1/ch-3.html"
            svg = '<svg viewBox="0 0 100 100" role="img" aria-label="circle"><defs><circle id="dot" cx="50" cy="50" r="8"/></defs><use href="#dot"/></svg>'
            content, n = re.subn(
                r"<svg\b[^>]*>.*?</svg>", svg, draft.read_text(encoding="utf-8"), flags=re.DOTALL
            )
            assert n == 1
            probe.write(draft, content)
            probe.call(project, "build_book")
            pg.goto((project / "book/ch-3.html").as_uri())
            geom = pg.locator('figure[data-supplement="S-3.3-a"] svg').evaluate(
                "el=>[el.getBBox().width,el.getBBox().height]"
            )
            assert geom == [16, 16]
            version = br.version
            br.close()
        return dict(
            chart=data,
            recheck=audit,
            browser=version,
            offline_pages=len(results),
            errors=errors,
            palette=palette,
            recall_visible=False,
            svg_use_bounds=geom,
        )


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, ensure_ascii=False))

