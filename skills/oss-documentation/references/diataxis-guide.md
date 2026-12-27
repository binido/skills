# Diátaxis Practical Guide

Use [Diátaxis](https://diataxis.fr/) as a compass for organizing and writing
technical documentation — not as a rigid folder quota.

## The four quadrants

Classify a page (or a section within a page) with two questions:

1. **Doing vs. knowing**: is the reader following practical steps, or seeking
   information/understanding?
2. **Learning vs. working**: is the reader studying to acquire familiarity, or
   applying knowledge to finish a concrete task?

| | Studying (acquisition) | Working (application) |
| --- | --- | --- |
| **Doing (practical)** | **Tutorial** — guided lesson | **How-to guide** — task recipe |
| **Knowing (theoretical)** | **Explanation** — context & why | **Reference** — factual lookup |

## Writing rules per quadrant

### Tutorial (learning-oriented)

- Guides a newcomer through a complete, repeatable exercise with a concrete,
  visible result.
- State prerequisites and the target outcome up front; keep every step
  verifiable and reliable.
- Minimize side-explanations and branching options; link to Reference or
  Explanation pages instead.

### How-to guide (goal-oriented)

- Solves one specific real-world problem for a reader who already has basic
  familiarity (for example, "Configure TLS", "Cross-compile for Linux",
  "Migrate from v1 to v2").
- Title around the user's goal, not the internal module name.
- Focus on prerequisites, ordered steps, verification, and relevant caveats; do
  not turn it into a beginner lesson or a full parameter reference.

### Reference (information-oriented)

- Authoritative, austere lookup material: APIs, CLI flags, config keys, error
  codes, data schemas, environment variables.
- Mirror the structure of the software (modules, endpoints, commands, config
  sections) with consistent formatting across entries.
- State exact names, types, defaults, constraints, and side effects. Keep
  tutorials and architectural essays in linked pages.

### Explanation (understanding-oriented)

- Discusses concepts, architecture, design trade-offs, security models, or
  historical context.
- Answers "why does it work this way?" and connects ideas across the system;
  readable away from the keyboard.
- Link out to How-to guides and Reference instead of embedding step-by-step
  procedures.

## Boundary cases

Judge by **how the reader uses the page**, not the topic name:

- **Troubleshooting**: a structured symptom -> cause -> fix lookup table is
  **Reference**; a step-by-step diagnostic procedure is a **How-to guide**.
- **Migration docs**: step-by-step upgrade commands are a **How-to guide**;
  why breaking changes were made is **Explanation**.
- **FAQ**: quick factual Q&A lookup fits **Reference**; conceptual Q&A fits
  **Explanation**.

## When NOT to impose Diátaxis

- **Small repositories**: if a concise `README.md` plus one or two focused files
  in `docs/` serve readers clearly, do not split them into four thin folders.
- **Specialized OSS artifacts**: `CHANGELOG.md`, `SECURITY.md`,
  `CONTRIBUTING.md`, Release Notes, and ADRs have established OSS conventions
  and should keep their native forms (even though ADRs are conceptually close to
  Explanation).
- **Existing docs conventions**: when a project already uses a clear layout or
  docs generator (`mkdocs.yml`, Docusaurus sidebars, mdBook `SUMMARY.md`,
  Sphinx toctrees), apply Diátaxis principles to stop mixing content types on a
  single page rather than breaking existing URLs for pure folder aesthetics.
