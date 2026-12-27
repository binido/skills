---
name: oss-readme
description: >-
  Create, rewrite, or visually polish a project's README as its public Open
  Source entrypoint. Use when drafting a new README, overhauling structure,
  visual hierarchy, badges, screenshots, light/dark theme media, or quick-start
  flow. Skip non-README docs (use oss-documentation), read-only audits or claim
  checks (use documentation-audit), application UI cleanup, and code comments.
---

# OSS README

Craft a project README that reads like a mature Open Source maintainer wrote it:
scannable, grounded in verified code, visually restrained, and fast from first
glance to first working result.

## Scope and precedence

- Explicit user instructions, repository conventions, and package-registry
  README rules take priority over this skill.
- This skill owns root and localized `README` files (`README.md`, `README.*.md`).
  Use `oss-documentation` for `docs/`, guides, API references, ADRs,
  `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, and release notes. Use
  `documentation-audit` for read-only verification or auditing of existing docs.
- While `mentor` mode is active, or when the user asks for suggestions only,
  stay strictly read-only: return an outline, critique, or draft excerpts
  without modifying repository files.
- Never commit, push, or publish changes unless explicitly requested.

## 1. Inspect the project before writing

Read repository evidence before drafting a single heading:

- **Manifests and build files**: `Cargo.toml`, `pyproject.toml`, `package.json`,
  `go.mod`, `Makefile`, `justfile`, Dockerfiles, CI workflows, release configs.
- **Entrypoints and public surface**: CLI argument parsers, exported modules or
  types, HTTP routes, desktop app entrypoints, or `SKILL.md` catalogs.
- **Existing docs and assets**: current `README*`, `LICENSE`, `CONTRIBUTING.md`,
  `SECURITY.md`, `CHANGELOG.md`, `docs/`, and existing logos, banners, or
  screenshots.

Record five facts before outlining:

1. **Documentation language**: preserve the project's existing README language
   (and localized toggle pattern if present). Switch or add languages only when
   requested.
2. **Project identity and authorship**: keep the project's established name,
   logo, tone, credits, and license attribution intact. Do not overwrite author
   voice with generic templates.
3. **Project archetype**: classify as desktop app, CLI, library, backend/service,
   web app, SDK, Agent Skill, or a hybrid (for example, library + CLI).
4. **Verified capabilities and commands**: trace every feature claim, flag,
   prerequisite, runtime version, and install command to actual code or config.
   Do not infer behavior from filenames or dependency lists.
5. **Target renderers**: GitHub is primary, plus any registry that renders the
   README (crates.io, PyPI, npm, pkg.go.dev) where relative links or GitHub-only
   HTML may degrade.

## 2. Adapt structure to the project

Choose sections that serve this project's reader rather than filling a fixed
template. Consult [references/project-archetypes.md](references/project-archetypes.md)
for section priorities across desktop apps, CLIs, libraries, backends, web apps,
SDKs, and Agent Skills.

Design a clean reader path from top to bottom:

1. **Identity and positioning**: title (or existing logo), concise one- or
   two-sentence description of what the project does and for whom, plus only
   high-signal badges if helpful.
2. **Immediate proof of value**: one representative screenshot, short demo,
   minimal runnable code snippet, or terminal output — matched to the archetype.
   Skip visuals for small libraries where a 5-line code block communicates more.
3. **Installation and quick start**: put the shortest working path near the top.
   State prerequisites, copy-pasteable commands, and expected output or how to
   confirm success. Preserve all supported install, activation, and update paths;
   group secondary platforms or package managers under clearly labeled
   `<details>` blocks rather than deleting them.
4. **Core usage or capabilities**: show the primary workflow, key commands, or
   main configuration points concisely.
5. **Navigation to deeper documentation**: link to `docs/`, `CONTRIBUTING.md`,
   `SECURITY.md`, `CHANGELOG.md`, and `LICENSE` instead of duplicating their
   contents.

Omit sections that add no verified value to this repository (such as Roadmap,
FAQ, Architecture, Tech Stack, Directory Tree, Star History, or generic
"Fork -> Branch -> PR" blocks when `CONTRIBUTING.md` exists or the project is
small). Keep deep reference tables, long troubleshooting guides, and maintainer
runbooks out of the README; move or link them to dedicated docs (using
`oss-documentation` if new docs need to be authored).

## 3. Refine visual hierarchy and prose

Apply [references/visual-and-gfm.md](references/visual-and-gfm.md) for layout,
media, badge hygiene, and GitHub Flavored Markdown syntax.

- **Light and dark themes**: ensure logos, diagrams, and screenshots remain
  legible on both GitHub light and dark backgrounds. Use `<picture>` with
  `prefers-color-scheme` sources when separate variants exist; avoid raw dark
  text on transparent backgrounds.
- **Badges with restraint**: include only accurate, actively maintained signals
  (such as CI status, published package/release version, license, or minimum
  runtime) with consistent style and meaningful link targets. Remove broken,
  placeholder, redundant, or vanity badges.
- **Media discipline**: use descriptive `alt` text, control display width so
  images stay scannable, and never hide critical instructions solely inside
  images.
- **Zero visual noise and AI filler**:
  - Remove decorative emojis from headings, feature bullets, and badges unless
    the project intentionally uses them as part of its established style.
  - Cut marketing filler ("revolutionary", "blazingly fast" without benchmark
    proof, "seamless", "elevate your workflow", "batteries-included" clichés)
    and filler transitions ("Welcome to...", "In today's fast-paced world...").
  - Write concrete, literal sentences that state what the software actually
    does, its real constraints, and how to run it.
  - Keep tables narrow and scannable; avoid nested `<details>` blocks, repeated
    horizontal rules, and giant walls of centered HTML.

## 4. Verify before finishing

A README update is not complete until you verify:

1. **Accuracy**: every command, flag, file path, version constraint, and feature
   claim matches the repository's actual source, manifests, and workflows.
2. **Links and media**: all relative links, heading anchors, image paths, and
   badge targets resolve cleanly; no placeholder URLs (`OWNER/REPO`,
   `your-org`) remain.
3. **Install completeness**: every supported installation or setup path has its
   prerequisites and required steps intact. Run a safe representative command
   where feasible; state clearly what could not be executed (such as platform-
   specific installers or live GitHub rendering).
4. **Preservation**: existing license terms, author credits, required legal or
   project notices, and documentation language remain intact unless the user
   explicitly asked to change them.

Summarize what changed, which facts or commands were verified against the
codebase, and any gaps (such as missing screenshots or unverified platform
installers) that need maintainer input.
