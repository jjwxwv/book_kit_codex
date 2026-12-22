# .book-state/ — working state (generated; do not edit by hand)

| Path | What | Written by |
|---|---|---|
| `plan/legacy-goals.json` | Existing section IDs still awaiting classification. New sections must specify their learning goals. | Project initialization and plan sync |
| `manifest.json` | committed SHA-256 of every source | `scan_sources.py --commit` |
| `publication.json` | Stable reading-progress key, draft hashes at publication and chapters awaiting inspection for each level. Keep this file when moving the book. | `build_book.py` and `sync_state.py --merge-audit` |
| `validate-report.json` | Structural checks and warnings. See `stats.learning_goals` for Level 2 targets and `stats.unclassified_sections` for older material to assess. | `validate_book.py` |
| `extracted-office/` | pptx/docx → markdown cache, and wrapped copies of text sources with over-long lines (keyed by SHA and extractor version) | `extract_office.py` |
| `extractions/<ch>/*.md` | per-source semantic extraction — the ground truth for all downstream agents, independent of the summary level. Fresh notes carry the scan’s `read_id`. Stamping requires an exact match with the current source. Frontmatter (`sha256`, `units`, `pages`/`slides`/`lines`, `extractor`) is stamped by `sync_state.py --stamp` | source-analyst (+ stamp) |
| `unit-sources.json` | for every unit that locates one run of lines or slides: a hash of the part of the file it was read from, and of what the unit says — how the kit proves, after a source edit, which units are untouched (no re-read, no rewrite) | `sync_state.py --stamp` / `--plan` |
| `plan/book-plan.json` | hierarchy, order, what each section `covers` and `merged`, what is `omitted` and why, supplements, id history — one plan for every level | book-architect |
| `plan/reextracted.json` | exists only while a re-extraction left something to decide: for each source that was extracted again, the units that are new, replaced in place or gone, and sections that lost every unit. The unit numbers in the plan were already re-pointed by the script; the entry disappears when the plan accounts for everything | `sync_state.py --stamp` / `--plan` |
| `plan/coverage.json` | every extraction unit → represented / merged / omitted_justified / administrative, **generated from the plan** | `sync_state.py --plan`, `validate_book.py` |
| `plan/slices/ch-<id>.json` | the chapter's `reader_goal`, plan entry, units, extraction files and writing assignment. Use `read_units.py --sections` with exact IDs for scoped evidence | `sync_state.py --plan`, `build_book.py` |
| `drafts/L<level>/ch-<id>.html` | content fragments per chapter, one store per summary level; the first line stamps chapter, level and revision | chapter-writer |
| `drafts/removed/L<level>/ch-<id>.html` | drafts of chapters that left the plan — kept for you, never read by the kit; delete when not needed | `sync_state.py --plan` |
| `drafts/L<level>/inputs.json` | what each draft was written from (fingerprints per section), and what each writer was last handed (`briefed`) — how a stale draft is found | `sync_state.py --plan`, `build_book.py` |
| `audits/audit-<n>.json` | audit report; `status`: pending_approval → approved/declined → applied (or clean; `superseded` once a later report has taken over its open findings). `audit-<n>.part-*.json` exist only while an audit or a recheck runs. A report is about the edition of one level (`level`); each level has its own line of reports | book-auditor parts, merged by `sync_state.py --merge-audit`; status changes by `--set-audit` |
| `audits/decision.json` | one-use decision for the batch and selected findings, report digest and timestamp. Valid for 30 minutes. Do not create or edit manually. | UserPromptSubmit hook or interactive user confirmation |
| `pdf/<hash>/page-<n>.png` | disposable rendered PDF pages for visual review | `pdf_pages.py --render` |

`book/` (next to this folder) is generated from the drafts by `build_book.py` — never edit it by hand.

State that belongs to removed or moved sources is deleted or remapped by `sync_state.py --sources`
(run by $book-kit build and $book-kit update when the scan reports it). An extraction keeps its
file name for life — it is what the plan references — even when its source is later moved or its chapter
renumbered; the `source:` and `chapter:` lines inside it are what is kept current.

Changing `content.level` in `book.config.json` keeps everything here: the other level's drafts stay in
their store, and $book-kit update writes only the chapters that have no current draft at the new level.

Deleting this folder forces a full rebuild (all sources re-read). Keep it to get incremental updates
and zero re-reads of unchanged sources.

A report with findings has a batch reference such as A1-B1. After a separate user decision such as `แก้ A1-B1 ทั้งหมด`,
`--set-audit approved --confirm A1-B1` records the chosen `approved_ids` and increments the
batch counter. Input fingerprints stop outdated approvals when sources, extractions, settings, templates, plan or drafts change. Rechecks validate the current book again.
A recheck ends that batch. Any further changes require a new user decision.

Use the scan's `audit_snapshot` as `snapshot` in every part of the same inspection. Rechecks use a new snapshot after the corrected book passes validation. Keep pending files intact and select the round with `--merge-audit --audit N`. The scan marks obsolete results stale. For an approved batch the input scope check decides whether it can continue. The book stores page hashes in `assets/book-data.js` so post-build edits can be detected.

A writer assignment in `inputs.json` keeps the previous revision and section fingerprints across interruptions. Finish every assigned section before advancing the revision. Audit snapshots include chapter slices. The validator compares their contents to current plan and extraction evidence. Approved section anchors restrict edits to those sections. A missing inspection must be completed in `replacementParts` before its finding can close.

A scan with `render.required` calls for a new HTML build. Current drafts can be reused. `render.files` lists missing or changed outputs when available. Extraction paths are reserved without regard to case.

Plan version 5 records `reason_code` and `reason` for justified omissions. Earlier plans remain readable. Unreadable sources block audit completion with `audit.incomplete`. A finding marked `target_removed` stays in the original report and grants no editing rights. A report becomes `retired` when all pending targets disappear.
