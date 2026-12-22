---
name: clean-tests
description: >
  Prunes bloated, redundant, and low-value tests in any language: removes
  leftover tmp tests, change-detector and tautological checks, and folds
  same-branch duplicates into table-driven tests without losing behavioral
  coverage. Use when asked to clean, prune, audit, or shrink tests, or before
  opening a PR/MR after heavy changes.
---

# Prune and Audit Tests

## Why

Bloated test suites slow down CI, break on valid refactors, add review noise,
and pollute agent context windows in future sessions. This skill removes checks
that guard no real behavior and consolidates duplicates while preserving
contract and invariant protection.

Criteria for durable vs ephemeral tests live in `test-style`.

## Scope

Default to test files touched on the current branch (or paths explicitly named
by the user). Do not sweep the entire repository unless asked.

## Workflow

1. **Establish baseline.** Run the target tests before editing to record their
   starting state (and note any configured coverage threshold).
2. **Collect candidates.** Inspect test files in scope and classify findings
   using the categories below.
3. **Confirm borderline cuts.** Remove unambiguous junk directly (leftover `tmp`
   files, assertion-less tests, exact same-branch copies). When deletions are
   large or a test might guard a historical bug, present a short candidate list
   for user confirmation first.
4. **Apply edits.** Delete junk, fold homogeneous copies into table-driven /
   parameterized tests, and rewrite brittle checks around public seams when the
   underlying contract matters.
5. **Verify.** Re-run tests (and coverage checks if configured) after edits.

## What to prune

- **Leftover temporary tests.** Files under `**/tests/tmp/**`, `**/test/tmp/**`,
  `**/__tests__/tmp/**`, `**/spec/tmp/**`, or named `*_tmp_test.*`,
  `*.tmp.test.*`, `*.tmp.spec.*`. Delete them and any empty `tmp` folder. If one
  guards an uncovered durable contract, move a targeted test to the main suite.
- **Dead and skipped checks.** Tests guarding deleted code paths, unconditional
  skips without justification (`skip`, `#[ignore]`, `@Disabled`), forgotten
  `.only`, or assertion-less tests.
- **Change-detector and tautological tests.** Private method or internal call
  order assertions without an external contract; source-text string matching;
  mocks asserting only what they were configured to return; expected values
  recomputed by copying production logic; hollow assertions (`assert True`,
  bare `is not None` where exact output matters).
- **Same-branch parameter spam.** Multiple near-identical tests hitting the same
  production branch with arbitrary values. Drop redundant equivalence-class
  examples and fold meaningful boundaries/variants into a parameterized test
  (keeping positive and negative cases separate).
- **Cross-layer duplicates.** Repeating the full unit-test branch matrix at the
  API or E2E layer when lower layers already cover the logic and the upper layer
  only needs wiring and contract verification.
- **Framework and glue checks.** Tests verifying plain field assignment,
  standard library serialization with no custom logic, or third-party guarantees.

## What to keep

- Regression tests for real bugs (especially non-obvious edge cases or linked
  defects).
- Auth, role, ownership, default-deny, and route-level guard wiring checks.
- Calculations, money, transactions, data integrity, and state transitions.
- Unique integration seams (routing, filters, DB queries, external contracts).
- Never lower or bypass CI coverage thresholds to delete tests. If pruning drops
  below the gate, stop and report it to the user.

## Reporting

Do not commit unless explicitly asked.

Summarize concisely:

- before/after counts of test files, cases, and lines;
- 2-3 concrete examples of what was removed or folded and why;
- any borderline tests left for the user to decide;
- test run (and coverage, if checked) result.
