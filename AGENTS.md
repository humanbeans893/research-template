# AGENTS.md

Shared project instructions for Claude Code, Google Antigravity CLI (`agy`) and Codex.

Answer in the user's requested language.

When writing Japanese, do not write ordinary words in English when natural Japanese exists (code identifiers, proper names, and established domain or statistical terms excepted), and avoid prose that switches between Japanese and English gratuitously.

---

## Quick Reference

```bash
# Build and start (see Environment Rules for GPU setup)
docker compose build
docker compose up -d

# Run Python via Docker
docker compose exec research-template uv run python <script.py>
docker compose exec research-template uv run pytest

# Create an experiment, run a smoke test, then run in full
make experiment SLUG=<slug>
docker compose exec research-template uv run python experiments/NNN_<slug>/run.py --smoke
docker compose exec research-template uv run python experiments/NNN_<slug>/run.py

# Add a package and rebuild
docker compose exec research-template uv add <package>
docker compose build && docker compose up -d

# Manuscript
make paper
bash draft/compile.sh --review

# Before committing (make help lists all targets)
make check
pwd && git branch && git status
```

---

## Session State and Handoff

- **At the start**, read `STATE.md`, `experiments/EXP_SUMMARY.md` and `docs/guardrails.md` in that order.
  Check active jobs before starting work. For an open question, follow its daily note link from `STATE.md`.
  Before citing or building on an experiment, read its `summary.md`. Read its `README.md` and promoted
  table too when subjects, scope, comparisons, exclusions or uncertainty matter, or to reproduce, extend
  or audit the method. Bounded subagents read only files named in their prompt and leave `STATE.md` and
  `.agent-runs/` to the main session.
- **While working**, record observations and changes as they happen:
  - append research observations and decisions (including deferrals) to
    `docs/daily/YYYY-MM-DD.md` as they arise, even before an experiment has a number.
    Reuse the day's file across sessions. Record the reason, link the evidence,
    and commit the note with the related work. See `docs/daily/README.md` for an example.
  - experiment results → its `summary.md` and `README.md` and its index row, in one commit;
  - a retracted, corrected or superseded result → Experiments › Status and Retraction;
  - a failure not to repeat → `docs/guardrails.md`; an idea → `docs/ideas.md`;
  - a change of state (phase, a submitted or finished job, a decision) → `STATE.md`.
- **At handoff**, date the update in `STATE.md` and record the current focus, decisions, open questions
  and next action in the sections that changed.
  Link the experiment or daily note. For active jobs, give the ID, check command and result destination.
  For another checkout, commit the handoff and identify the branch or commit. Resume from those files and check active jobs.
- Before reporting changes to results, decisions, jobs or next steps, and before long or costly jobs,
  update `STATE.md`, run `tests/test_repo_structure.py` and commit on the working branch.
- Before a long or costly job, follow `docs/launch-checklist.md`. Log submission and outcome in
  `experiments/JOBS.md`, then remove the completed job from `STATE.md`.
- Keep `STATE.md` operational. Move older decisions to decision records, experiment details to their
  summaries and guardrail histories to research logs. Link to those files. The structure test caps
  always-read files and index rows by character count.
- Keep project state in shared files. They take precedence over tool- or machine-specific memory.

### Dynamic Multi-Agent Workflows

- Follow `DYNAMIC_WORKFLOW.md`: estimate token use from the work before launch,
  set concurrency from the measured plan budget. The orchestrating session picks
  each stage's engine, model and effort, by default the strongest model at maximum
  effort (Codex writes, Claude reviews). Fit the usage limits with concurrency,
  timing or a scope agreed with the user, never by lowering a model or effort
  without the user's approval.
  Resume stopped runs as new runs from the ledger's recorded per-branch
  continuation points, never by changing arguments to the stopped run.
- Both Claude Code and Codex record workflow runs in `.agent-runs/`. When
  launching, resuming or handing off a dynamic workflow (or when `.agent-runs/runs/`
  holds an unfinished run), read `.agent-runs/README.md`, the end of
  `sessions.jsonl`, and the latest `runs/<run>/` (manifest, results and stages),
  rebuild the session index, and export finished, stopped or failed runs with the
  ledger tools as described in `.agent-runs/README.md`. Ordinary single-agent
  tasks and bounded subagents skip those ledger steps.
- Run those tools in the README's throwaway `docker run --rm --network none ...`
  container, mounting transcript stores read-only at their host paths; never use host Python.
- In research tasks, real data often falsifies a specification's assumptions
  (non-convergence, rank deficiency, numerical instability, unexpected schema):
  instruct implementation workers to stop and report the pathology rather than
  clipping, regularising or dropping data silently to pass completion checks.
- Codex stages need the local, uncommitted `.claude/settings.local.json` allow rule
  `"Bash(codex exec --approve-for-me:*)"`.

### Single Source of Truth

Keep each table in its canonical file.

| Information | Canonical place |
|---|---|
| Current state, running jobs and how to check them, next actions | `STATE.md` |
| Shared workflow runs, session history and per-branch continuation points | `.agent-runs/` (see `.agent-runs/README.md`) |
| History of long or costly jobs | `experiments/JOBS.md` |
| Experiment index and status word, including retractions | `experiments/EXP_SUMMARY.md` (a test keeps each `summary.md` status equal) |
| One experiment's current conclusion | `experiments/NNN_<slug>/summary.md` |
| One experiment's record (purpose, method, runs, discussion, corrections) | `experiments/NNN_<slug>/README.md` |
| Retracted claims and failures not to repeat | `docs/guardrails.md` |
| Promising and rejected ideas | `docs/ideas.md` |
| Day-to-day observations and reasons for research choices | `docs/daily/YYYY-MM-DD.md` |
| Detailed investigations and lasting decisions | `docs/` research logs and decision records |
| Working rules | `AGENTS.md`; dynamic workflows: `DYNAMIC_WORKFLOW.md` (experiment rules also in `experiments/README.md`, in Japanese) |
| Numbers in the manuscript | `result/tables/*.csv`, not the manuscript text |
| Bibliographic entries | `draft/reference.bib` |
| Where each external dataset came from | `data/external/README.md` |

---

## Project Overview

See `README.md` for the layout and `docs/README.md` for Japanese research documentation.

- Keep project-collected data in `data/raw/` and third-party data in `data/external/` as obtained.
  Regenerate `data/interim/` and `data/processed/` from code.
- Under `src/`, use `utils/` for shared utilities and the experiment harness, `models/` for data containers
  and loaders, `methods/` for analysis methods and `analysis/` for workflows. Only directory and data
  locations (`Path`) belong in `config.py` (`tests/test_config.py`).
- Explore in ignored `scratch/` or optional `notebooks/`. Move code that supports a result to
  `src/`, `scripts/` or its numbered experiment.
- For manuscript edits or figure preparation, use `.agents/skills/academic-paper/SKILL.md`.
  Follow the author's manuscript and reference figures for project-specific style.

---

## Workflow

### Before Starting Work

- Read target files before modifying them.
- Check the current branch and working tree: `pwd && git branch && git status`.
- `main` is protected (PR required with 1 approving review, force pushes and deletion blocked). Do all work on a feature branch and merge via pull request. The repository admin has PR-only bypass and can self-merge without a review; direct pushes are blocked for everyone. If already on a working branch, continue as-is.
- Check remaining TODOs with `rg -n "TODO|FIXME" .`.
- Clarify assumptions when a request depends on unavailable data, missing credentials, or ambiguous research intent.

### During Work

- Validate inputs early with explicit checks.
- Search before writing a function: `rg -n "<concept>" src config.py scripts experiments`. Reuse what exists and follow nearby working examples; add a missing reusable piece to the right `src/` module first; keep script-local helpers small. Do not reimplement a calculation in two places, create near-duplicate helpers, or change a shared helper's behaviour without checking its callers. If reuse would give a wrong result, fix the shared code or add a clearly named alternative with tests.
- Keep scripts thin: they orchestrate functions from `src/`.
- Do not edit generated outputs by hand; regenerate them from code.

### Before Committing

- Run the smallest useful check while working, and `make check` (ruff and every test, in the container) before committing code. After editing `experiments/`, `STATE.md`, `docs/` or a skill, run at least `tests/test_repo_structure.py`.
- For manuscript changes (or whenever `make numbers` updates `draft/tables/numbers.tex`), check `draft/tables/numbers.tex` against the surrounding prose so signs, magnitudes and uncertainty claims still match the macros, and build with `bash draft/compile.sh` on the host.
- Remove resolved TODO comments and local debug output. Stage only files intentionally changed, and confirm `git status` before committing or pushing.

### What to Test

- Test what guarantees a correct analysis: estimators on synthetic inputs with known answers, units, denominators and rounding against an independent calculation, and the reproduction entry points (bad input stops, existing results are not overwritten).
- Test the system constraints: the runtime environment and the read-only raw data (`tests/test_runtime_constraints.py`), and the handoff structure (`tests/test_repo_structure.py`).
- For the manuscript, test only structure that breaks the PDF silently: citation keys, cross-reference labels, and input and figure files (`tests/test_manuscript_structure.py`). Do not pin headings, word counts, wording or claims; the authors check the text.
- Add tests for new calculations, real bugs and system constraints, not for every edit of the prose. A suite that grows with every rewording stops being run.

---

## Experiments

Iterative experiments live under `experiments/`, one numbered directory each. `experiments/README.md` is the Japanese version of this section; change both in the same edit.

### Structure

- Name: `NNN_<slug>`, three digits and a lower_snake_case slug (e.g. `001_baseline_fit`); the number is the highest in use plus one. `make experiment SLUG=<slug>` picks it, copies `experiments/_template/`, fills in the name and date and adds the index row (or do the same by hand after `cp -r`).
- Each experiment is self-contained:
  - `summary.md` — the current conclusion: status, question and decision rule, answer and what it cannot show, key numbers with their source, the full run. Short (the test sets the limit); rewritten whenever the conclusion changes.
  - `README.md` — the dated record: purpose, method, runs, discussion, corrections. Append only.
  - `run.py` (entry point), `params.py` (every value that can change the result: data selections, windows, thresholds, model and figure settings, seed; pinned there, never read from `config.py` or switched by an environment variable), `out/` (all outputs). A data file's format (columns, variable names) belongs in its loader under `src/models/`.
- `run.py` goes through `src.utils.experiment.start()`: `--smoke` (applies `params.SMOKE`, writes to `out/smoke/`, never promotes), `--overwrite` (needed to replace a completed run; each run holds a lock on its `out/`, so two runs never share one, and first clears what the earlier run left there), `run.promote()` (copies to `result/` only when the run completes), stage progress, and `out/params_used.json` (status, seed, parameters, commit and the list of uncommitted files, stage timings, promoted files; a run with uncommitted code cannot promote). Extend that module instead of writing provenance code in `run.py`. Keep the sys.path bootstrap at the top of `run.py`; the project is not installed as a package.
- Run `--smoke` first; its stage timings are the pilot `docs/launch-checklist.md` asks for.

### Status and Retraction

- The index status cell and the `summary.md` 状態 line start with the same word: 進行中 (no conclusion yet), 完了 (the answer stands), 中止 (stopped without a conclusion), 訂正 (partly corrected, main conclusion stands), 撤回 (main conclusion withdrawn) or 置き換え (a later experiment answers the same question), optionally followed by a date and the evidence, e.g. `撤回(2026-10-02、→ 025_threshold_check)`.
- Write the question and decision rule in `summary.md` at creation — after inspecting the raw data's schema, missingness, units and distributions (in `scratch/` or a quick container check) rather than guessing blind — and commit them with `params.py` before the full run. Put planned sensitivity sweeps, ablations or multi-seed checks inside one experiment's `params.py` rather than cutting separate experiment numbers. If a condition, window, subset or threshold was chosen after seeing results on the same data, record that origin as `事後` (e.g. `事後(→ NNN_<slug>): ...`) in `判定の規則` even under a new experiment number, so later sessions never count it as an independent confirmation. Fill in the answer, key numbers and full run after it, in the same commit as the index row. A smoke run changes neither; an `--overwrite` rerun updates both.
- To retract, correct or supersede, in one commit: rewrite 状態 and 答え in `summary.md`, striking the withdrawn statement through instead of deleting it, and fill in its 訂正・撤回・置き換え line; start the index status with the same word; for 撤回, add a row to `docs/guardrails.md`. A heading that still reads as a live conclusion after the body retracted it misleads every later reader.
- Never delete an experiment directory or its index row; mark it 中止, so no number is reused.

### Rules

- Everything an experiment produces goes into its own `out/`, which is git-ignored.
- Finished experiments are immutable: never change a past `run.py`/`params.py` to produce new results; start a new number. In `README.md` only append and fix typos; `summary.md` is the one file you rewrite.
- Logic needed by a second experiment moves into `src/`; never copy it between experiments.
- Never read another experiment's `out/` or import its `run.py` (`out/` is absent from a fresh clone and replaced by a rerun). Promote what others need in code (`run.promote()` or a script): small tables to `result/tables/` (committed), large data to `data/processed/`, figures to `result/figures/`. Never copy by hand.
- A number in `summary.md` or `README.md` carries its source (CSV, row, column); the CSV wins.
- Before marking an experiment `完了` or promoting figures, inspect diagnostic and output figures directly as images (distributions, residuals, outliers, axis scales, overlap — scalar summaries miss structural pathologies), verify row/sample-count invariants across joins and filters, and check a negative control (e.g. permutation/null check) or multi-seed stability where randomness can drive the result.

### Write Experiments to Run Fast

An experiment that takes hours does not just cost time: it stops you re-running
it, and an analysis you will not re-run is one you will not check. Assume every
experiment will be run many times.

- **Measure before moving anywhere.** Do not port to HPC, add parallelism or
  subsample until a timing says you must. Data that looks too large for one
  machine often is not, once it is read efficiently.
- **Read only what you use.** Drop unneeded variables when you open a dataset
  (`xarray` materialises every remaining data variable in operations such as
  `interp`), open each file once and reuse it, and batch point lookups into one
  vectorised call instead of a loop.
- **Compute once per stratum** when a quantity is constant within it, not once
  per row.
- **Print progress at each stage**, with the row counts being carried. A run with
  no output cannot be told apart from a hung one.
- **Keep the slow part last.** Run extraction, validation gates and outcome-blind
  checks (missingness, invariants, exact bounds) before any expensive fit, so a
  mistake surfaces in seconds rather than after hours. If you screen candidates
  using the outcome or associations on the same data, record the analysis as
  exploratory and confirm on held-out or independent data, or use an inference
  method that accounts for the selection.

---

## Environment Rules

- Project Python, uv, package installs and tests run in the container (`docker compose exec research-template uv run|add ...`); Git, file operations and Docker run on the host. Never start `python` or `python3` on the host, not even for `--version`, `-c` or a heredoc that edits text (use the editor tool or `sed`), and never create a `.venv` or run `virtualenv`, `uv` or a project `pip install` there. For Claude Code, `.claude/settings.json` denies these commands; Codex has no such file, so for Codex this rule is the only guard.
- The environment is `/opt/venv` in the image, baked from `uv.lock`. `HOME` and the uv cache are named volumes, and the caches (`__pycache__`, pytest, ruff) live under `HOME`, so nothing environment-related is written under `/workspace`.
- `uv add` and `uv remove` update `pyproject.toml`, `uv.lock` and the running container; run `docker compose build` afterwards so the image keeps it, and commit `uv.lock`. The build installs the lock frozen, so a stale lock stops it (`Missing workspace member` after renaming the project); refresh it with `make lock`.
- Raw data (`data/raw/`, or `HOST_DATA_DIR` from `.env`) is mounted read-only at `/data` and, through an overlay, at `/workspace/data/raw`.
- GPU is opt-in: set `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml` in `.env`. Passing `-f` to one command is not enough: the next plain `docker compose up -d` (after `uv add`, say) recreates the container without the GPU, with no error.
- Copy `.env.example` to `.env` before the first build (`UID`/`GID`; optional `HOST_DATA_DIR`, `COMPOSE_FILE`, `COMPOSE_PROJECT_NAME`). No port is published and the container does not restart by itself; `make` targets start it. Start Jupyter on demand, on localhost (README.md).

### LaTeX Compilation

- Use host `lualatex` (the container has no TeX) through `bash draft/compile.sh` (`make tex`): `lualatex` → `bibtex` (when something is cited) → `lualatex` ×2 for `main.tex` and `supplementary.tex`, every intermediate in the git-ignored `draft/build/`, the PDFs in `draft/`. It prints only `file:line` errors (transcripts in `draft/build/<job>.log`) and exits non-zero while a citation or reference is undefined.
- Do not run `lualatex` by hand inside `draft/`: stale `.aux` and `.bbl` files left there are read silently and give a PDF with missing or outdated references.
- `--review` (`make tex-review`) writes `draft/main_review.pdf` with line numbers and double spacing; `main.tex` switches only its layout on `\reviewformat`.

---

## Error Handling

### In `src/` Code — Fail Explicitly

```python
# Avoid hiding missing required inputs.
value = data.get("key", "default")

# Prefer explicit validation for required inputs.
assert "key" in data, f"Expected 'key' in data. Got: {list(data.keys())}"
value = data["key"]
```

- Do not use dummy values to make code run, and do not swallow exceptions silently.
- Avoid broad `try`/`except` unless the failure mode is intentionally handled.
- Make data assumptions visible in assertions, validation functions, or clear error messages.
- Defensive defaults are acceptable in quick exploration; convert them into explicit validation before the code moves into `src/` or a script.

---

## Prohibitions

### Git Operations

- Do not commit unnecessary files, and do not push without verification.
- Do not commit directly to `main`; it is protected. Use a feature branch and open a pull request.
- Do not rewrite shared history, or revert changes you did not make, unless the user explicitly requests it.

### Data Handling

- Never edit files in `data/raw/` or `data/external/`. When adding an external dataset, add its row (source URL or DOI, version, retrieval date, licence) to `data/external/README.md`. Avoid editing `data/interim/` or `data/processed/`; regenerate them from scripts.
- Never commit large data files, and never delete data without explicit user confirmation.

### Generated Outputs

- `result/` is generated output: regenerate figures and tables from code.
- Generate the numbers and tables in the manuscript from `result/tables/*.csv` in code and `\input` them; never type a value into the `.tex` files. A test that passes on the CSV does not protect a number copied by hand. For a number in the text, register a `Number` in `scripts/make_numbers.py`, run `make numbers`, write `\Name{}`, and commit `draft/tables/numbers.tex` with its CSVs (a test fails when it is stale). Because `\Name{}` hides the resolved value inside `.tex` prose, always read `draft/tables/numbers.tex` alongside the manuscript when drafting, revising or updating numbers so effect directions, magnitudes and significance wording stay true. Format table cells with `src.utils.tex_numbers.format_value`, so tables and text round alike.
- The manuscript reads promoted figures from `result/figures/` (`\graphicspath`); `draft/figures/` holds only hand-made ones.
- Commit `result/tables/*.csv` (small, canonical for the manuscript). Do not commit large generated artifacts unless the user asks.

### Imports and Security

- Keep import style consistent; do not switch between relative and absolute imports unless the package layout requires it.
- Never hardcode passwords, tokens, API keys, or personal credentials; keep secrets in environment variables or ignored files such as `.env`.

---

## References

- `draft/reference.bib` is the single source of truth for bibliographic entries. Do not sync it with a reference manager.
- Agents do not connect to Zotero or any other reference manager. When the user wants an entry from their own library, they hand it over (for example, as a BibTeX export).
- Before adding an entry, whether you found it or the user handed it over, check it against the original through its DOI (publisher page, PMC, Crossref, or an archived copy). Check any number you quote against the original text, and for any citation supporting a claim, verify that the original study's subjects, design (e.g. observational association vs. intervention) and results support the strength and scope of your wording.
- When reproducing or comparing against a published method, write its exact equations, assumptions and benchmark values into `docs/` (linked to its citation key) rather than relying on model memory.

---

## Permissions

- Usually safe: reading files, running tests and non-destructive checks, compiling TeX, inspecting Git status, diffs and logs.
- Confirm first: deleting files or directories, installing packages, changing repository visibility, remotes or authentication, and any irreversible or high-cost operation.
