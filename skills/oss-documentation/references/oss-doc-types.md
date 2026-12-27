# Open Source Documentation Types

Apply the matching section when creating or updating a specific OSS document.
Always inspect source code, manifests, and existing repo conventions first.

## User Guides

- **Audience**: people installing, configuring, and operating the software.
- **Focus**: real tasks, workflows, configuration, and common failure recovery.
- **Keep out**: internal module layout, contributor git workflow, or build-system
  internals unless users must compile from source.

## Developer Documentation

- **Audience**: contributors and maintainers working on the codebase.
- **Include only verified specifics**:
  - Local environment prerequisites and exact versions (toolchain, DB, services).
  - Exact build, test, lint, type-check, and format commands from `Makefile`,
    `justfile`, `package.json`, `pyproject.toml`, `Cargo.toml`, or CI.
  - High-level codebase map pointing to real entrypoints and module boundaries
    (avoid brittle file-by-file inventories that immediately rot).
  - Debugging, fixture/seed setup, or release-process notes if actually present.

## Installation and Build Guides

- Separate **end-user installation** (prebuilt packages, binaries, containers)
  from **building from source** (compilers, system libraries, build flags).
- List exact prerequisites and supported platforms/OS versions confirmed by
  manifests or CI matrices.
- Include platform-specific differences clearly labeled (macOS, Linux, Windows)
  and end with a short verification command so the reader knows setup succeeded.

## API Reference

- Ground every endpoint, function, class, type, CLI command, or config key in
  the actual implementation or schema.
- Document exact identifiers, parameter names and types, required vs. optional
  status, defaults, constraints, return shape, authentication requirements, and
  error responses/codes.
- Include minimal, realistic request/response or usage examples (no secrets).
- When generated from code or specs (OpenAPI, rustdoc, Sphinx, TypeDoc,
  Protobuf), edit the authoritative source and use the repo's generator rather
  than diverging in hand-edited copies.

## Architecture Documentation and ADRs

### Architecture documentation

- Describe current system boundaries, component responsibilities, key data or
  control flows, external dependencies, and operational constraints.
- Clearly distinguish **current implemented architecture** from **proposed** or
  **planned** changes.
- Verify every component and arrow in a diagram against real code/config.

### Architecture Decision Records (ADRs)

- First inspect whether the repository already has an ADR directory, numbering
  scheme (`0001-...`), and template. Match them.
- If creating the first ADR, keep it concise with: Title, Status and Date,
  Context, Decision, Considered Alternatives (only ones actually evaluated or
  supplied), and Consequences (including trade-offs and risks).
- **Never rewrite history**: treat accepted ADRs as immutable records. When a
  decision changes, add a new ADR that explicitly supersedes the older one and
  link them both ways.
- Never invent evaluated alternatives or mark a draft ADR `Accepted` on your own
  — use `Proposed` unless the user confirms an existing accepted decision.

## `CONTRIBUTING.md`

- Derive every rule from real repository configs: branch naming, commit message
  conventions (e.g., Conventional Commits only if configured), code formatting,
  linters, test commands, and issue/PR templates in `.github/`.
- State how to report bugs, propose changes, run local checks, and open a PR.
- Link to `CODE_OF_CONDUCT.md` or `SECURITY.md` only if those files exist.
- Avoid generic filler instructions ("1. Fork the repo, 2. Create a branch...")
  when the project has concrete contributor setup steps to highlight instead.

## `SECURITY.md`

- Cover: supported versions (verified from release branches/tags or user input),
  how to report a vulnerability privately, and what reporters can expect.
- **Hard guardrail**: never invent a security email address, PGP key, GitHub
  Private Vulnerability Reporting availability, disclosure embargo window, or
  response SLA. If the repository does not already state these, ask the user or
  insert an unmistakably marked placeholder and highlight it in your report.
- Never alter an existing security policy's legal terms, disclosure timelines,
  or reporting channels without explicit user approval.

## `CHANGELOG.md`

- Follow the repository's existing format (or [Keep a Changelog](https://keepachangelog.com/)
  with `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security` if
  starting fresh).
- Derive entries from actual git history, tags, or merged PRs — never guess
  changes.
- Focus on user- and integrator-visible impact, calling out breaking changes
  and required migration steps prominently. Omit internal noise (formatting
  tweaks, routine test refactors) unless user-facing.
- Keep `Unreleased` separate from tagged releases; verify release dates and
  comparison links against actual git tags.

## Release Notes

- Scope strictly to the target version/tag range (`git log <prev>..<curr>`).
- Lead with headline user-visible changes and any breaking changes with concrete
  upgrade steps, followed by categorized notable fixes and improvements.
- Separate shipped changes from planned future work. Verify linked PRs, issues,
  and asset/install instructions before publishing.

## `docs/` Navigation and Index

- Provide a clear `docs/index.md` or `docs/README.md` only when multiple pages
  exist and readers need an entry map (grouping by audience or task).
- Whenever pages are added, renamed, or moved, update the repository's existing
  navigation configuration (`mkdocs.yml`, Docusaurus sidebar, mdBook
  `SUMMARY.md`, Sphinx `toctree`, VitePress config) and every inbound link.
