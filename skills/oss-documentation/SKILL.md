---
name: oss-documentation
description: >-
  Create, structure, and maintain Open Source technical documentation outside
  the README: user and developer guides, install/build docs, API reference,
  architecture and ADRs, CONTRIBUTING.md, SECURITY.md, CHANGELOG.md, release
  notes, and docs/ hierarchies (using Diataxis where helpful). Skip README
  design (use oss-readme), read-only audits (use documentation-audit), MR/PR
  branch summaries (use branch-desc), and code comments.
---

# OSS Documentation

Author, organize, and maintain durable technical documentation for Open Source
projects of any language or stack, grounded in verified code and adapted to the
repository's existing tooling and conventions.

## Scope and precedence

- Explicit user instructions, repository conventions, and existing docs-tooling
  rules take priority over this skill.
- This skill owns non-README project documentation: `docs/`, user guides,
  developer guides, install/build instructions, API references, architecture
  docs and ADRs, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, and release
  notes.
- Use `oss-readme` for designing or rewriting the root `README`. Use
  `documentation-audit` for read-only verification of existing documentation.
  Use `branch-desc` for MR/PR descriptions and branch summaries. Skip inline
  code comments and source docstrings unless editing docstrings that directly
  generate public API reference.
- While `mentor` mode is active, or when the user asks for an outline or review
  only, stay strictly read-only: propose structure, gaps, and edits without
  modifying files.
- Never alter `LICENSE`, copyright notices, security disclosure contacts, or
  governance policies without explicit user approval. Never commit or push
  unless explicitly requested.

## 1. Discover existing docs, tooling, and conventions

Inspect the repository before proposing or writing files:

- **Existing documentation**: `docs/`, `doc/`, root files (`README.md`,
  `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `ARCHITECTURE.md`), and
  existing ADRs (`docs/adr/`, `docs/decisions/`, `adr/`).
- **Documentation tooling**: `mkdocs.yml`, `docusaurus.config.*`, `conf.py`
  (Sphinx), `book.toml` + `src/SUMMARY.md` (mdBook), `vitepress`, `hugo.toml`,
  `antora.yml`, OpenAPI/Swagger specs, or plain GitHub Markdown.
- **Language and conventions**: preserve the project's documentation language,
  file naming (`kebab-case`, `snake_case`, numbered ADRs), heading style, and
  existing sidebar/nav structure.
- **Prior deliberate structure**: before suggesting file moves, check git
  history (for example, `git log --diff-filter=R -- 'docs/'`) and respect
  intentional prior organizational choices unless the user asks to revisit them.

Adapt to the repository's existing docs system. Never introduce a new static
site generator, build pipeline, or boilerplate directory tree unless the user
explicitly asks for one.

## 2. Derive every fact from source of truth

Source code, manifests, schemas, build scripts, and CI workflows are the source
of truth. Old docs, comments, plans, or filenames are leads, never proof.

- **Trace behavior**: read the actual implementation, CLI parser, route/API
  definitions, config loaders, manifests (`Cargo.toml`, `pyproject.toml`,
  `package.json`, `go.mod`), and CI workflows before stating commands, flags,
  defaults, versions, limits, or error cases.
- **Separate evidence from unknowns**: never invent features, CLI flags,
  environment variables, performance claims, security contacts, or compatibility
  guarantees. If a detail cannot be confirmed from the repository, omit it,
  ask the user, or mark it explicitly as requiring maintainer confirmation.
- **Respect generated documentation**: when API docs or references are produced
  from source annotations or schemas (OpenAPI, rustdoc, Sphinx autodoc,
  TypeDoc), update the maintained source and regenerate via the repository's
  existing command rather than hand-editing generated output. Never claim a file
  is auto-generated unless a verified generator exists.

## 3. Separate audiences and structure pragmatically

- **Separate user docs from developer docs**: end users need installation,
  usage, configuration, and troubleshooting without internal build details;
  contributors need local setup, architecture boundaries, testing, and release
  mechanics without wading through user tutorials.
- **Apply Diátaxis where it helps**: consult
  [references/diataxis-guide.md](references/diataxis-guide.md) when organizing
  `docs/`, diagnosing mixed-content pages, or choosing between Tutorials,
  How-to guides, Reference, and Explanation. Use Diátaxis as a compass to keep
  each page focused on one reader need — never force four empty folders onto a
  small repository or distort specialized files (`CHANGELOG.md`, `SECURITY.md`,
  ADRs).
- **Avoid unnecessary files**: do not create stub files or formal OSS templates
  that the project does not need. Create or split a document only when it solves
  a real navigation, audience, or length problem.
- **Keep a single source of truth**: never copy volatile command lists,
  configuration tables, or setup procedures across multiple docs. Put each
  authoritative detail in one place and link to it from the README or sibling
  pages.

For substantial new docs or multi-file restructures, present a concise outline
or move plan and confirm with the user before reorganizing existing paths.

## 4. Author by document type

Consult [references/oss-doc-types.md](references/oss-doc-types.md) for the
specific structure, invariants, and pitfalls of each OSS artifact:

- User guides and developer documentation
- Installation and build guides
- API Reference
- Architecture documentation and immutable ADRs
- `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, and Release Notes
- `docs/` index and navigation configs

Across every document:

- Match the destination renderer's syntax (GFM by default, or the project's
  reST / AsciiDoc / MDX / MyST / mdBook dialect).
- Write clear, direct technical prose in the project's documentation language.
  Lead with prerequisites and concrete actions for guides; stay austere,
  consistent, and exact for reference material.
- Use safe, realistic examples with clearly marked placeholders and zero real
  secrets. State prerequisites, working directory, and expected outcome for
  documented commands.
- Keep diagrams (Mermaid, ASCII, or existing diagram tools) strictly grounded
  in inspected components and data flows.

## 5. Verify before finishing

Verify proportional to the changes made, and never let a lower check imply a
higher one:

1. **Structural**: every relative link, heading anchor, image path, code fence,
   and docs-tool navigation entry (`mkdocs.yml`, `SUMMARY.md`, sidebar config)
   resolves cleanly, with no broken inbound links after moves.
2. **Factual and command**: re-check modified commands, flags, config keys, and
   API signatures against source code. Run safe, non-destructive build, doc, or
   example commands where available.
3. **Rendered**: if the repo has a local docs build command, run it when
   feasible; otherwise note that rendered output was not checked.

Report the files created or updated, what was verified (and at what level), any
links/navigation configs updated, and any unverified or maintainer-supplied
details left for review.
