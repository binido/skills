---
name: clean-ui
description: >-
  Audit or simplify an existing web, desktop, or mobile interface when the user
  asks for a UI audit, cleanup, less clutter, or removal of visual noise or AI
  slop. Skip new designs, routine UI edits, and unrelated bug fixes.
---

# Clean UI

## Establish the baseline

1. Read project instructions and inspect manifests, UI entry points and nearby
   views. Trace how state reaches the screen. Identify the toolkit, shared
   components, design tokens, platform conventions and verification commands.
2. Limit work to the requested screens and user tasks. Check other consumers
   before touching shared code. For an audit alone, report findings without edits.
3. Run the app when possible. Record the steps, data, platform, window size and
   relevant states. Capture screenshots where available. Otherwise document what
   the source or supplied images establish and what remains uncertain.

## Audit the task

Walk the flow from entry to completion. For each candidate, identify who uses
it, when it matters and what would become harder to find, understand or do
without it. Complexity or prominence alone is no reason to remove anything.
Treat design advice, including deslop-ui, as leads to investigate. Project
requirements and native conventions take priority over taste and web defaults.

- **Information.** Compare headings, labels, descriptions, badges, icons and
  metrics. Flag repetition that adds no context. Keep units, accessible names,
  essential instructions, status, errors, warnings and security information.
- **Hierarchy.** Find competing accents, excessive colors, decorative gradients,
  shadows or motion that obscure the next action. Check whether nested cards,
  borders and containers convey grouping or support layout, scrolling or focus.
- **Consistency.** Compare spacing, alignment, control sizes and typography
  with equivalent elements in the product. Account for touch targets and text scaling.
- **Interaction.** Trace crowded forms, menus, toolbars and tables for duplicate
  controls and avoidable steps. Check shortcuts, permissions and narrow layouts.
  A menu command may be the only way to reach an action when the toolbar collapses.

## Decide and edit

- **Clear** findings have evidence that a local fix preserves meaning, behavior
  and access, such as a spacing outlier among equivalent rows. Apply the smallest
  such fixes when cleanup is requested.
- **Debatable** findings involve uncertain purpose or trade-offs. Explain the
  user impact and recommend a change. Obtain approval before acting on these
  findings or making any substantial layout change. Continue independent fixes.
- Reuse existing components and tokens. Preserve product identity, business
  logic, public contracts and useful functionality. Avoid rewrites, replacement
  design systems and unnecessary dependencies.
- Check references, including dynamic registration, resource bundles and
  platform variants. Remove only confirmed unused components, styles, assets
  and related code within scope, including leftovers from the edits.

## Verify and report

Repeat the task under the baseline conditions. Compare before and after for
lost cues, clipping, layout shifts and new friction. Cover relevant platforms,
window sizes and loading, empty, error, disabled and populated states.

Run the relevant build and tests. Verify actions, keyboard navigation, focus
order and visibility, assistive labels, contrast and readability. Fix regressions.
Report changes or audit findings, checks and results, unresolved decisions and
coverage gaps briefly. If you could not inspect the rendered UI, explicitly mark
visual verification as skipped. Commit only on explicit request.
