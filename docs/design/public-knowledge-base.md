# Public knowledge base design

Status: current public-release design.

## Goal

Publish the relay's reusable operational knowledge, API research, scientific
reasoning, architecture decisions, and agent guidance without publishing the
private environment or personal training data.

## Audiences

- Cyclists operating the relay need a clear product description, safe setup,
  behavioral guarantees, and troubleshooting guidance.
- Contributors need architecture, state, testing, privacy, and release rules.
- Coding agents need stable instructions plus a map of current, historical,
  and research material.
- Integrators need evidence-labeled API findings and synthetic examples they
  can independently verify.

## Structure

- `guides/` contains current user and operator documentation.
- `reference/` contains evidence-labeled API and behavior references.
- `research/` contains scientific and exploratory work with citations.
- `design/` contains current architectural decisions and invariants.
- `agent-guide/` contains reusable instructions and engineering lessons.
- `history/` contains sanitized plans and decision records. Historical files
  are context, not current operating instructions.

## Publication boundary

Public documents preserve explanations, algorithms, alternatives, evidence
quality, public source links, synthetic examples, and reusable verification
methods. They exclude private hostnames, usernames, local paths, credentials,
raw payloads, live athlete or workout values, deployment targets, private
revision evidence, and machine-specific authentication instructions.

Release-acceptance notes are converted into generic verification playbooks or
historical summaries. Public Git and public dependency revisions may remain
when they help reproducibility.

## Maintenance

Curated public documents live below the private repository's `public/`
overlay. The public exporter copies only its approved runtime allowlist and the
curated documentation tree, then scans the complete result. A public release is
prepared from an explicitly selected committed tag, reviewed as a diff, tested,
and pushed manually.
