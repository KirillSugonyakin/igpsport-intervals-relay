# Public Contributor and Agent Guide

This repository is a thin relay between iGPSPORT and Intervals.icu. Preserve
the default FIT activity-import behavior when no activity-type override is
configured. Keep the rider-settings path as a transfer-and-verify operation:
Intervals.icu owns rider values and the relay must not estimate, score, or
analyse them.

## Safety rules

- Never commit credentials, API keys, bearer tokens, FIT files, SQLite data,
  upstream configuration, raw API responses, workout descriptions, or user
  identifiers.
- Use synthetic fixtures in tests. Test fixtures must not resemble live user
  records or usable credentials.
- Keep logs status-only. Do not print raw command output or upstream errors.
- Preserve `[skip-igp]` as the only supported workout control marker.
- Do not add automatic remote workout deletion.

## Development checks

Run the offline test suite and Bash syntax checks after code changes. Review
the generated Docker build context whenever compose or container files change.

Report suspected vulnerabilities through the private security-reporting path
described in `SECURITY.md`; do not include sensitive material in public issues.

## Public release maintenance

The public repository is an independently maintained, sanitized copy. Do not
mirror private Git history or automatically publish every private commit.
After a private increment is complete, prepare one reviewed public release:

1. Start from a committed, explicitly selected release source.
2. Export only the approved public files and run the privacy checks.
3. Inspect the public diff for credentials, user data, local paths, internal
   notes, and generated state.
4. Commit and push only the reviewed public branch.

Keep private deployment records and working notes out of this repository.
