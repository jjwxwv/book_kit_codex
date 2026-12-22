#!/usr/bin/env python3
"""Compare sources/ with the committed manifest and with the kit's state, and say what to do next.

Usage (project = current directory, or --root <dir>):
  python -X utf8 "<kit>/scripts/scan_sources.py" --status   # report only
  python -X utf8 "<kit>/scripts/scan_sources.py" --commit   # also write .book-state/manifest.json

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
  audit_snapshot   copy to every audit part before reading this edition
  audit            latest report and its status, the number the next audit gets
  config           effective values of book.config.json
--status never touches sources or content. One exception to "no write": a v11.0 project's drafts are
moved once into the per-level folders (.book-state/drafts/L<level>/), losslessly.
Exit 0 always (informational); 2 when the directory is not a book project.
"""
import argparse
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true", help="report only")
    g.add_argument("--commit", action="store_true", help="write the manifest")
    ap.add_argument("--root", help="book project root (default: current directory or $BOOK_ROOT)")
    ap.add_argument("--audit-chapters", nargs="+", metavar="ID", help="scope the spot-check budget to these chapters")
    ap.add_argument("--no-migrate", action="store_true", help="leave legacy drafts in place during an audit")
    args = ap.parse_args()
    root = kitlib.resolve_root(args.root)
    kitlib.require_book_project(root)
    migrated = [] if args.no_migrate else kitlib.migrate_layout(root)

    sources, unsupported = kitlib.walk_sources(root)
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
    conflicts = {rel: issue for rel in sorted(sources) if (issue := kitlib.lesson_path(rel)[1])}
    if conflicts:
        out["numbering_conflicts"] = conflicts
    if unnumbered:
        out["unnumbered"] = {"files": unnumbered,
                             "tell_user": "these sources have no numbered chapter, unit or section in their "
                                          "path: the kit cannot tell which chapter they belong "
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
    plan_raw, plan_error = kitlib.load_plan(root)
    if plan_error and os.path.exists(kitlib.plan_path(root)):
        out["plan_error"] = plan_error
    plan, shape = kitlib.normalize_plan(plan_raw) if plan_raw is not None else ({"chapters": [], "omitted": [],
                                                                            "has_omitted": False}, [])
    if plan_raw is not None:
        legacy, goal_errors = kitlib.goal_requirements(root, plan_raw, plan)
        if legacy:
            out["unclassified_sections"] = legacy
        shape.extend(goal_errors)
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
                         "do": "delegate book_architect (delta) with these entries, then run sync_state.py --plan"}
    if needs["unread_visuals"]:
        out["unread_visuals"] = {"files": needs["unread_visuals"],
                                 "tell_user": "pictures and embedded objects in these files cannot be read; export the "
                                              "file to PDF and put the PDF in sources/ if they carry teaching content"}

    # config, level, audit
    raw, cfg_error = kitlib.load_config(root)
    cfg, issues = kitlib.effective_config(raw)
    level = cfg["content"]["level"]
    config = {"level": level, "level_name": kitlib.LEVELS[level]["key"],
              "reader_goal": kitlib.LEVELS[level]["goal"],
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
    out["config"] = config

    lv = {"config": level, "book": None, "book_exists": False, "write_full": [], "write_delta": {}, "current": []}
    out["plan"] = plan_raw is not None
    out["chapters"] = [ch["id"] for ch in plan["chapters"] if re.fullmatch(r"\d+", ch["id"])]
    if plan_raw is not None:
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
                                                 "$book-kit build --rewrite applies the new style to the whole book"}
    try:
        with open(os.path.join(root, "book", "index.html"), "r", encoding="utf-8", errors="replace") as f:
            m = re.search(r'<html[^>]*\bdata-level="(\d+)"', f.read(1000))
        lv["book_exists"] = True
        lv["book"] = int(m.group(1)) if m else None
    except OSError:
        pass
    out["level"] = lv
    published = None
    if lv["book_exists"]:
        try:
            data = kitlib.book_metadata(os.path.join(root, "book"))
            published = kitlib.published_hashes(root)
            pages, assets = data.get("pageHashes"), data.get("assetHashes")
            if (data.get("renderSignature") != kitlib.render_signature(cfg, kitlib.resolve_templates(root))
                    or (data.get("pages"), data.get("sections")) != kitlib.navigation(plan)):
                out["render"] = {"required": True, "reason": "Settings, templates or navigation changed. Rebuild the HTML."}
            elif (not isinstance(pages, dict) or set(pages) != {"index.html", *(ch["page"] for ch in plan["chapters"])}
                  or not isinstance(assets, dict) or not {"assets/style.css", "assets/theme.css", "assets/app.js"} <= assets.keys()):
                out["render"] = {"required": True, "reason": "Incomplete output manifest. Rebuild the HTML."}
            else:
                damaged = sorted(name for manifest in (pages, assets) for name, sha in manifest.items()
                                 if name not in published or published[name] != sha)
                if damaged:
                    out["render"] = {"required": True, "reason": "Missing or changed output. Rebuild the HTML.",
                                     "files": damaged}
        except (OSError, ValueError, KeyError, TypeError):
            out["render"] = {"required": True, "reason": "Missing or invalid book metadata."}
    elif plan_raw is not None:
        out["render"] = {"required": True, "reason": "Missing book/index.html. Build the HTML.", "files": ["index.html"]}
    if plan_raw is not None:
        changed = [ch["id"] for ch in kitlib.edited_drafts(root, level, for_scan=True)]
        if changed:
            render = out.setdefault("render", {"required": True, "reason": "Drafts differ from published pages."})
            render["review_chapters"] = changed
    audit = kitlib.audit_overview(root, level)
    pending = kitlib.pending_review(kitlib.publication(root), level)
    if pending:
        audit["review_chapters"] = [cid for cid in out["chapters"] if cid in pending]
    blocked = cfg_error or next((i["detail"] for i in issues if i["fatal"]), None) or plan_error
    if shape:
        out["plan_error"] = shape[0]["detail"]
        blocked = blocked or out["plan_error"]
    if not blocked:
        try:
            out["audit_snapshot"] = kitlib.audit_snapshot(root, level, published=published)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            blocked = str(exc)
    if audit.get("latest"):
        _, previous = kitlib.audit_latest(root, level)
        if blocked or (previous and previous.get("snapshot") != out.get("audit_snapshot")):
            audit["previous_status"] = audit.get("status")
            audit["stale"] = True
            if audit.get("status") in ("clean", "applied"):
                audit["status"] = "stale"
    if blocked and (audit.get("latest") or cfg_error or not plan_error or out.get("plan_error")):
        audit["snapshot_error"] = blocked
    if needs["errors"]:
        audit["incomplete_sources"] = needs["errors"]
        if audit.get("status") in ("clean", "applied"):
            audit["previous_status"] = audit["status"]
            audit["status"] = "incomplete"
    folder = kitlib.audits_dir(root)
    if os.path.isdir(folder):
        pending = sorted(name for name in os.listdir(folder) if re.fullmatch(r"audit-\d+\.part-[\w.-]+\.json", name))
        if pending:
            audit["pending_parts"] = pending
    scope = out["chapters"]
    if args.audit_chapters:
        requested = set(args.audit_chapters)
        if not requested.issubset(scope):
            ap.error("Unknown chapter in --audit-chapters")
        scope = [cid for cid in scope if cid in requested]
    audit["spot_checks"] = kitlib.audit_budgets(scope, cfg["audit"]["max_source_spot_checks"])
    if audit.get("status") in kitlib.OPEN_AUDIT:
        number, report = kitlib.audit_latest(root, level)
        batches = report.get("batches", 0)
        audit["approval"] = {"batches": batches, "max_batches": cfg["audit"]["max_fix_batches"]}
        if (report["status"] == "pending_approval" and not audit.get("stale") and not needs["errors"]
                and batches < cfg["audit"]["max_fix_batches"]):
            audit["approval"]["reference"] = kitlib.approval_ref(number, report)
        if report["status"] == "approved":
            audit["approval"]["scope"] = report.get("approved_ids", [])
    out["audit"] = audit
    if migrated:
        out["migrated"] = migrated
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
