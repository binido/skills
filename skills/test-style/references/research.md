# Durable and Ephemeral Tests: Primary Sources

Foundations behind `test-style` and `clean-tests`. Guidelines for selecting and
scoping tests, not a rigid test-count quota.

## Durable tests: behavior over implementation

- **Test behavior through the public interface.** Behavior-preserving refactors
  should not break tests. Assert internal interactions only when the external
  effect is itself a requirement (e.g., cache hit vs expensive store, no double
  charge). [Google: Test Behavior, Not Implementation, Andrew Trenk, 2013](https://testing.googleblog.com/2013/08/testing-on-toilet-test-behavior-not.html).
- **Avoid change-detector tests.** Tests mirroring internal steps or call order
  without an independent requirement fail on valid refactors without proving
  correctness. Rewrite them around observable contracts or delete them.
  [Google: Change-Detector Tests Considered Harmful, Alex Eagle, 2015](https://testing.googleblog.com/2015/01/testing-on-toilet-change-detector-tests.html).
- **Balance regression protection with resistance to refactoring.** Per Vladimir
  Khorikov (*Unit Testing Principles, Practices, and Patterns*), test value
  rests on four pillars: protection against regressions, resistance to
  refactoring, fast feedback, and maintainability. Zero resistance to
  refactoring yields negative net value.
- **One test per behavior, not per method or per assert.** Related checks of one
  outcome (status, key fields, side effect) belong together.
  [Google: Test Behaviors, Not Methods, Erik Kuefler, 2014](https://testing.googleblog.com/2014/04/testing-on-toilet-test-behaviors-not.html).
- **Choose layers by incremental confidence.** Do not duplicate the full unit
  branch matrix at higher layers. Integration tests prove wiring that lower
  layers cannot (route registration, serialization, DB queries).
  [Ham Vocke: The Practical Test Pyramid, 2018](https://martinfowler.com/articles/practical-test-pyramid.html).
- **Prefer local clarity over heavy deduplication (DAMP).** A test should read
  self-contained without intricate generic helpers or branching validation
  logic. [Software Engineering at Google, Chapter 12](https://abseil.io/resources/swe-book/html/ch12.html).
- **Coverage reveals gaps, not quality.** Chasing percentage targets creates
  maintenance noise. [Google: Code Coverage Best Practices, 2020](https://testing.googleblog.com/2020/08/code-coverage-best-practices.html).
- **Authorization deserves targeted tests.** OWASP recommends unit and
  integration checks for default-deny, role rules, and ownership because route
  misconfiguration is easy to miss.
  [OWASP: Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html#create-unit-and-integration-test-cases-for-authorization-logic).

## Ephemeral tests: differing test lifetimes

- **Characterization and scaffolding tests.** Michael Feathers (*Working
  Effectively with Legacy Code*) noted that tests have different lifetimes: some
  last years, others hours. Scaffolding and characterization tests lock down
  legacy behavior or migration parity during a transition, then get deleted or
  replaced with clean contract tests so they do not freeze old internals.
- **Preventing AI test slop.** Coding agents bloat suites because they lack a
  disposable verification channel and optimize for visible green test counts. A
  dedicated `tmp` folder inside the test tree (keeping fixture access) paired
  with a deterministic cleanup hook gives agents fast verification without
  polluting the repository.
