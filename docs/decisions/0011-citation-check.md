# 0011 — Citation check: deterministic rules first, then a small model

**Status:** accepted, 2026-12-26

## Context
"Check that the citations exist, match the version and support the statement." Existence and
version are facts we can check exactly; support needs language understanding.

## Decision
1. Split the answer into statements (sentences / bullet lines; `e.g.`-style abbreviations
   protected; a lead-in line ending in `:` is merged with the next line).
2. Deterministic check (free, exact): every statement has at least one `[n]`; every `n` is
   one of the sections given to the writer; every cited section's version equals the
   requested version. Any problem fails the check **without calling the checker model**.
3. Only then the checker model (`openai/gpt-oss-20b`) sees each statement with the text of
   just the sections it cites, and must return strict JSON
   `{"statements":[{"i":0,"supported":true,"reason":"..."}]}`. One unsupported statement
   fails the check. Unparseable or incomplete JSON also fails it (`checker_invalid`).

## Alternatives
- Model-only check: spends budget on failures a regex finds, and a model can "approve" a
  citation number that doesn't exist.
- Let unsupported statements be dropped instead of failing: gives partial answers that
  look complete; the brief prefers refusing.
- Natural-language inference model on CPU: possible later; adds memory to the 512 MB box.

## Consequences
- The checker's judgement is only as good as a 20B model with trimmed section text; long
  sections are cut to fit ~2,000 tokens, so true support may be cut off (false refusal).
  The eval's `false_refusal_rate` measures this.
- Version mismatch cannot normally happen (search filters by version) — the rule is a guard
  against future bugs, and it is tested.
