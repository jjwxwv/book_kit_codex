#!/usr/bin/env python3
"""Create a Book Kit project. Existing user files and Codex preferences are preserved."""
import argparse
import json
from pathlib import Path
import sys

import kitlib

KIT = Path(__file__).resolve().parents[1]
SCAFFOLD = KIT / "scaffold"


def initialize(root, title, level):
    if root == KIT or KIT in root.parents:
        raise ValueError("Choose a book folder outside the installed skill")
    result = {"kit": kitlib.KIT_VERSION, "root": str(root), "created": [], "kept": []}
    for name in ("sources", "book", ".book-state/extractions", ".book-state/plan",
                 ".book-state/drafts", ".book-state/audits", ".codex/agents"):
        folder = root / name
        if not folder.resolve().is_relative_to(root):
            raise ValueError(f"Folder outside project: {name}")
        if not folder.is_dir():
            folder.mkdir(parents=True, exist_ok=True)
            result["created"].append(name + "/")
    policy = kitlib.legacy_goals_path(root)
    if not policy.exists():
        existing, _ = kitlib.load_plan(root)
        if existing is not None or not Path(kitlib.plan_path(root)).exists():
            existing = existing if existing is not None else {"chapters": []}
            plan, shape = kitlib.normalize_plan(existing)
            legacy, issues = kitlib.goal_requirements(root, existing, plan)
            if not shape and not issues:
                with policy.open("x", encoding="utf-8") as handle:
                    json.dump(legacy, handle, indent=1)
                    handle.write("\n")
                result["created"].append(policy.relative_to(root).as_posix())
    for source in sorted(SCAFFOLD.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(SCAFFOLD)
        dest = root / rel
        if dest.exists():
            result["kept"].append(rel.as_posix())
            if dest.suffix == ".toml" and dest.read_bytes() != source.read_bytes():
                result.setdefault("custom_agents_kept", []).append(rel.as_posix())
            continue
        data = source.read_bytes()
        if rel.name == "book.config.json":
            config = json.loads(data)
            if title:
                config["book"]["title"] = title
            if level:
                config["content"]["level"] = level
            data = (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode()
        with dest.open("xb") as handle:
            handle.write(data)
        result["created"].append(rel.as_posix())
    shell = root / "templates/chapter-shell.html"
    if shell.is_file() and f'name="book-kit:template" content="{kitlib.TEMPLATE_CONTRACT}"' not in shell.read_text("utf8"):
        result["legacyTemplates"] = "Review incompatible project template override before building."
    result["next"] = "Check book.config.json, put course files in sources/ and use $book-kit build."
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    parser.add_argument("--title", default="", help="title for a new config")
    parser.add_argument("--level", type=int, choices=(1, 2), help="summary level for a new config")
    args = parser.parse_args()
    root = Path(kitlib.resolve_root(args.root)).resolve()
    try:
        result = initialize(root, args.title.strip(), args.level)
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
