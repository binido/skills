# Visual Presentation and GitHub Flavored Markdown

Use this reference when crafting visual hierarchy, media, badges, and Markdown
syntax in `README.md`.

## Light and dark mode on GitHub

GitHub renders READMEs in both light and dark themes. Assets that assume a white
background often disappear or look harsh in dark mode.

### Preferred pattern: `<picture>` with `prefers-color-scheme`

Use `<picture>` when separate light and dark asset files exist in the repo:

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/logo-light.svg">
  <img alt="Project name" src="docs/assets/logo-light.svg" width="320">
</picture>
```

The `<img>` fallback ensures renderers that ignore `<picture>` (such as package
registries or local previewers) still show a valid image with useful `alt` text.

### Alternative: single theme-safe asset

If the project only has one logo or screenshot, do not invent missing theme
variants. Instead:

- Check whether dark lines/text sit on a transparent background (if so, flag
  the contrast issue for the maintainer or recommend adding a dark variant or
  subtle background frame).
- For screenshots of a GUI app, prefer a crisp window capture over a giant raw
  desktop screenshot, and set explicit `width` when full-resolution images blow
  up vertical space.

### Deprecated fragments

GitHub previously supported `#gh-dark-mode-only` and `#gh-light-mode-only` URL
fragments. Preserve them if an existing repo uses them and they still work,
prefer `<picture>` for new markup, and note that fragments do not work on
non-GitHub renderers.

## Badge hygiene

Badges belong only when they provide live, verifiable status that helps a reader
evaluate or use the project.

**High-signal badges (typically 0-4 max):**

- CI / build status (pointing to an actual existing workflow in `.github/workflows/`)
- Latest release or package registry version (crates.io, PyPI, npm, pkg.go.dev)
- License (matching the actual `LICENSE` file)
- Documentation link or minimum supported runtime (e.g., MSRV, Python version)

**Cut or avoid:**

- Broken badges, placeholder slugs (`OWNER/REPO`), or workflows that no longer exist
- Vanity or noisy counters (repo size, lines of code, last commit, visitor hits,
  social follow counts, "Made with Love", "PRs Welcome" clutter)
- Static "tech stack" badge walls listing every dependency
- Mixed badge styles (align `style=flat` or `style=flat-square` consistently)

Every badge should wrap a useful link target (the CI workflow, registry page, or
`LICENSE` file), not an unlinked image or raw SVG URL.

## Screenshots, demos, and diagrams

- Place one strong visual near the top only when seeing the interface or output
  immediately clarifies the project.
- Always write descriptive `alt` text explaining what the image shows (not
  `screenshot.png` or `image`).
- Never store critical setup steps, commands, or architecture constraints solely
  inside an image.
- Use GitHub Mermaid blocks (` ```mermaid `) only when a compact diagram
  clarifies relationships faster than prose, and verify it stays readable in
  both light and dark GitHub themes (avoid hardcoding dark text colors or bright
  light-only fills).

## GFM and GitHub-specific syntax rules

- **Heading hierarchy**: one `#` H1 for the project name (or logo header), then
  logical `##` and `###` levels without skipped jumps.
- **Code fences**: always tag languages (`bash`, `rust`, `python`, `toml`,
  `json`, `yaml`) and keep copyable commands free of leading `$ ` prompts unless
  mixing commands with inline output.
- **Collapsible sections (`<details>`)**: great for secondary OS/package-manager
  install paths or optional configs. Always leave a blank line after
  `</summary>` and before `</details>` so Markdown renders inside the block:

```markdown
<details>
<summary>Install from source</summary>

```bash
cargo install --path .
```

</details>
```

  Keep shared prerequisites outside `<details>`, and never nest `<details>`
  blocks.
- **GitHub Alerts (`> [!NOTE]`, `> [!WARNING]`, `> [!CAUTION]`)**: use sparingly
  for genuine warnings (breaking changes, security caveats, platform limits).
  Note that non-GitHub renderers (PyPI, npm, crates.io) display them as plain
  blockquotes.
- **Tables**: keep columns concise (3-4 columns max) so they do not force awkward
  horizontal scrolling on narrow screens. Move multi-line examples out of table
  cells.
- **Package registry portability**: if `Cargo.toml`, `pyproject.toml`, or
  `package.json` publishes `README.md` to crates.io, PyPI, or npm, note that
  relative links (`docs/guide.md`, `assets/demo.png`) may break on the registry
  page unless absolute repository URLs are used or the build tool rewrites them.

## Anti-slop editorial filter

Before finalizing, cut every instance of typical generated-README clutter:

- **Buzzword openings**: "modern", "next-generation", "powerful", "lightweight",
  "blazingly fast" (without cited benchmarks), "seamless", "production-ready"
  (unsubstantiated), "unlock", "supercharge", "delightful".
- **Emoji clutter**: emojis prefixing every heading (`## 🚀 Quick Start`,
  `## ✨ Features`, `## 📦 Installation`) or every bullet (`✅`, `🔥`, `⚡`).
- **Template filler sections**: empty or generic `Roadmap`, `FAQ`,
  `Acknowledgments`, `Directory Structure` trees that go stale immediately, or
  boilerplates repeating `git fork / branch / commit / push` when
  `CONTRIBUTING.md` exists.
- **Redundant summaries**: introductory "Overview" paragraphs that merely repeat
  the tagline, or "Key Features" lists that restate every item already shown in
  Usage.
- **Unverified claims**: fabricated performance percentages, user counts, or
  compatibility checkmarks not backed by CI or code.
