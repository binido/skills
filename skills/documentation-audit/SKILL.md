---
name: documentation-audit
description: >-
  Audit existing project documentation (README, docs/, CONTRIBUTING.md,
  SECURITY.md, CHANGELOG.md, release notes) for accuracy, drift, broken links,
  missing images, bad badges, contradictions, duplication, fluff, and missing
  essential docs. Read-only by default; reports severity and source evidence.
  Skip creating or rewriting READMEs (oss-readme), authoring docs
  (oss-documentation), code comment audits (clean-comments), test audits
  (clean-tests), and UI audits (clean-ui).
---

# Documentation Audit

Inspect existing project documentation against the codebase, configuration,
and filesystem to find factual drift, broken assets, structural problems, and
missing essentials — without silently modifying files.

## Scope, precedence, and read-only default

- Explicit user instructions and project rules take priority over this skill.
- **Non-destructive by default**: do not edit, create, or delete files during an
  audit. Apply fixes only when the user explicitly requests editing, and never
  edit files while `mentor` mode is active.
- This skill owns auditing existing project documentation (`README*`, `docs/`,
  `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, release notes, docs nav
  configs). Do not use it to create a README from scratch (`oss-readme`), author
  new documentation suites (`oss-documentation`), audit inline code comments
  (`clean-comments`), audit tests (`clean-tests`), audit application UI
  (`clean-ui`), or summarize branch diffs for MR/PR (`branch-desc`).
- Preserve the project's documentation language when quoting passages or
  proposing replacement wording.

## Epistemic rules

1. **Documentation is the claim, never the proof**: verify claims against source
   code, manifests, schemas, CLI definitions, build/CI configs, and observed
   safe command output. Never treat another Markdown file or a filename alone
   as proof that a feature exists.
2. **Decompose compound claims**: a sentence such as "supports X with A, B, and
   C" contains separate claims. Verify each part independently before calling
   the statement accurate.
3. **Unverifiable is not false**: if a claim cannot be checked in the current
   environment (for example, an external service, an OS-specific installer on a
   different host, live badge availability without network, or closed-source
   downstream behavior), classify it as **Unverifiable** with the reason — never
   report it as incorrect or broken.

## 1. Define scope and inventory documentation

Identify the files in scope (the user's named files, or the repository's
documentation surface: root `README*`, `CONTRIBUTING.md`, `SECURITY.md`,
`CHANGELOG.md`, `ARCHITECTURE.md`, `docs/`, and docs-tool configs such as
`mkdocs.yml`, `book.toml`, `docusaurus.config.*`, or `conf.py`).

Note the project type and maturity so you judge missing documentation
proportionally rather than against a generic enterprise checklist.

## 2. Run mechanical link, image, and badge checks

When Python 3 is available, run this skill's bundled local checker
(`scripts/check_doc_links.py` relative to this skill directory) against the
target repository or files:

```bash
python3 <skill-dir>/scripts/check_doc_links.py <repo-or-file>
```

If Python 3 is unavailable, inspect relative links, image paths, heading
anchors, `<picture>`/`<img>` tags, and badge URLs manually.

The script validates local file targets, images, same-file and cross-file
Markdown heading anchors, placeholder URLs, and GitHub Actions workflow badges
referencing missing `.github/workflows/` files. It stays offline; any external
URLs not verified live must be recorded as unchecked rather than broken.

## 3. Verify claims against source of truth

Consult [references/audit-checklist.md](references/audit-checklist.md) and check
every applicable category across the documents in scope:

- **Behavior and feature accuracy**: trace documented features, defaults,
  endpoints, config keys, environment variables, and limits to actual code.
  Flag behavior mismatches, overstated capabilities, and removed or non-existent
  features.
- **Commands and prerequisites**: verify install commands, CLI flags, build and
  test scripts, and minimum runtime/toolchain versions against manifests,
  scripts, and CI workflows. Run safe, non-destructive verification commands
  (such as `--help`, version/build checks, or doc-link checks) when feasible;
  never execute destructive, production, or credential-modifying steps.
- **Badges and media**: confirm badge targets match the real repository,
  workflows, package names, and license; flag missing assets or light/dark
  theme contrast hazards when observable.
- **Cross-document consistency and duplication**: catch contradictions between
  `README.md`, `docs/`, `CONTRIBUTING.md`, manifests, and CI, plus duplicated
  volatile instructions drifting apart.
- **Structure, navigation, and noise**: flag orphan pages, broken sidebar/nav
  configs, unusable mixed-content walls, unfilled template placeholders, and
  superfluous boilerplate or marketing filler.
- **Unverified claims and real gaps**: highlight unsupported claims (such as
  uncited benchmarks or unbacked compatibility promises) and genuinely needed
  missing docs (for example, broken onboarding or undocumented required env
  vars) — never flag missing optional files merely to satisfy a template.

## 4. Produce the structured audit report

Format findings using [references/report-format.md](references/report-format.md).

Every reported issue **must** include all five fields:

1. **Location**: exact `path:line` (or `path#section` for structural/missing-doc
   findings).
2. **Severity**: `Critical`, `High`, `Medium`, or `Low`.
3. **Problem**: concrete description of what is wrong.
4. **Evidence / Source**: specific code/config `path:line`, manifest field,
   filesystem observation, or command output that proves the issue.
5. **Suggested fix**: specific, minimal action or corrected wording.

Always include two closing sections:

- **Unverifiable claims**: items that could not be confirmed from available
  sources, stating what was checked and what would verify them.
- **Audit scope and limits**: files inspected, checks executed (static/script,
  source inspection, safe commands), and environments/URLs not checked.

## 5. Apply fixes only if explicitly requested

If the user explicitly asks to fix findings (and `mentor` mode is not active):

- Apply only the approved, scoped factual repairs (broken links, outdated
  commands, inaccurate flags, removed feature references).
- For a full README redesign or broad multi-document restructuring, hand off to
  `oss-readme` or `oss-documentation` instead of silently rewriting the entire
  docs suite inside an audit.
- Re-run `scripts/check_doc_links.py` and relevant checks after edits. Never
  commit or push unless explicitly requested.
