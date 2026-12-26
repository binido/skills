---
name: clean-tests
description: >
  Prunes or audits bloated, redundant, and low-value tests in any language:
  removes leftover task tmp tests, change-detector and tautological checks, and
  folds same-branch duplicates into table-driven tests without losing behavioral
  coverage. Use only when asked to clean, prune, audit, or shrink tests. Do not
  auto-run on MR/PR description requests; stay read-only on audit requests or
  while mentor mode is active.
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
by the user). Do not expand scope to unrelated test suites unless asked.
Explicit user instructions and project rules take priority.

If the user requested an audit/review only — or while `mentor` mode is active —
stay strictly read-only: report candidates and recommendations without editing
or deleting any files.

## Workflow

1. **Establish baseline.** Run the target tests before editing to record their
   starting state (and note any configured coverage threshold).
2. **Collect candidates.** Inspect test files in scope and classify findings
   using the categories below. If audit-only or `mentor` is active, stop here
   and report findings.
3. **Confirm borderline cuts.** Remove unambiguous junk directly (leftover
   task-created `tmp` files, empty/stub tests, exact same-branch copies). Never
   delete pre-existing user temporary files or borderline tests without
   confirmation; present a short candidate list for user approval first.
4. **Apply edits.** Delete confirmed junk, fold homogeneous copies into
   table-driven / parameterized tests, and rewrite brittle checks around public
   seams when the underlying contract matters.
5. **Verify.** Re-run tests (and coverage checks if configured) after edits.

## What to prune

- **Leftover temporary tests created for the task.** Files under
  `**/tests/tmp/**`, `**/test/tmp/**`, `**/__tests__/tmp/**`, `**/spec/tmp/**`,
  or named `*_tmp_test.*`, `*.tmp.test.*`, `*.tmp.spec.*` created during the
  work. Delete them and any empty `tmp` folder created for them; ask before
  removing pre-existing user files. If one guards an uncovered durable contract,
  move a targeted test to the main suite.
- **Dead and unjustified skipped checks.** Tests guarding deleted code paths,
  unjustified skips (`skip`, `#[ignore]`, `@Disabled` with no valid reason or
  condition), forgotten `.only`, or truly empty / assertion-less tests.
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
- Justified skips for external services, hardware, or platform limits
  (`skipif`, conditional `t.Skip`, documented `#[ignore = "..."]`, `@Disabled`
  with reason).
- Valid tests that verify behavior indirectly through helper functions rather
  than inline `assert` calls.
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
