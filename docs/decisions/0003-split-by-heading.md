# 0003 — Split pages into heading sections

**Status:** accepted, 2026-12-26

## Context
Answers must cite a specific part of a page. A citation is only useful if it links somewhere a
reader can land: a heading anchor.

## Decision
- Split each page at H2 and H3 headings (H4+ stays inside its parent). Text before the first
  heading is the page intro (anchor `""`).
- Headings are found with markdown-it tokens, so `# comment` lines inside code blocks never split.
- Anchors follow the site's Hugo setting `autoHeadingIDType = "blackfriday"` ("What's next" →
  `what-s-next`), with `-1`, `-2` for repeats and explicit `{#id}` honoured.
- Hugo shortcodes are rendered to plain text **for that page's version**: `skew currentVersion`
  becomes `1.37` on the 1.37 docs; `feature-state feature_gate_name=X` uses the feature-gate
  stage active in that version. `skew currentPatchVersion` becomes `1.37.x` because the exact
  patch number comes from release data we don't fetch.
- Each section's text starts with `Page > H2 > H3` so the heading context is searchable.
- Sections longer than 350 words are split into windows at paragraph boundaries (never inside a
  code block) because the embedding model reads at most 512 tokens. Windows share the anchor.

## Alternatives
- Fixed-size chunks with overlap: simpler, but chunks don't map to a linkable anchor.
- Split at every heading level: more precise anchors, many tiny sections with little context.

## Consequences
- One code block longer than 350 words stays whole (max seen: 1,059 words); the embedder only
  reads its start. Keyword search still sees all of it.
- Go templates in examples (`{{range .items}}`) are kept as-is; they are content, not shortcodes.
