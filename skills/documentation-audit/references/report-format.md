# Audit Report Format and Severity Rubric

Present audit results cleanly so maintainers can triage high-impact accuracy
bugs before cosmetic or structural polish.

## Severity levels

| Severity | Criteria | Typical examples |
| --- | --- | --- |
| **Critical** | Directly breaks onboarding, causes data loss/security risk, or documents completely wrong destructive/security procedures. | Install or run command fails for all users; wrong env var/flag breaks startup; misleading security/permission instruction; broken build command in primary quick start. |
| **High** | Materially misleads users or integrators about real behavior or capabilities. | Documented feature/endpoint/flag does not exist or was removed; wrong default value or API signature; contradiction between README and code/manifest on supported versions; broken link to primary docs or missing hero screenshot. |
| **Medium** | Impairs navigation, accuracy on secondary paths, or maintainability. | Broken secondary link or heading anchor; stale badge pointing to deleted workflow; duplicated config table drifting between two docs; orphan page missing from docs nav; missing genuinely needed prerequisite or build note. |
| **Low** | Clarity, hygiene, or minor polish with low failure risk. | Redundant boilerplate section; marketing fluff or emoji clutter; minor formatting or heading-hierarchy issue; stale cosmetic detail. |

## Claim verification statuses

When auditing a feature list or set of specific claims, use explicit statuses:

- **Confirmed**: directly backed by inspected source code, config, or command output.
- **Mismatch**: implementation exists, but behavior, default, flag, or signature differs.
- **Removed / Not found**: no implementation exists in the codebase.
- **Partial / Overstated**: only part of a compound claim is implemented, or scope is exaggerated.
- **Unverifiable**: cannot be confirmed from available files or safe local checks (not treated as an error).

## Report template

Omit empty severity groups rather than padding with "None". Every finding must
keep all five fields (`Location`, `Severity`, `Problem`, `Evidence`,
`Suggested fix`).

```markdown
# Documentation Audit Report

## Summary

- **Scope**: <files/directories audited>
- **Findings**: <N> total (<c> Critical, <h> High, <m> Medium, <l> Low)
- **Unverifiable claims**: <u>

## Findings

### [Critical] <Short issue title>

- **Location**: `README.md:42`
- **Severity**: Critical
- **Problem**: Quick start invokes `app serve --port 8080`, but the CLI binary is named `mytool` and has no `--port` flag (`--listen` is used instead).
- **Evidence**: `Cargo.toml:2` (`name = "mytool"`); `src/cli.rs:18-26` defines `--listen <ADDR>`.
- **Suggested fix**: Replace `app serve --port 8080` with `mytool serve --listen 127.0.0.1:8080`.

### [High] <Short issue title>

- **Location**: `docs/configuration.md:15`
- **Severity**: High
- **Problem**: ...
- **Evidence**: ...
- **Suggested fix**: ...

## Unverifiable Claims

| Location | Claim | Why unverifiable | How to verify |
| --- | --- | --- | --- |
| `README.md:12` | "Works on Windows 11" | Audited on macOS; no Windows CI job found in `.github/workflows/` | Test on Windows or inspect release CI matrix |

## Audit Scope and Limits

- **Files inspected**: <list>
- **Checks run**: <static link script, source inspection, safe commands run>
- **Not verified**: <external HTTP links, live badges, untested OS/runtime targets>
```
