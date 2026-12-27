# Documentation Audit Checklist

Inspect only the categories relevant to the documents in scope. Cite concrete
evidence (`path:line`, manifest entry, or command output) for every finding.

## 1. Behavior mismatch with actual code

- Documented defaults, return values, HTTP routes, status codes, or error
  behavior disagree with implementation.
- Configuration keys, file locations, or environment variable names differ from
  what the code actually reads.
- Supported platforms, OS requirements, or runtime versions (MSRV, Python,
  Node, Go) disagree with manifests (`Cargo.toml`, `pyproject.toml`,
  `package.json`) or CI matrices.

## 2. Non-existent or removed features

- Features, subcommands, CLI flags, plugins, API endpoints, or integrations
  described in docs have no implementation in the codebase.
- Compound feature claims ("supports X with A, B, and C") where one or more
  sub-claims are missing or only partially implemented.
- Deprecated or deleted behavior still presented as current.

## 3. Outdated instructions and commands

- Install commands reference renamed packages, old repository URLs, retired
  branches (`master` vs `main`), or removed scripts/Make targets.
- Quick-start or build commands fail or omit mandatory prerequisites (system
  libraries, environment variables, migrations, services).
- Code examples import renamed symbols, call removed functions, or use outdated
  parameter signatures.

## 4. Broken links and missing images

- Relative links to repository files (`docs/...`, `CONTRIBUTING.md`, `LICENSE`)
  point to moved or non-existent paths.
- Same-file or cross-file `#heading-anchor` links do not match any real heading
  or explicit HTML `id`/`name`.
- Images, screenshots, diagrams, or `<picture>` / `<source>` assets are missing
  or point to broken relative paths.
- Relative links in a package README published to crates.io, PyPI, or npm that
  will break outside GitHub.

## 5. Incorrect or degraded badges

- GitHub Actions badges reference renamed or deleted `.github/workflows/*.yml`
  files or non-existent branches.
- Package registry, docs, or coverage badges point to wrong package names,
  old owner/repo slugs, or placeholder templates (`OWNER/REPO`).
- License badge disagrees with the actual `LICENSE` file.
- Unlinked badge images or excessive vanity badges crowding the header.

## 6. Contradictions between documents

- `README.md` disagrees with `docs/`, `CONTRIBUTING.md`, `CHANGELOG.md`,
  `SECURITY.md`, or package manifests on versions, commands, defaults, or
  supported workflows.
- Release notes or `CHANGELOG.md` contradict git tags or actual shipped changes.

## 7. Duplication of volatile information

- Long install steps, CLI option tables, or environment variable lists copied
  verbatim across `README.md` and `docs/`, creating drift risk.
- Multiple guides repeating the same setup block instead of linking to one
  canonical source.

## 8. Redundant sections and textual clutter

- Unfilled template placeholders (`TODO`, `TBD`, `your-username`, `INSERT_HERE`,
  default boilerplate headings left empty).
- Decorative emoji spam, unsubstantiated marketing hype ("blazingly fast",
  "revolutionary"), or generic "Fork -> Branch -> PR" sections duplicating
  `CONTRIBUTING.md`.
- Stale hand-maintained directory trees or exhaustive dependency lists that add
  maintenance cost without helping users.

## 9. Navigation and structural problems

- Orphan pages inside `docs/` unreachable from the README, `docs/index.md`, or
  docs-tool navigation (`mkdocs.yml`, `SUMMARY.md`, Docusaurus sidebar, Sphinx
  `toctree`).
- Broken navigation config entries referencing deleted or renamed files.
- Severe mixed-content confusion (for example, burying critical quick-start
  steps beneath pages of internal architecture notes, or mixing API reference
  tables into a beginner tutorial without clear headings/links).

## 10. Unsupported or unverified claims

- Performance benchmarks, security guarantees, or compliance claims without
  reproducible evidence, methodology, or source in the repository.
- Claims depending on external services, private infrastructure, or untested
  operating systems — place these in **Unverifiable claims** rather than
  marking them false.

## 11. Missing genuinely necessary documentation

Judge strictly by what this project's users and contributors actually need —
never flag absent files merely for template completeness:

- **Essential gaps worth flagging**: missing install/run steps for the primary
  artifact, undocumented required environment variables or system dependencies
  needed to start/build, missing usage example for a library/CLI, missing
  breaking-change migration notes when a major break shipped, or missing
  license reference when a `LICENSE` file exists.
- **Not a gap by itself**: absence of `CODE_OF_CONDUCT.md`, `ROADMAP.md`,
  `FAQ.md`, or a four-folder Diátaxis tree in a small or single-purpose repo.
