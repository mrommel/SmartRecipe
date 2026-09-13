---
description: "Fire-and-forget multi-agent workflow: plan, test, implement, PR"
agent: build
---

You are executing the autonomous multi-agent workflow for the **SmartRecipe** repo. Run all phases without waiting for user input. The user has walked away.

**Task reference:** $ARGUMENTS

If `$ARGUMENTS` is empty, stop immediately: "Usage: `/workflow <TICKET-ID-OR-DESCRIPTION>` (e.g. `/workflow AI-123` or `/workflow OLLAMA-AG155`)"

Read `AGENTS.md` at repo root before Phase 4. It is the source of truth for architecture, conventions, test layout, and command timeouts.

**Project constants:**

| Fact | Value                                                                                                       |
| --- |-------------------------------------------------------------------------------------------------------------|
| Default branch | `main`                                                                                                      |
| Remote | `origin` → GitHub (`mrommel/SmartRecipe`)                                                                   |
| Tickets | smarttracking MCP via `@pm` (**not** Linear); CLI fallback: `scripts/st_*.py` (`scripts/README_tickets.md`) |
| Python | `./.venv/bin/python3.12`, tests via `./.venv/bin/pytest` (no `uv`)                                          |
| Audits | `make audit-all` (~5 s, zero-baseline, CI-enforced)                                                         |

---

## Phase 1: Environment Check

1. Confirm you are at the repo root (a `Makefile`, `manage.py`, and `AGENTS.md` are present). If not, stop: "Not at SmartRecipe repo root."
2. Confirm `./.venv/bin/python3.12` exists. If not, stop: "Virtualenv missing. Run `make venv` before retrying."
3. Run `gh auth status`. If auth is expired or missing, note it and continue — the run can still complete through Phase 9, but Phase 10 will skip PR creation.
4. Detect the worktree layout: if a `.bare/` directory exists at the root, use the worktree flow in Phase 3; otherwise use a plain feature branch off `main`.
5. Proceed to Phase 2 to get ticket context before creating the branch.

---

## Phase 2: Ticket Context

Use `@pm` to fetch the smarttracking ticket matching `$ARGUMENTS`:
- Title, description, acceptance criteria
- Labels, priority, project
- Any existing branch name

If no ticket matches and `$ARGUMENTS` reads as a free-text task description, use `@pm` to create one (`state: "Backlog"`) and continue with the new ID. If `@pm` itself fails, fall back to the ticket CLI (`python3 scripts/st_ticket.py <ID>`, `python3 scripts/st_sprint_tickets.py`, `python3 scripts/smarttracking_mcp.py <tool> k=v` — see `scripts/README_tickets.md`) before degrading. Only if that also fails, continue using `$ARGUMENTS` as the task description and note the degraded mode in the final summary.

Derive a branch name: `<ticket-id-lowercase>-<slugified-title>` (e.g. `ai-123-add-retry-logic`). Validate: only `[A-Za-z0-9._/-]`, no leading `-`.

---

## Phase 3: Branch / Worktree Setup

From the repo root:

1. `git fetch origin`
2. **Worktree layout (`.bare/` present):**
   - Compute worktree directory: replace all `/` with `-` in the branch name (e.g. `user/ai-123-foo` becomes `user-ai-123-foo`). The git branch name keeps its slashes.
   - If the directory exists, enter it and verify `git status --porcelain` is empty. If dirty, stop: "Worktree exists but has uncommitted changes. Clean it up first."
   - Otherwise: `git worktree add <dir-name> -b <branch-name> origin/main`
   - Change working directory to the new worktree.
3. **Plain layout:**
   - Verify `git status --porcelain` is empty. If dirty, stop: "Working tree dirty. Commit or stash first."
   - `git checkout -b <branch-name> origin/main`
4. Never work directly on `main`.

---

## Phase 4: Plan

Analyze the codebase in the worktree/branch context. Create a detailed implementation plan addressing the ticket's requirements and acceptance criteria.

The plan should include:
- Problem summary (from ticket context)
- Proposed approach with rationale
- Files to modify (with brief description of changes)
- New files to create
- **Serialisation impact** — new persisted fields need a `data/serialisation/` schema field + roundtrip test
- **Concept doc impact** — which `concepts/*.md` is the source of truth and how it must change
- Risks and open questions
- **Test Design (conditional — include for non-trivial tasks):**
  - Key behaviors to verify (what tests should assert)
  - Edge cases and error conditions worth testing
  - What explicitly should NOT be tested (prevents bloat)
  - Testability concerns (Django-DB-only paths, RNG-seeded map generation, etc.)

  **Include Test Design for:** API changes, bug fixes with behavioral impact, new project mechanics, multi-module changes.
  **Skip Test Design for:** Config-only changes, import reorganization, documentation.
  When skipped, `@test` derives test cases directly from acceptance criteria.

If the task changes a project mechanic, update the relevant `concepts/*.md` doc **first** (concept-driven design), then plan the code.

---

## Phase 5: Review Plan

Dispatch `@check` and `@simplify` in parallel to review the plan.

Reviewers should evaluate testability:
- `@check`: Is the design testable? Are the right behaviors identified? (Review Framework §8)
- `@simplify`: Is the test scope appropriate? Over-testing proposed?

**Merge rules:**
- `@check` safety/correctness findings are hard constraints
- If `@simplify` recommends removing something `@check` flags as needed, `@check` wins
- Note conflicts explicitly

**Review loop (max 3 cycles):**
1. Send plan to both reviewers
2. Merge findings
3. If verdict is ACCEPTABLE from both (or JUSTIFIED COMPLEXITY from `@simplify`): proceed to Phase 6
4. If BLOCK or NEEDS WORK: revise the plan addressing findings, then re-review
5. **Convergence detection:** if reviewers return the same findings as the previous cycle, stop the loop early
6. If still unresolved after 3 cycles: note unresolved blockers and proceed anyway (they will be documented in the PR)

---

## Phase 6: Split into Tasks

Break the approved plan into discrete tasks for `@make`. Each task needs:

| Required | Description                                                                                         |
|----------|-----------------------------------------------------------------------------------------------------|
| **Task** | Clear description of what to implement                                                              |
| **Acceptance Criteria** | Specific, testable criteria (checkbox format)                                                       |
| **Code Context** | Actual code snippets from the codebase, not just file paths                                         |
| **Files to Modify** | Explicit list, mark new files with "(create)"                                                       |
| **Test File** | Path under `data/tests/{logic,serialization,api}/`, e.g. "data/tests/logic/test_change.py (create)" |

Include **Integration Contracts** when a task adds/changes function signatures, APIs, config keys, or has dependencies on other tasks.

Include **Test Design** from Phase 4 when available, attached to the relevant task(s).

**Task size:** ~10-30 minutes each, single coherent change, clear boundaries.

---

## Phase 7: Write Tests

For each task from Phase 6, dispatch `@test` with:
- The task spec (acceptance criteria, code context, files to modify)
- The Test Design section from the plan (if provided)
- The test file path to create (under `data/tests/`, **not** colocated with source)

`@test` writes failing tests and verifies RED with structured failure codes.

**Post-step file gate (MANDATORY):**
Before dispatching `@test`, snapshot the current changed files:
```bash
git diff --name-only > /tmp/pre_test_baseline.txt
```
After `@test` completes, validate only NEW changes:
```bash
git diff --name-only | comm -23 - /tmp/pre_test_baseline.txt > /tmp/test_new_files.txt
```
All new files must match: `data/tests/**/test_*.py`, `assets/tests/**/test_*.py`, `**/test_*.py`, `**/*_test.py`, `**/conftest.py` (new only), `data/tests/files/**`, `**/test_data/**`, `**/test_fixtures/**`.
If any non-matching file appears: discard `@test` output, report violation.

**Decision table — handling `@test` results:**

| Condition | Action |
|-----------|--------|
| `TESTS_READY` + `escalate_to_check: false` | Proceed to Phase 8 |
| `TESTS_READY` + `escalate_to_check: true` | Route tests to `@check` for light review. `@check` diagnoses, caller routes fixes to `@test`. Then proceed. |
| `NOT_TESTABLE` | Route to `@check` for sign-off on justification. If approved, task goes to `@make` without tests. |
| `BLOCKED` | Investigate. May need to revise task spec or plan. |
| Test passes immediately | Investigate — behavior may already exist. Task spec may be wrong. |

**Parallelism:** Independent tasks can have tests written in parallel.
**Constraint:** `@test` must not modify existing conftest.py files (prevents collision during parallel execution).

---

## Phase 8: Implement

Execute each task by dispatching `@make` with:
- The task spec (from Phase 6)
- Relevant code context (actual snippets)
- **Pre-written failing tests and handoff from `@test` (if TESTS_READY)**

`@make` runs in TDD mode when tests are provided:
1. Entry validation: run tests, verify RED, check failure codes match handoff
2. Implement minimal code to make tests pass (GREEN)
3. Regression check on broader area
4. Refactor while keeping green
5. Report RED→GREEN evidence

**Escalation:** If `@make` flags test quality concerns during entry validation:
1. `@make` reports the issue to caller
2. Caller routes to `@check` for diagnosis
3. `@check` reports findings
4. Caller routes to `@test` for fixes
5. Fixed tests return to `@make`

For NOT_TESTABLE tasks, `@make` runs in standard mode.

After all tasks complete, verify overall integration (respect these timeouts — the default 5-minute
window is NOT enough for the full logic suite):

```bash
make audit-all                                                  # ~5 s   — MANDATORY, zero-baseline
./.venv/bin/pytest data/tests/serialization                     # ~5 s
./.venv/bin/pytest data/tests/logic                             # ~6.5 m — request a 15 min timeout
make check-index && make format-tables-check                    # <10 s  — only if concepts/ changed
```

Never run `make e2e` or any `make run-*` duel target in this workflow — they are user-driven only.

Fix any integration issues between tasks.

---

## Phase 9: Final Review

Dispatch `@check` and `@simplify` in parallel to review the full implementation (all changes across all files).

Provide reviewers with:
- The original plan
- The full diff (`git --no-pager diff origin/main...HEAD`)
- The `make audit-all` and test-suite results from Phase 8
- Any decisions or deviations from the plan

**Review loop (max 3 cycles):**
1. Send implementation to both reviewers
2. Merge findings (same precedence rules as Phase 5)
3. If ACCEPTABLE: proceed to Phase 10
4. If issues found: fix them directly (no need to re-dispatch `@make` for small fixes), then re-review
5. **Convergence detection:** same findings twice = stop loop early
6. If unresolved after 3 cycles: document blockers, proceed to PR anyway

---

## Phase 10: Commit, PR, and Wrap Up

### Commit
- Stage all changes
- Write a [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) message summarizing the implementation
- Subject line ≤ 72 chars
- If changes are large/varied, use multiple atomic commits (one per logical unit)

### Draft PR
- `git push -u origin <branch-name>`
- `gh pr create --draft --base main --title "<conventional title>" --body "<execution report>"`
- If `gh auth` was unavailable (Phase 1), skip this step and record it in the summary
- PR body should include:
  - Summary of what was implemented
  - Ticket reference (smarttracking ID)
  - Acceptance criteria checklist (from the ticket)
  - Files changed with brief descriptions
  - TDD summary: X tasks with tests (RED→GREEN), Y tasks NOT_TESTABLE with justifications
  - Verification evidence: `make audit-all` result + test suite results
  - Any test quality escalations and their resolution
  - Unresolved blockers (if any from review loops)
  - Review cycle outcomes

### Ticket Update
- Use `@pm` to update the ticket in the **smarttracking MCP**:
  - Post a note/comment via `smarttracking_update_ticket` with a link to the draft PR
  - Transition the ticket via `smarttracking_transition_ticket` (e.g. to In Review)
- If the ticket description has checkboxes that were addressed, update them via `smarttracking_update_ticket`
- **MCP down?** Use the CLI fallback instead of skipping the update: `python3 scripts/st_transition_ticket.py <ID> resolved` and `python3 scripts/smarttracking_mcp.py update_ticket ticket_id=<N> …` (`scripts/README_tickets.md`)

### Local Summary
- Write `.opencode/workflow-summary.md` in the worktree with:
  - Run timestamp
  - Ticket reference and title
  - Branch and PR link
  - Summary of implementation
  - TDD evidence (RED→GREEN per task, NOT_TESTABLE justifications)
  - Verification evidence (`make audit-all`, test suite)
  - Review outcomes (plan review + final review verdicts)
  - Unresolved items (if any)
  - Files changed

### Final Message
Per `AGENTS.md`, the **last message** of the session must be a git commit message ≤ 2 sentences:
a short subject line (≤ 72 chars), optionally one context sentence. No bullets, no multi-paragraph
body — copy-paste ready for `git commit -m "…"`.

---

## Failure Handling

At any phase, if an unrecoverable error occurs:
1. Write `.opencode/workflow-summary.md` with what was completed and what failed
2. If any code was written, commit it with message `wip: incomplete workflow run for <ticket-id>`
3. If a branch exists with commits, push it and create the draft PR noting it is incomplete
4. Use `@pm` to comment the failure on the ticket, if one exists
5. Stop execution

**Never hang on interactive prompts.** If any command appears to require input, treat it as a failure and follow the above procedure. Always pass `--no-pager` to git and pipe pager-prone commands through `| cat`.
