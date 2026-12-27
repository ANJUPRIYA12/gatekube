# 0002 — Index docs at pinned commits

**Status:** accepted, 2026-12-26

## Context
Branches move. If the docs change under us, eval scores change and nobody can tell why.

## Decision
`config/sources.yaml` pins one 40-character commit per version (v1.38 = `main`,
v1.37 = `release-1.37`, v1.36 = `release-1.36`). Fetch uses plain `git fetch --depth 1
--filter=blob:none` + sparse checkout of `content/en/docs/{concepts,tasks,setup}` (and the
feature-gate files, used only to resolve feature stages). No API token needed.

## Alternatives
- Always use the branch head: fresh, but not reproducible.
- GitHub API / tarballs: needs auth for rate limits, downloads the whole repo.

## Consequences
- Every result names the commits it came from. Moving a pin is a reviewed change, and in
  phase 4 the update poller is what proposes new pins.
