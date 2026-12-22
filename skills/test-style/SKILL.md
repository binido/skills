---
name: test-style
description: >
  Targeted testing policy for any language: separate durable tests in the main
  suite from ephemeral tests in a tmp folder inside tests that are deleted when
  done. Use whenever writing or editing tests (unit, integration, API, E2E) or
  verifying compatibility, migrations, or rare edge cases with code. Use
  clean-tests to prune an existing bloated suite.
---

# Targeted and Ephemeral Tests

A test in the repository is a long-term asset that humans and agents will read,
maintain, and run in CI for years. A one-off check for a hypothesis or backward
compatibility is disposable scaffolding that does not belong in the permanent
suite.

Before writing any check, classify it into one of three buckets.

## Three buckets

### 1. Durable test (main suite)

Add to the permanent suite only when the test stays valuable six months from now
and survives refactoring:

- new or changed public contract (function, class, API endpoint, CLI, event);
- regression test for a real bug (reproduces the exact failure mode);
- critical invariants: auth and roles, resource ownership, money, data
  integrity, state transitions, middleware/guard wiring on a route.

### 2. Ephemeral test (`tmp` inside the test directory)

Write to a temporary file when you need confidence right now, but keeping the
test long-term would add noise or create a change-detector:

- backward-compatibility or parity checks during a refactoring or migration
  (characterization / differential tests);
- hypothesis probes while debugging a bug before the root cause is clear;
- rare internal branches, unusual data combinations, or intermediate
  implementation steps.

### 3. No new test

Skip writing a test when the check:

- hits the same production branch as an existing test with arbitrary new inputs;
- pins internal implementation without an external contract (private call order,
  reading source text for string matches, mocks asserting on themselves);
- re-tests language, framework, or library guarantees;
- computes expected values by duplicating the code under test (tautology);
- covers trivial copy, formatting, or mechanical glue with no new behavioral
  risk.

## Durable tests: selection and shape

Before adding a durable test, answer three questions:

1. Which requirement or real regression does it guard?
2. What broken behavior makes it fail?
3. Why do existing tests miss that failure?

If there is no clear answer, do not add a durable test. Extend an existing test
when one already covers that seam.

- **Test observable behavior through a public seam.** Behavior-preserving
  refactors must not break tests. Assert on mocks or call counts only when the
  external side effect is itself the contract (e.g., no double charge, event
  emission, transaction boundary).
- **Same branch is not a new test.** Before adding a variant, confirm production
  code actually branches on that difference. Pick meaningful boundaries, roles,
  and state transitions.
- **One test per behavior.** Do not split one scenario into separate tests per
  assertion: verify status, key response fields, and observable side effects
  together.
- **Use table-driven / parameterized tests for homogeneous variants.** Match the
  stack idiom: `pytest.mark.parametrize`, `test.each` / `it.each`, Go
  table-driven tests, JUnit `@ParameterizedTest`, Rust macros/loops, xUnit
  `[Theory]`. Give cases descriptive names.
- **Separate happy paths from failure paths.** Never merge them with an
  `is_valid` flag and `if/else` branching inside the test. For API endpoints,
  keep positive and negative parameterized tests in separate functions; split
  independent contracts into their own functions.
- **Pick the narrowest layer that catches the risk.** Do not repeat the full
  unit-test matrix at the API or E2E layer. Test shared auth, 404, and
  pagination centrally when identical; on a specific endpoint test its unique
  roles, ownership, filters, and guard wiring.
- **Respect project gates.** Keep the configured CI coverage threshold; if it
  drops, report it explicitly rather than lowering settings or adding hollow
  tests for percentage points.

## Ephemeral tests: `tmp` protocol

1. **Where to put them.** Place temporary tests in a `tmp` directory inside the
   project's test root: `tests/tmp/`, `test/tmp/`, `__tests__/tmp/`,
   `spec/tmp/`, `src/test/.../tmp/`. This preserves project fixtures,
   `conftest.py`, import aliases, and runner config.
   If tests are colocated with source code and no test directory exists (e.g.,
   Go or colocated JS/TS), use `<pkg>/tmp/` or an explicit temp filename:
   `*_tmp_test.*`, `*.tmp.test.*`, `*.tmp.spec.*`.
2. **How to run them.** Run only your temporary file or `tmp` directory for a
   tight feedback loop.
3. **Cleanup before finishing.** Once verified:
   - if a real long-term contract or regression surfaced, write a targeted
     durable test in the main suite;
   - delete all temporary test files;
   - remove the `tmp` directory if created for this task and now empty.
4. **Zero leftovers.** Never leave temporary tests in git, the working tree, or
   a PR/MR.

## Pre-handoff checklist

A task is not done until every item holds:

1. Every new or edited durable test passes the three-question gate and adds no
   same-branch duplicates.
2. No leftover `.only`, unconditional `.skip` / `#[ignore]` / `@Disabled`,
   assertion-less tests, or tautological `assert True` checks.
3. All temporary tests in `tmp` and `*_tmp_test.*` / `*.tmp.test.*` files are
   deleted, and any empty `tmp` directory is removed.
4. Relevant durable tests pass **after** deleting temporary tests.

Do not prune unrelated legacy tests during a feature or fix task — use
`clean-tests` for that.

Primary sources and rationale: [references/research.md](references/research.md).
