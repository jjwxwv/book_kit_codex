#!/usr/bin/env python3
"""Compare sources/ with the committed manifest and with the kit's state, and say what to do next.

Usage (project = current directory, or --root <dir>):
  python -X utf8 "<plugin>/scripts/scan_sources.py" --status   # report only
  python -X utf8 "<plugin>/scripts/scan_sources.py" --commit   # also write .book-state/manifest.json

Prints one JSON object the orchestrator routes from, so it never has to read state files itself:
  summary / diff   sources added, changed, removed, renamed (same SHA-256, new path) since the last commit
  unsupported      files under sources/ the kit cannot read (not part of the book)
  unnumbered       sources outside a numbered chapter folder (the architect places them by content)
  office.refresh   .pptx/.docx that need extract_office.py --all first
  state            what sync_state.py --sources will do: path remaps, stale state to delete, renumbering
  extract          sources without a current extraction — the ONLY files an analyst has to read
                   (decided by SHA-256 of the extraction, so an interrupted run resumes without re-reading)
  stamp            extractions waiting for sync_state.py --stamp
  chapters         chapter ids of the plan, in order
  level            at content.level: write_full (chapters without a draft), write_delta (chapters whose
                   inputs changed since the draft was written, with the sections), current
  audit            latest report and its status, the number the next audit gets
  config           effective values of book.config.json
--status never touches sources or content. One exception to "no write": a v11.0 project's drafts are
moved once into the per-level folders (.book-state/drafts/L<level>/), losslessly.
--limit N pages extraction work in source order. Use --limit 0 for counts and --cursor TOKEN
to resume a page. Counts, approval readiness and error checks always cover the entire project.
Exit 1 for blocked commits or invalidated cursors, 2 for invalid usage or a non-book project.
"""
import argparse
import hashlib
from bisect import bisect_right
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitlib  # noqa: E402


def load_manifest(path):
    """{path: {"sha256", "size"}} of the last commit; {} when absent or unreadable."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            files = json.load(f).get("files", {})
    except (OSError, ValueError, AttributeError) as e:
        if os.path.isfile(path):
            print(f"warning: could not read manifest ({e}); treating all as new", file=sys.stderr)
        return {}
    if not isinstance(files, dict):
        return {}
    return {p: m for p, m in files.items() if isinstance(m, dict) and isinstance(m.get("sha256"), str)}


def diff(old, new):
    added, changed, renamed, unchanged = [], [], [], []
    old_by_sha = {}
    for p, meta in old.items():
        old_by_sha.setdefault(meta["sha256"], []).append(p)
    consumed_old = set()
    for p, meta in sorted(new.items()):
        if p in old:
            consumed_old.add(p)
            (unchanged if old[p]["sha256"] == meta["sha256"] else changed).append(p)
        else:
            candidates = [q for q in old_by_sha.get(meta["sha256"], []) if q not in new and q not in consumed_old]
            if candidates:
                consumed_old.add(candidates[0])
                renamed.append({"from": candidates[0], "to": p})
            else:
                added.append(p)
    removed = sorted(p for p in old if p not in consumed_old)
    return {"added": added, "changed": changed, "removed": removed, "renamed": renamed, "unchanged": unchanged}


def change_items(out):
    """One entry per rename even when the manifest and extractions agree."""
    seen = {}
    for label, items in (("manifest", out["diff"]["renamed"]),
                         ("extraction", out.get("state", {}).get("renames", []))):
        for row in items:
            key = (row["from"], row["to"])
            if key in seen:
                seen[key]["origin"] = "both"
            else:
                seen[key] = dict(row, kind="rename", origin=label)
    return (list(seen.values())
            + [{"kind": "removed", "path": path} for path in out["diff"]["removed"]]
            + [{"kind": "stale", "extraction": path} for path in out.get("state", {}).get("stale", [])])


def change_page(out, shas, limit, cursor):
    items = change_items(out)
    payload = json.dumps([shas, items], sort_keys=True)
    revision = "moves-" + hashlib.sha256(payload.encode()).hexdigest()[:24]
    start = 0
    if cursor:
        tag, _, offset = cursor.partition(".")
        if tag != revision or not offset.isascii() or not offset.isdecimal() or len(offset) > 12:
            return None
        start = int(offset)
        if not 0 < start < len(items):
            return None
    batch = items[start:start + limit]
    end = start + len(batch)
    return {"changes": batch, "total": len(items), "next_cursor": f"{revision}.{end}" if end < len(items) else None}


def page_status(out, shas, limit, cursor):
    """Page work, never the evidence used to decide whether the book is ready."""
    paths = sorted(shas)
    revision = hashlib.sha256(json.dumps(shas, sort_keys=True).encode()).hexdigest()[:24]
    start = 0
    if cursor:
        tag, _, offset = cursor.partition(".")
        if tag != revision or not offset.isascii() or not offset.isdecimal() or len(offset) > 12 or not 0 < int(offset) < len(paths):
            return False
        start = int(offset)
    pending = out["extract"]
    # Earlier work can disappear after an extraction. Use source positions, not
    # offsets in the shrinking work list. The final scan always starts at zero.
    if start:
        pending = [item for item in pending if item["path"] >= paths[start]]
    batch = pending[:limit]
    more = len(pending) > len(batch)
    next_cursor = None
    if more and batch:
        next_cursor = f"{revision}.{bisect_right(paths, batch[-1]['path'])}"
    out["page"] = {"total_pending": len(out["extract"]), "returned": len(batch),
                   "more": more, "next_cursor": next_cursor, "source_revision": revision}
    out["extract"] = batch
    # Keep the global counts. Review the complete move/delete list separately.
    changes = change_items(out)
    if changes:
        out["change_review"] = {"total": len(changes), "command": "--status --changes --limit 25"}
    out["page"]["omitted_diff_lists"] = list(out["diff"])
    out["diff"] = {}
    state = out.get("state", {})
    for field in ("renames", "stale"):
        if field in state:
            state[field + "_count"] = len(state.pop(field))
    for key, field in (("office", "refresh"), ("unnumbered", "files")):
        if key in out and len(out[key][field]) > max(1, limit):
            out[key]["count"] = len(out[key][field])
            out[key][field] = out[key][field][:max(1, limit)]
            out[key]["truncated"] = True
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true", help="report only")
    g.add_argument("--read-id", metavar="SOURCE", help="get version tag before a targeted extraction fix")
    g.add_argument("--commit", action="store_true", help="write the manifest")
    ap.add_argument("--root", help="book project root (default: current directory or $BOOK_ROOT)")
    ap.add_argument("--limit", type=int, help="maximum extraction items to return (0 for summary)")
    ap.add_argument("--changes", action="store_true", help="page moves, removals and stale notes separately")
    ap.add_argument("--cursor", help="page.next_cursor from a previous status scan")
    args = ap.parse_args()
    if args.limit is not None and (args.limit < 0 or args.read_id):
        ap.error("--limit requires --status or --commit and a nonnegative integer")
    if args.changes and (not args.status or not args.limit):
        ap.error("--changes requires --status and a positive --limit")
    if args.cursor and (not args.status or not args.limit):
        ap.error("--cursor requires --status and a positive --limit")
    root = kitlib.resolve_root(args.root)
    kitlib.require_book_project(root)
    raw, cfg_error = kitlib.load_config(root)
    if cfg_error and args.commit:
        print(json.dumps({"committed": False, "problems": [kitlib.config_problem(cfg_error)]}, ensure_ascii=False))
        return 1
    migrated = [] if cfg_error else kitlib.migrate_layout(root)

    sources, unsupported = kitlib.walk_sources(root)
    if args.read_id:
        rel = args.read_id.replace(os.sep, "/")
        if rel not in sources:
            ap.error("Unknown source path. Use the exact sources/ path.")
        print(json.dumps({"path": rel, "read_id": kitlib.read_id(rel, kitlib.file_sha256(sources[rel]))}, ensure_ascii=False))
        return 0
    shas = kitlib.source_shas(sources)
    new = {rel: {"sha256": shas[rel], "size": os.path.getsize(full)} for rel, full in sources.items()}
    manifest = os.path.join(root, ".book-state", "manifest.json")
    d = diff(load_manifest(manifest), new)
    out = {"kit": kitlib.KIT_VERSION, "root": root, "sourceCount": len(new),
           "summary": {k: len(v) for k, v in d.items()},
           "diff": {k: v for k, v in d.items() if k != "unchanged"}}
    if not new:
        out["note"] = "no source files found under sources/ — see sources/README.md for the expected layout"
    if unsupported:
        out["unsupported"] = unsupported
    unnumbered = [rel for rel in sorted(sources) if not kitlib.source_chapter(rel)]
    if unnumbered:
        out["unnumbered"] = {"files": unnumbered,
                             "tell_user": "these sources are not in a numbered chapter folder (ch2 …, 2 …) and carry no "
                                          "chapter number of their own: the kit cannot tell which chapter they belong "
                                          "to — the architect places them by content. Move each into its chapter "
                                          "folder (see sources/README.md) to decide it yourself"}
    if args.commit:
        os.makedirs(os.path.dirname(manifest), exist_ok=True)
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump({"committed": datetime.now(timezone.utc).isoformat(timespec="seconds"), "files": new},
                      f, indent=2, ensure_ascii=False)
        out["committed"] = True

    # state: what has to be read, remapped, deleted
    ext_idx = kitlib.extraction_index(root)
    needs = kitlib.extraction_needs(root, sources, shas, ext_idx)
    plan_raw, _ = kitlib.load_plan(root)
    plan, _ = kitlib.normalize_plan(plan_raw) if plan_raw is not None else ({"chapters": [], "omitted": [],
                                                                            "has_omitted": False}, [])
    if needs["refresh"]:
        out["office"] = {"refresh": needs["refresh"],
                         "do": "run extract_office.py --all, then scan again (slide and line counts and recovered content appear)"}
    state = {}
    if needs["renames"]:
        state["renames"] = [{"from": old, "to": new_} for _, old, new_ in needs["renames"]]
        mapping, why_not = kitlib.suggest_renumber(plan, ext_idx, needs["renames"], shas) if plan_raw is not None else ({}, None)
        if mapping:
            state["renumber"] = mapping
        elif why_not:
            state["renumber_skipped"] = why_not
    if needs["stale"]:
        state["stale"] = needs["stale"]
    if state:
        state["do"] = "run sync_state.py --sources"
        out["state"] = state
    if args.changes:
        result = change_page(out, shas, args.limit, args.cursor)
        if result is None:
            print(json.dumps({"problems": [{"code": "scan.cursor", "detail": "Rescan changes from the start."}]}))
            return 1
        print(json.dumps(result, ensure_ascii=False))
        return 0
    out["extract"] = needs["extract"]
    if any(x.get("pages") is None for x in needs["extract"] if x["path"].lower().endswith(".pdf")):
        out["pdf_pages"] = "unknown — pip install pypdf lets the kit check that long PDFs were read to the end"
    if needs["errors"]:
        out["extraction_errors"] = needs["errors"]
    if needs["unstamped"]:
        out["stamp"] = {"count": len(needs["unstamped"]), "do": "run sync_state.py --stamp"}
    replan = kitlib.replan_open(root, ext_idx, plan) if plan_raw is not None else []
    if replan:
        # a source was extracted again and the plan has not answered everything yet (a run that
        # stopped between the stamp and the architect): the architect is due before the next plan check
        out["replan"] = {"extractions": replan,
                         "do": "use book-architect.md (delta) with these entries, then run sync_state.py --plan"}
    if needs["unread_visuals"]:
        out["unread_visuals"] = {"files": needs["unread_visuals"],
                                 "tell_user": "pictures and embedded objects in these files cannot be read; export the "
                                              "file to PDF and put the PDF in sources/ if they carry teaching content"}

    # config, level, audit
    cfg, issues = kitlib.effective_config(raw)
    level = cfg["content"]["level"]
    config = {"level": level, "level_name": kitlib.LEVELS[level]["key"],
              "language": cfg["book"]["language"],
              "recall_questions": cfg["content"]["recall_questions"],
              "palette": cfg["ui"]["palette"],
              "max_parallel_agents": cfg["pipeline"]["max_parallel_agents"],
              "max_source_spot_checks": cfg["audit"]["max_source_spot_checks"]}
    if cfg["pipeline"]["models"]:
        config["models"] = cfg["pipeline"]["models"]
    notes = ([cfg_error] if cfg_error else []) + [i["detail"] for i in issues]
    if notes:
        config["issues"] = notes
    if cfg_error:
        config = {"issues": notes, "blocked": True, "level": None}
    out["config"] = config

    lv = {"config": level, "book": None, "book_exists": False, "write_full": [], "write_delta": {}, "current": []}
    out["plan"] = plan_raw is not None
    out["chapters"] = [ch["id"] for ch in plan["chapters"] if re.fullmatch(r"\d+", ch["id"])]
    if cfg_error:
        lv["config"] = None
    elif plan_raw is not None:
        for cid, w in kitlib.write_plan(root, plan, ext_idx, level).items():
            if w["mode"] == "full":
                lv["write_full"].append(cid)
            elif w["mode"] == "delta":
                lv["write_delta"][cid] = {k: v for k, v in w.items() if k != "mode" and v}
            else:
                lv["current"].append(cid)
        cached = {}
        for other in kitlib.LEVELS:
            if other != level:
                have = [ch["id"] for ch in plan["chapters"]
                        if kitlib.draft_info(kitlib.draft_path(root, ch["id"], other))["exists"]]
                if have:
                    cached[str(other)] = have
        if cached:
            lv["other_levels_cached"] = cached
        outdated = kitlib.style_outdated(root, plan, level)
        if outdated:
            lv["style_outdated"] = {"chapters": outdated,
                                    "tell_user": "content.audience / content.style_notes changed after these chapters "
                                                 "were written; they keep their wording until they are next written — "
                                                 "$book-kit build-book --rewrite applies the new style to the whole book"}
    try:
        with open(os.path.join(root, "book", "index.html"), "r", encoding="utf-8", errors="replace") as f:
            m = re.search(r'<html[^>]*\bdata-level="(\d+)"', f.read(1000))
        lv["book_exists"] = True
        lv["book"] = int(m.group(1)) if m else None
    except OSError:
        pass
    out["level"] = lv

    if args.limit is not None and not page_status(out, shas, args.limit, args.cursor):
        print(json.dumps({"problems": [{"code": "scan.cursor", "detail": "Sources changed or invalid cursor. Rescan from the start."}]}))
        return 1
    if cfg_error:
        out["audit"] = {"review_id": None, "blocked": True}
        print(json.dumps(out, indent=2 if args.limit is None else None, ensure_ascii=False))
        return 0
    audit = kitlib.audit_overview(root, level)
    snapshot = kitlib.audit_snapshot(root, level, shas)
    pending = state or any(needs[k] for k in ("extract", "errors", "unstamped", "refresh"))
    audit["review_id"] = None if pending else kitlib.review_id(root, level, snapshot)
    audit["spot_checks"] = kitlib.spot_budgets(plan, cfg["audit"]["max_source_spot_checks"])
    if audit.get("status") in kitlib.OPEN_AUDIT:
        # what the approval gate will say (sync_state.py --set-audit approved decides; this only shows it)
        _, rep = kitlib.audit_latest(root, level)
        audit["approval"] = {"batches": rep.get("batches", 0), "max_batches": cfg["audit"]["max_fix_batches"]}
        if audit["status"] == "approved":
            audit["approval"]["ids"] = rep.get("approved_ids", [])
        if audit.get("needs_review"):
            audit["approval"]["blocked"] = True
        elif kitlib.batch_limit_reached(rep, cfg):
            audit["approval"].update(blocked=True, reason="audit.batches")
        elif rep.get("snapshot") and rep["snapshot"] == snapshot:
            audit["approval"]["code"] = kitlib.approval_code(rep)
        else:
            audit["approval"]["stale"] = True
    elif audit.get("status") in ("clean", "applied"):
        _, rep = kitlib.audit_latest(root, level)
        audit["stale"] = bool(audit.get("needs_review")) or not rep.get("snapshot") or rep["snapshot"] != snapshot
    out["audit"] = audit
    if migrated:
        out["migrated"] = migrated
    print(json.dumps(out, indent=2 if args.limit is None else None, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
