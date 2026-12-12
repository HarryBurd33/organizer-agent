# Organizer operating playbook — 1.0.3

## Method and scope

Approach: **fixed_workflow** with Codex judgments for grouping. Inventory → bounded previews → explicit topic rules → compile → validate → search/read. Source versions and errors select known branches; an additional autonomous runtime is unnecessary. A TOC-only prompt was considered, not experimentally benchmarked: it lacks a reader enforcing section/output bounds. Python and SQLite FTS provide those capabilities locally. The selected manual Codex workflow needs no eve app, deployment, schedule, API credentials or embeddings.

Inputs are a configuration with explicitly authorized local roots and a separate output path. Mixed text, Markdown, code, DOCX main-body text and text-based PDFs are supported. Sources are read only. Unavailable/unsupported formats remain inventory references. Preserve exact UTF-8 text, including whitespace. DOCX normalizes body paragraphs to newlines and table cells to tabs; PDF extracts page-order text with blank lines between pages. Binary formatting, OCR, attachments and semantic interpretation are outside this version's fidelity claim. See docs/TOOLS.md and source-linked extraction notes.

## Procedure

### step-01 — Scope, resources and existing state

Read AGENT.md, agent.json and current user instructions. Look up relevant toolbox/index.json entries by purpose using local code or Agent Forge’s find helper; avoid loading the entire index. Search the toolbox before creating durable assets; reuse existing configuration, output, evidence and source bindings. Obtain exact real-source folders if absent. A sample config with `sources: []` intentionally fails. Check current permissions, task resources and no unresolved earlier effects. Checkpoint state never authorizes a scan.

Use Python 3.10+ on macOS/Linux. The existing `.venv` has the pinned pypdf dependency. On another machine, create `.venv` and install requirements.txt within that user's authorization. No model API is called by the toolset. Copy organizer.example.json to a run config, populate source IDs/paths and an output library, and retain that config as run evidence. Do not store credentials.

### step-02 — Inventory and choose groups

From the project directory run:

```sh
.venv/bin/python organizer.py --config /absolute/path/to/organizer.json inventory
.venv/bin/python organizer.py --config /absolute/path/to/organizer.json preview --source notes --path project/guide.md --max-chars 3000
```

Inventory writes an on-disk report and prints a compact summary with a bounded file page. Use --limit and the returned next_offset with --offset to inspect further entries, then request bounded previews; do not dump a large report into context. Judge group membership from content, purpose, project and provenance. Save explicit `topics[].rules` (source ID and relative-path glob). Use distinct topics for engineering Mercury valves and astronomy Mercury facts even though names overlap. A file matching zero or multiple topics goes to a source-specific unresolved topic; it is never silently forced into a group. Keep versions and contradictory statements separate, and retain duplicate provenance.

Markdown relative links in prose become conservative required dependencies; inline and fenced code examples do not. Code imports and non-Markdown references require explicit `dependencies` entries; review those when grouping. Reference-style Markdown links and arbitrary language imports are not automatically resolved. Add required dependencies explicitly before relying on those procedures. Never execute source code or installed skills during organization. Original skill entry points, scripts and assets remain in place.

### step-03 — Compile and inspect coverage

```sh
.venv/bin/python organizer.py --config /absolute/path/to/organizer.json compile
.venv/bin/python organizer.py --config /absolute/path/to/organizer.json validate
```

Compile reuses unchanged successful extractions, assembles source-faithful topic Markdown with TOCs, and writes a searchable index. Each file has an inventory status and each section a stable ID and provenance. Inspect counts and the generation's manifest for unsupported, failed, excluded, unreadable or unresolved items. `compiled` is a publication result, not a claim that every file was extractable. Record coverage and limitations in the run report. Do not label a real corpus fully organized while required files/dependencies remain unhandled.

The compiler holds an OS writer lock and atomically replaces CURRENT.json only after completing and hashing a generation. Readers use one pinned generation. Hash checks catch modified index/range artifacts. Original sources are verified before publication and before affected retrieval. New files require a new compile/validate, rather than appearing magically in an existing search snapshot.

### step-04 — Consume minimally

Follow CONSUMER.md: search with a small payload limit, retrieve a selected section with its generation, follow cursors, and inspect dependency completeness. Increase budgets only when the task needs more context. Include all mandatory context before acting on a skill; never execute a partial page as a complete procedure.

### step-05 — Check and repair

Run checks check-01 through check-07 below. Sources/oracles determine acceptance; generated summaries cannot grade themselves. Diagnose actual failures, repair within scope, update this playbook or the affected tool contract with the reusable lesson, then rerun the saved procedure with changed input. Parent and reviewer may not weaken acceptance/criteria.json, owned by the independent build reviewer. At most three attempts per corpus run, including the initial run and repairs; identical repeated failure, uncertain effects or missing required capability ends the run with a next action.

### step-06 — Record and deliver

Save source/config versions, generation, command results, checks (expected/method/status/evidence/observed), limitations and next action. Index durable outputs/evidence or their authoritative manifest references in toolbox/index.json. Report actual manual launch status. Distinguish fixture results from user corpus processing. No scheduler is registered. Do not invent token/cost measurements from account allowance.

## Completion checks

- **check-01**: originals unchanged, inventory accounted for, every section traceable.
- **check-02**: text fidelity and declared binary extraction contract; coherent grouping and conflicts preserved.
- **check-03**: valid TOCs/IDs, bounded search/read, dependencies, cursors and stale-index rejection.
- **check-04**: actual invocation recovers required long-document facts within whole-payload bounds, without unrelated bodies.
- **check-05**: unchanged repeat, edited/added/renamed/removed input, consistent publication and interrupted-run recovery.
- **check-06**: allowlist, exclusions, inert corpus, finite limits and single writer.
- **check-07**: independent implementation review, usable artifacts, actual evidence and accurate limitations.

The exact independent oracle is acceptance/criteria.json. Tests use its supplied facts; fixtures are not derived from organizer output.

## Representative run and changed-input reuse

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python scripts/demo.py --output scratch/demo-new-run
```

Use a fresh demo directory. The saved demo invokes the actual inventory/compile/validate/search/read commands, checks an unchanged build, adds a new source, compiles again and searches the new fact. Its evidence.json records actual complete payloads and a compilation baseline. This exercises the saved procedure; it does not scan real user folders.

## Bounds, errors and recovery

Runtime bounds: max 2,000 inventoried entries, 8 MB per source, 2 million extracted characters/file, 64 MB per generated library including index, 6,000 characters/section, 10 seconds/binary extractor, 10 minutes/compile phase, 32 dependency sections, 12,000 characters/response. Settings are configurable positive integers; zero is not an unbounded escape. Agent invocation: three attempts, 30 minutes, one writer, no worker delegation, zero paid API budget. Each parser is isolated with timeout and output limits; memory-limit enforcement depends on the OS and is not a security sandbox.

`BUSY`: leave the active writer alone. `STALE_SOURCE/CONFIG/GENERATION`: reconcile/update, then search again. `STALE_INDEX/CORRUPT`: preserve evidence; restore known-good files or choose a fresh library path and rebuild from current sources. Do not overwrite damaged evidence blindly. `FILE_COUNT_LIMIT/RUN_LIMIT/LIBRARY_LIMIT`: no publication; narrow scope or explicitly increase a bound and retry within attempts. Per-file extraction/size errors are recorded as failed/deferred/unsupported. `BUDGET_TOO_SMALL`: raise only the response budget or choose a narrower section. `DEPENDENCY_LIMIT`: review the dependency plan and expand only when needed.

An interrupted pre-publication generation is unreferenced; CURRENT still identifies the last valid library. Confirm no writer is active, validate/read the current generation where sources still match, and rerun compile. Do not infer that an old generation is current for changed source bytes. Unreferenced/old generations and reports are retained for recovery; no automatic deletion. The persistent lock file is harmless: kernel locking is released when its owning process exits. Never delete a lock to bypass a live writer.

## Retention and limitations

Source files are never retired by the organizer. Durable user library generations remain until a user explicitly requests cleanup. Test scratch directories and `.venv` are disposable/rebuildable; shipped acceptance evidence is durable. Excluded directory rows report `descendants: not_enumerated`; the tool does not pretend to inventory their children. Secret detection covers known paths/patterns, not a complete DLP guarantee. FTS is lexical, not semantic. Windows locking is unsupported. No arbitrary media transcription, scanned-PDF OCR or automatic import analysis is claimed.

## Verified history and lessons

Initial build verification and review records are in runs/build/. Reusable corrections found during review must be added here before the next saved-procedure run.

- First fixture run: binary parsing failed because macOS rejected RLIMIT_AS setup. The adapter now attempts the memory bound independently and reports its absence; timeout, output-file and expanded-DOCX bounds remain enforced. Check genuine DOCX/PDF extraction, not just a parser exit code, when porting to another host. Re-run the saved demo with fresh output and changed input after this correction.

- Independent review found six defects: missing same-file prerequisites, repeated-heading ID rebinding, old library re-ingestion, malformed config tracebacks, unbounded error responses and a late deadline gap. Resolve heading fragments, match unchanged section bodies before assigning new IDs, exclude every marked library subtree, validate configuration types, cap all diagnostics at the minimum response budget and check the deadline through publication. The corresponding regressions are in tests/test_organizer.py; rerun the saved demo on changed input after fixes.

## Check methods and evidence

| Check | Expected | Method | Evidence |
| --- | --- | --- | --- |
| check-01 | Frozen criterion passes | Source hashes and manifest reconciliation | runs/build/tests.txt |
| check-02 | Frozen criterion passes | Exact reconstruction and binary fixture oracle | runs/build/tests.txt |
| check-03 | Frozen criterion passes | Real search/read and dependency/budget regressions | runs/build/tests.txt |
| check-04 | Frozen criterion passes | Complete CLI payload measurement | runs/build/demo-evidence.json |
| check-05 | Frozen criterion passes | Incremental/interruption and changed-input reuse | runs/build/tests.txt |
| check-06 | Frozen criterion passes | Exclusion, bounds and writer overlap checks | runs/build/tests.txt |
| check-07 | Frozen criterion passes | Independent code review and package audit | runs/build/review.json |

- Final fragment review: a prerequisite heading includes its nested subsection subtree. Fetch the subtree through the next same/lower heading, not just its first paragraph. Regression includes SAFETY-NESTED-761; compiler version 1.0.1 invalidates old graphs so compile cannot silently return unchanged after this fix.

- First real skill-library run: JavaScript module/CommonJS and VBA source extensions were readable text but unrecognized; version1.0.2 adds `.mjs`, `.cjs` and `.bas` without executing them. Markdown dependency detection now operates only on Markdown prose, excluding fenced/inline code across section boundaries. Otherwise code expressions such as `handlers[name](args)` create false missing dependencies. The regression verifies exact script text, a long fenced example and a genuine reference in the same document. If live sources change during a run, preserve the first inventory, record the observed change, and take a fresh baseline before recompiling; never rewrite the original evidence to claim nothing changed.

- Escaped Markdown links omitted available dependencies when percent decoding turned filename characters into URL delimiters. Version 1.0.3 splits the link before decoding its path and heading fragment. Run `compile` to refresh an existing library, then use the returned generation for retrieval. The regression checks escaped filenames, heading subtrees, the source-root boundary and an upgrade with unchanged source bytes. See [v1.0.3 fixture evidence](runs/releases/1.0.3.json).
