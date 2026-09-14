# Public Knowledge Base Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish the relay's reusable documentation, research, design history, and agent knowledge through the sanitized public-release workflow.

**Architecture:** Curated public documents live under `public/docs` in the private migration branch. The exporter maps that tree to `docs/`, validates every emitted file, and produces the standalone public repository without private Git history.

**Tech Stack:** Markdown, Python 3 public exporter and pytest, Bash release checks, Git.

**Spec:** `public/docs/design/public-knowledge-base.md`

## Global Constraints

- Keep private `main` untouched; work only in the isolated public-release worktree and public repository.
- Never publish credentials, raw payloads, live user data, private endpoints, local user paths, or private deployment evidence.
- Preserve useful reasoning, public citations, algorithms, synthetic examples, and historical design context.
- Clearly label current guidance, research, and historical artifacts.
- Run the complete offline suite, Bash syntax checks, link checks, and public-tree privacy scan before pushing.

---

### Task 1: Make curated documentation part of the export contract

**Files:**
- Modify: `scripts/export_public_repo.py`
- Modify: `tests/test_public_export.py`

**Interfaces:**
- Consumes: tracked files below `public/docs/` at an approved release tag.
- Produces: the same relative paths below `docs/` in the exported tree.

- [x] Add a fixture document below `public/docs/` and assert that export places it below `docs/`.
- [x] Run the focused test and confirm it fails because the exporter omits the document.
- [x] Add prefix mapping for `public/docs/` while retaining the private `docs/` exclusion.
- [x] Run the focused exporter tests and confirm they pass.

### Task 2: Publish current guides and architecture

**Files:**
- Modify: `public/README.md`
- Create: `public/docs/README.md`
- Create: `public/docs/guides/configuration.md`
- Create: `public/docs/guides/synchronization.md`
- Create: `public/docs/guides/rider-settings.md`
- Create: `public/docs/guides/operations.md`
- Create: `public/docs/design/architecture.md`
- Create: `public/docs/design/state-and-reliability.md`

**Interfaces:**
- Consumes: implemented behavior in the private README and shipped scripts.
- Produces: current operator and contributor documentation linked from the public README.

- [x] Rewrite the README around the user problem, three data flows, scope, and safe quick start.
- [x] Add focused guides for configuration, synchronization, rider settings, and operations.
- [x] Document scheduler, health, identity, privacy, and state invariants.
- [x] Check every command and default against `.env.example`, Compose, and `sync-loop.sh`.

### Task 3: Publish research and reference material

**Files:**
- Create: `public/docs/reference/igpsport-intervals-api-reference.md`
- Create: `public/docs/research/integration-capability-study.md`
- Create: `public/docs/research/rider-zone-conversion.md`

**Interfaces:**
- Consumes: private API reference and spike documents.
- Produces: evidence-labeled, cited public research with synthetic examples only.

- [x] Preserve public sources, evidence classifications, supported contracts, alternatives, and known unknowns.
- [x] Replace live-probe wording with anonymized observed-behavior labels and remove environment details.
- [x] Remove obsolete control-marker conclusions and align the reference with current `[skip-igp]` behavior.
- [x] Scan examples for user-derived IDs, dates, profile values, descriptions, and credentials.

### Task 4: Publish reusable agent and implementation knowledge

**Files:**
- Create: `public/docs/agent-guide/engineering-guide.md`
- Create: `public/docs/agent-guide/release-checklist.md`
- Create: `public/docs/history/README.md`
- Create: sanitized documents below `public/docs/history/designs/` and `public/docs/history/plans/`.

**Interfaces:**
- Consumes: private agent notes, specifications, implementation plans, and acceptance lessons.
- Produces: reusable engineering context clearly separated from current user guidance.

- [x] Consolidate machine-specific agent notes into portable safety and workflow guidance.
- [x] Preserve historical task decomposition and decision rationale with a historical banner.
- [x] Convert private release evidence into a generic preflight, migration, rollback, and acceptance checklist.
- [x] Update `public/AGENTS.md` to route agents through the knowledge-base index.

### Task 5: Verify and publish

**Files:**
- Modify: `.public-export-manifest.json` only through a fresh export.
- Modify: public repository files produced by the reviewed export.

**Interfaces:**
- Consumes: committed and tagged sanitized source tree.
- Produces: reviewed public `main` commit.

- [x] Run focused exporter and public-asset tests.
- [x] Run the complete offline pytest suite and Bash syntax checks.
- [ ] Export from the selected public tag into an empty staging directory.
- [ ] Run privacy, forbidden-file, placeholder-secret, and relative-link checks on the staged tree.
- [ ] Review the full public diff, commit it, push it, and verify the remote revision.
