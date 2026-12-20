"""Print just the extraction units for named sections in a current chapter slice."""
import argparse
import json
from pathlib import Path
import re

import kitlib


def selected_units(root, sections):
    state = Path(root, ".book-state")
    base = (state / "extractions").resolve()
    if not base.is_relative_to(state.resolve()):
        raise ValueError("Expected extractions under .book-state")
    cache, result = {}, {}
    chapter = sections[0].split(".")[0]
    if not re.fullmatch(r"[0-9]+", chapter):
        raise ValueError("Expected a numeric chapter or section ID")
    path = state / "plan" / "slices" / f"ch-{chapter}.json"
    if not path.resolve().is_relative_to(state.resolve()):
        raise ValueError("Expected chapter slice under .book-state")
    brief = json.loads(path.read_text(encoding="utf-8"))
    units = brief["units"]
    stale = "Stale chapter evidence. Finish extraction and planning, then run sync_state.py --plan."
    plan, error = kitlib.load_plan(root)
    if error or [c for c in plan["chapters"] if isinstance(c, dict) and
                 str(c.get("id", "")).strip() == chapter] != [brief.get("chapter")]:
        raise ValueError(stale)
    originals = kitlib.walk_sources(root)[0]
    for sid in dict.fromkeys(sections):
        if sid not in units or sid.split(".")[0] != chapter:
            raise ValueError(f"Section {sid} is outside the chapter slice")
        result[sid] = {}
        for row in units[sid]:
            ref = row["ref"]
            rel, nums = kitlib.expand_ref(ref)
            if rel not in cache:
                source = (base / rel).resolve()
                if not source.is_relative_to(base) or source.suffix != ".md":
                    raise ValueError(f"Invalid extraction path for {ref}")
                record = kitlib.parse_extraction(source, rel)
                if record["duplicates"] or record["incomplete"] or record["error"]:
                    raise ValueError(f"Check extraction {rel} before using this slice")
                original = originals.get(record["source"])
                if not original or not record["numbering_ok"] or kitlib.file_sha256(original) != record["sha256"]:
                    raise ValueError(stale)
                cache[rel] = record
            if len(nums) != 1 or nums[0] not in cache[rel]["units"]:
                raise ValueError(f"Missing or invalid slice unit {ref}")
            result[sid][ref] = cache[rel]["units"][nums[0]]["text"]
        if brief.get("evidence", {}).get(sid) != kitlib.evidence_digest(units[sid], cache):
            raise ValueError(stale)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    parser.add_argument("--sections", nargs="+", required=True, help="Exact IDs within one chapter")
    args = parser.parse_args()
    root = kitlib.resolve_root(args.root)
    kitlib.require_book_project(root)
    try:
        result = selected_units(root, args.sections)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
