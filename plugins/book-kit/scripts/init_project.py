#!/usr/bin/env python3
"""Create missing Book Kit files in a Codex book project, preserving existing instructions."""
import argparse
import json
import os
import shutil
import sys

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAFFOLD = os.path.join(PLUGIN_ROOT, "scaffold")
PLACEHOLDER_TITLE = "ตั้งชื่อหนังสือที่นี่"

DIRS = [
    "sources",
    "book",
    ".book-state",
    ".book-state/extractions",
    ".book-state/plan",
    ".book-state/drafts",
    ".book-state/audits",
]
GITKEEP_DIRS = ["book", ".book-state/extractions", ".book-state/plan",
                ".book-state/drafts", ".book-state/audits"]
SCAFFOLD_FILES = {  # project-relative path -> scaffold-relative path
    "AGENTS.md": "AGENTS.md",
    "book.config.json": "book.config.json",
    "sources/README.md": "sources/README.md",
    ".book-state/README.md": ".book-state/README.md",
}


def set_title(config_path: str, title: str, out: dict) -> None:
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        out["titleKept"] = f"book.config.json unreadable ({e}); title not set"
        return
    book = cfg.setdefault("book", {})
    current = (book.get("title") or "").strip()
    if current and current != PLACEHOLDER_TITLE and "book.config.json" not in out["created"]:
        out["titleKept"] = current
        return
    book["title"] = title
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    out["titleSet"] = title


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="project root (default: current directory or $BOOK_ROOT)")
    ap.add_argument("--agents", action="store_true", help="add project-scoped Codex agent profiles")
    ap.add_argument("--title", help="book title to write into book.config.json (only for a new configuration)")
    args = ap.parse_args()
    root = os.path.abspath(args.root or os.environ.get("BOOK_ROOT") or os.getcwd())
    out = {"root": root, "created": [], "kept": []}

    if root == os.path.abspath(PLUGIN_ROOT) or root.startswith(os.path.abspath(PLUGIN_ROOT) + os.sep):
        out["error"] = "refusing to scaffold inside the plugin directory — cd to your book folder first"
        print(json.dumps(out, indent=2, ensure_ascii=False), file=sys.stderr)
        return 2

    for d in DIRS:
        full = os.path.join(root, d)
        if os.path.isdir(full):
            continue
        os.makedirs(full, exist_ok=True)
        out["created"].append(d + "/")
    for d in GITKEEP_DIRS:
        keep = os.path.join(root, d, ".gitkeep")
        if not os.path.exists(keep) and not os.listdir(os.path.join(root, d)):
            open(keep, "a").close()

    files = SCAFFOLD_FILES.copy()
    if args.agents:
        agents = ".codex/agents"
        os.makedirs(os.path.join(root, agents), exist_ok=True)
        for name in sorted(os.listdir(os.path.join(SCAFFOLD, agents))):
            if name.endswith(".toml"):
                files[f"{agents}/{name}"] = f"{agents}/{name}"
    for rel, src_rel in files.items():
        dst = os.path.join(root, rel)
        if os.path.exists(dst):
            out["kept"].append(rel)
            continue
        src = os.path.join(SCAFFOLD, src_rel)
        if not os.path.isfile(src):
            out.setdefault("warnings", []).append(f"scaffold file missing in plugin: {src_rel}")
            continue
        shutil.copyfile(src, dst)
        out["created"].append(rel)

    if args.title and "book.config.json" in out["created"]:
        set_title(os.path.join(root, "book.config.json"), args.title.strip(), out)

    shell = os.path.join(root, "templates", "chapter-shell.html")
    if os.path.isfile(shell):
        try:
            with open(shell, "r", encoding="utf-8") as f:
                if 'name="book-kit:template" content="11"' not in f.read():  # template contract, see kitlib
                    out["legacyTemplates"] = ("templates/ is a design override made for an older kit; v11 cannot "
                                              "build with it — rename it (e.g. templates-v10/) or delete it, then "
                                              "pick a palette or restyle with $book-kit design")
        except OSError:
            pass
    out["next"] = ("put sources in sources/ (see sources/README.md), set the title and content.level "
                   "(1 = exam review, 2 = study) in book.config.json, then run $book-kit build-book. "
                   "Nothing has to be installed; pip install pypdf is an optional second PDF reader for files whose page count "
                   "the kit cannot read itself (the scan says so)")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
