# README Archetypes by Project Type

Use this guide to adapt section order, hero elements, and install emphasis to
the project's actual shape. Hybrid projects (such as a library that also ships
a CLI) should combine only the elements readers genuinely need.

## 1. Desktop Application

Examples: Rust/Tauri, Electron, Qt, GTK, SwiftUI, Flutter desktop apps.

- **Hero**: clean app icon/logo (if present) + one sharp screenshot or short
  demo showing the real interface in use. Prefer light/dark variants or a frame
  that reads cleanly on both GitHub themes.
- **Positioning**: what problem the app solves and which operating systems
  (macOS, Linux, Windows) and architectures are supported.
- **Install**: prebuilt downloads first (GitHub Releases, Homebrew Cask,
  Flatpak, Winget, AppImage — only what actually exists), followed by required
  OS permissions or signing/quarantine notes if applicable. Put building from
  source in a compact section or link to `docs/` build instructions.
- **Core capabilities**: short, concrete list of primary workflows — avoid
  enumerating every menu item or internal crate/package.
- **Defer to docs**: detailed keyboard shortcuts, plugin APIs, full build
  prerequisites, and packaging internals.

## 2. CLI Tool

Examples: Rust `clap`, Go `cobra`, Python `click`/`typer`, Node `commander`.

- **Hero**: short terminal output block or compact recorded demo (GIF/SVG/Asciinema)
  showing a real command and its output. Skip a banner logo unless one already
  exists.
- **Install**: concise copy-paste commands for real distribution channels
  (`brew`, `cargo install`, `pipx`, `uv tool`, `npm -g`, `go install`, binary
  release), with secondary methods in `<details>` if there are many.
- **Quick start**: 2-3 realistic invocations covering the 80% use case.
- **Usage summary**: compact subcommand or key-flag overview only when small;
  point to `<tool> --help` or `docs/` for exhaustive flag tables.
- **Configuration**: config file path and key environment variables if used,
  linking full schemas to `docs/`.

## 3. Library / Package

Examples: Rust crate, Python package, npm package, Go module.

- **Hero**: usually text-only title + crisp positioning + minimal badges
  (package version, CI, license, docs/MSRV). Skip screenshots unless the library
  produces visual output (charts, TUI, images).
- **Install**: single package-manager command (`cargo add`, `pip install` /
  `uv add`, `npm install`, `go get`) plus minimum language/runtime version.
- **Quick start**: minimal, complete, runnable code example (imports + call +
  output) near the top.
- **Core concepts / API highlights**: only the primary entrypoints or feature
  flags; link full API docs (docs.rs, Read the Docs, pkg.go.dev, `docs/`) rather
  than pasting the full API into the README.
- **Registry check**: remember crates.io, PyPI, and npm render the README
  outside GitHub — avoid broken relative links to repo files if the package
  manifest publishes `README.md` directly.

## 4. Backend / Service

Examples: Python FastAPI/Django, Go/Rust HTTP/gRPC services, workers, self-hosted
servers.

- **Positioning**: what the service does, its primary interface (REST, GraphQL,
  gRPC, queue worker), and deployment model (self-hosted, container, binary).
- **Requirements**: runtime version plus external services actually required
  (PostgreSQL, Redis, S3, message broker).
- **Quick start**: fastest verified local path (for example `docker compose up`
  or local dev command), minimum required environment variables (referencing
  `.env.example` if present), and a verification command (health check or sample
  request).
- **Configuration & deployment**: link to dedicated configuration, deployment,
  and API docs (`docs/`, OpenAPI endpoint) instead of dumping every env var or
  Kubernetes manifest into the README.

## 5. Web Application

Examples: SPA, SSR web app, dashboard, self-hosted web tool.

- **Hero**: one clear screenshot of the live UI (or light/dark pair) plus a
  link to a live demo only if one actually exists and is maintained.
- **Quick start**: local dev setup (install, env setup, dev server command,
  local URL) and production build/deploy pointer.
- **Capabilities**: user-facing features grounded in actual routes/views — avoid
  listing every dependency in a "Tech Stack" badge wall unless contributors need
  to know the runtime requirements.
- **Defer to docs**: full environment matrix, deployment guides, architecture,
  and contributor setup.

## 6. SDK

Examples: API client SDKs, platform integration kits, multi-language wrappers.

- **Positioning**: which API/service and version the SDK targets, plus supported
  runtimes/platforms.
- **Install**: package-manager install snippet.
- **Authentication & quick start**: minimal initialization with safe placeholder
  env var (never real keys) + one end-to-end request/response example.
- **Key conventions**: error handling, pagination/retries, or async support in a
  few lines; link comprehensive reference and migration guides to `docs/`.

## 7. Agent Skill / Skill Collection

Examples: single `SKILL.md` repository or multi-skill plugin repository.

- **Positioning**: what domain the skill(s) cover, compatibility with Agent
  Skills hosts (only list hosts verified as supported), and scope/count if a
  collection.
- **Install and update**: exact commands per supported agent/plugin manager,
  noting any duplicate-install caveats or hook setup if hooks exist.
- **Skill catalog**: compact table linking each skill to its `SKILL.md` with a
  plain one-line purpose statement (and noting manual-only or read-only modes).
- **How to use**: brief trigger/usage examples and collaboration rules if
  multiple skills interact.
- **Contributing / adding skills**: minimal steps only if the repo welcomes
  additions.
