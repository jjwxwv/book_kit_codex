# Book-kit content contract

The book is a summary of the lesson sources under `sources/`: complete, accurate, easy to picture. Kit-internal files are English; learner-facing content is written in `book.language` (default `th` — Thai).

Three rules outrank everything below:

1. **Completeness and accuracy outrank brevity** at every summary level. Length, tokens and the level are never reasons to drop content.
2. **`sources/` belongs to the user.** Only the source-analyst reads it (plus the auditor's bounded spot-checks). Everyone else works from the persisted artifacts and, when one is insufficient, reports the exact gap — never guesses, never opens a source.
3. **Never write `book/`.** The build script generates it from the drafts.

## Summary levels (`content.level`)

Both editions teach the complete lesson from the same plan, section IDs, supplements and unit coverage. Keep every distinct case, including advanced material, at both levels. Adapt the route to understanding. Use the slice's `reader_goal` even when `content.audience` is blank.

| | Level 1 — ทบทวนก่อนสอบ | Level 2 — เรียนตั้งแต่พื้นฐาน (default) |
|---|---|---|
| Reader test | Someone who studied before can recall, select and apply the right concept using the book alone, with the originals closed. | Someone new to the subject can explain why it works, follow the example without guessing a step and tell when the rule no longer applies. |
| Organization | Group by question, decision or contrast. Combine concise prose with comparison tables, definitions, formulas or ordered steps. | Start from a familiar question. Build prerequisites, define terms before use, connect the intuition to the formal rule, then interpret the result. |
| Examples | Show enough of the method and its rationale to reconstruct the answer and avoid common mistakes. | Work through a representative case from inputs to conclusion. Explain why each move follows. For variations, show what changes and how that affects the result. |
| Derivations | Keep result, conditions and the reasoning needed to reproduce it. Keep all procedure steps. | Connect steps explicitly, including why the conditions matter and how to check the result. |
| Chapter end | `summary`, then linked `recall` questions when enabled | `summary` |

Each level has its own draft store (`.book-state/drafts/L1/`, `L2/`), so both can exist side by side and switching back costs nothing.

## Two independent tests

**Coverage** asks whether the book preserves every teaching point. **Understanding** asks what the learner can explain at this point, with later sections closed. A complete checklist, executable code, a diagram or the right answer establishes only part of the evidence.

At Level 2 choose the smallest set of goals that captures what the learner must actually do. A chapter can mix them. Use these same tasks for planning, teaching, and judging comprehension. The last column names the two audit excerpts for each task.

| Goal | What can a beginner explain using only the book so far? | Evidence |
|---|---|---|
| `concept` | Define the idea in ordinary language, recognize an instance and explain a boundary if needed. | `meaning`, `example` |
| `mechanism` | Trace the cause, input, intervening work and outcome. Vary one condition and predict a consequence or limit. | `flow`, `change` |
| `calculation` | Choose a rule, justify the quantities and units, work it through and interpret or check the result. | `method`, `interpretation` |
| `procedure` | Carry out an ordered step for a reason and recognize success or a likely error. | `step`, `check` |
| `history` | Situate an event in time, identify the available evidence and distinguish a supported conclusion from a conjecture. | `source`, `inference` |
| `language` | Choose words, grammar or register for a situation and explain an example or exception. | `context`, `usage` |
| `interpretation` | Ground a reading in specific details, words or images. Allow other readings supported by the evidence. | `detail`, `reading` |
| `visual` | Locate a feature of the figure or map and explain a spatial, visual or quantitative relationship. | `feature`, `relationship` |

Example: a record saying a bridge was crossed on day 8 establishes it existed by then. Its exact construction date remains unknown. A poem might use light to evoke a scene and sound to convey movement. Explain which words support the reading. Avoid inventing a causal chain, a counterfactual or a single correct interpretation just to satisfy a format. Keep simple definitions simple.

## Content rules

1. **Language.** Clear, natural, technically accurate prose in `book.language`. On first use give the original technical term in parentheses, e.g. "การทำให้เป็นบรรทัดฐาน (normalization)". One name per concept in the whole book. `content.audience` and `content.style_notes` set the tone — they never override these rules.
2. **Source defines scope, not order or length.** Reorder for teaching, merge true duplicates across sources, summarise semantically. Never add topics the sources do not teach, except planned supplements (rule 6).
3. **Meaning-critical items always survive**, at every level: definitions, formulas and notation with what each symbol means, conditions, exceptions, process steps and their order, causal relationships, key numbers, and the meaning of important figures/tables. Reword freely; never drop or distort. Three of these are checked mechanically in every chapter:
   - each `keys` term of a represented or merged unit appears in its assigned section's teaching text;
   - each formula callout has a where-line (`<p class="where">`) saying what its new symbols mean and when it holds;
   - each unit flagged `procedure` has a nonempty numbered list in that section. The auditor verifies the steps and meaning.
4. **Concise but complete.** The shortest phrasing that keeps full meaning: short sentences, lists for enumerable items, no filler, no restating. Conciseness compresses *phrasing*, never *substance*.
5. **Easy to picture (เห็นภาพ).** Concrete before abstract: anchor each non-trivial idea in the source's own example, number, figure or scenario; spell cause → effect out as explicit steps; turn comparisons into tables and processes into numbered steps; prefer specific quantities and names over vague words; one idea per sentence with an explicit subject. Redraw the meaning of important source figures as inline SVG.
6. **Supplements are allowed but bounded.** Anything not traceable to a covered unit — an added explanation, example, analogy or figure — is a supplement: requested in the plan (`supplements`, with type and reason) only where a gap genuinely blocks understanding, rendered at every level, wrapped in `data-supplement="<id>"`, and limited to well-established knowledge (soften or omit when unsure). Restructuring covered content (tables, lists, lead, summary, recall questions, where-lines) is not a supplement.
7. **Paraphrase; never transcribe long passages** from the sources.
8. **References are links.** Point to another section or chapter only with a link whose text is the number — `<a href="ch-3.html#sec-3-2">3.2</a>` (same page: `href="#sec-3-2"`). A number in plain prose cannot follow a renumbering.

## Hierarchy and ids

Chapters nest to any depth: `2`, `2.1`, `2.2.1`, … Use chapter, unit and section numbers in paths and lesson headings. Preserve meaningful subtopics inside a single file or spread across folders. A file boundary need not be a topic boundary. One page per top-level chapter (`book/ch-2.html`); each section heading carries the anchor `id="sec-2-2-1"` (dots → dashes). The id is also the number the reader sees.

A section keeps its id while its concept survives; a new concept gets the next free number under its parent. **Nobody renumbers by hand** — not in the plan, not in a draft. When numbers must move (the user renumbered source chapters, or a new section belongs between two old ones), the change is listed as `old=new` pairs and a script rewrites plan, drafts, anchors, links and the readers' stored progress in one step.

## Coverage accounting

An extraction lists every unit of its source (`## U1`, `## U2`, …). **The plan is the only place that says what happens to a unit**, and every unit is in exactly one place:

- a section's `covers` — the section teaches it;
- a section's `merged` — a true duplicate whose meaning this section already carries;
- the plan's `omitted` list — left out, with a state (`omitted_justified` or `administrative`) and, for `omitted_justified`, a one-line **semantic** reason: its meaning is fully present elsewhere, or it is outside the teaching scope. Brevity, length, tokens and the summary level are never valid reasons.

A unit in no list is a gap and blocks validation; so does a unit in two lists. The plan accounting for a unit is not the unit being in the book: a section that covers units must hold them under its own heading (a bare heading blocks; very little text for many units is put before the auditor). `plan/coverage.json` and `plan/slices/ch-<id>.json` are generated from the plan by script — no agent writes them.
