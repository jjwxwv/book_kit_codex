import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def run(*args, cwd=None, env=None, ok=True):
    r = subprocess.run(args, cwd=cwd, env=env, capture_output=True, encoding="utf-8")
    if ok and r.returncode:
        raise RuntimeError((args, r.stdout, r.stderr))
    return r.stdout


def hashes(base):
    return {
        p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in base.rglob("*")
        if p.is_file()
    }


def test():
    out = {"installed": []}
    with tempfile.TemporaryDirectory(dir=".test-output") as tmp:
        base = Path(tmp).resolve()
        home = base / "home"
        home.mkdir()
        env = dict(os.environ, CODEX_HOME=str(home))
        market = base / "market"
        demo = base / "demo"
        python = [sys.executable, "-B", "-X", "utf8"]
        for version in ("1.4.0", "1.5.0"):
            with zipfile.ZipFile(f"book-kit-codex-{version}.zip") as z:
                z.extractall(market)
            if version == "1.4.0":
                run("codex", "plugin", "marketplace", "add", ".", cwd=market, env=env)
            run("codex", "plugin", "add", "book-kit@jjwxwv-books", cwd=market, env=env)
            listing = json.loads(
                run(
                    "codex",
                    "plugin",
                    "list",
                    "--marketplace",
                    "jjwxwv-books",
                    "--json",
                    cwd=market,
                    env=env,
                )
            )
            installed = next(x for x in listing["installed"] if x["name"] == "book-kit")
            assert installed["version"] == version and installed["enabled"]
            out["installed"].append(installed["version"])
            plugin = home / "plugins/cache/jjwxwv-books/book-kit" / version
            assert hashes(plugin) == hashes(market / "plugins/book-kit")
            out["installed_identical"] = True

            def kit(script, *args, ok=True):
                return json.loads(
                    run(
                        *python,
                        str(plugin / "scripts" / (script + ".py")),
                        "--root",
                        str(demo),
                        *args,
                        ok=ok,
                    )
                )

            if version == "1.4.0":
                run(
                    *python,
                    "tests/make_fixture.py",
                    str(demo),
                    "--level",
                    "2",
                    "--build",
                    cwd=market,
                )
                assert kit("validate_book")["status"] == "PASS"
                protected = lambda: {
                    k: v
                    for k, v in hashes(demo).items()
                    if k.startswith("sources/")
                    or (k.startswith(".book-state/drafts/") and k.endswith(".html"))
                }
                original = protected()
                ledger = demo / ".book-state/drafts/L2/inputs.json"
                prior = json.loads(ledger.read_text(encoding="utf-8"))
            else:
                before = kit("validate_book", ok=False)
                out["before_rebuild"] = [p["code"] for p in before["problems"]]
                assert "book.unverified" in out["before_rebuild"]
                assert not kit("scan_sources", "--status")["audit"]["review_id"]
                out["rewrite_queue"] = kit("sync_state", "--plan")["write"]
                assert not out["rewrite_queue"]
                kit("build_book")
                out["after_rebuild"] = kit("validate_book")["status"]
                assert out["after_rebuild"] == "PASS" and protected() == original
                out["unchanged_sources_and_drafts"] = len(original)
                current = json.loads(ledger.read_text(encoding="utf-8"))
                out["ledger_changes"] = sorted(
                    k for k in current.keys() | prior.keys() if prior.get(k) != current.get(k)
                )
                assert kit("scan_sources", "--status")["audit"]["review_id"]
                out["thai_workflow"] = run(*python, "tests/check_thai.py", cwd=market).splitlines()
    return out


if __name__ == "__main__":
    print(json.dumps(test(), indent=2, ensure_ascii=False))
