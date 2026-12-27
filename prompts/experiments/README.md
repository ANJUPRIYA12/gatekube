# Prompt experiments

Prompts here are never used by the live system. They exist to test the quality gate.

`writer_worse.md` is a **deliberately worse** writer prompt: it drops the citation rule,
tells the model to use outside knowledge (any version) and to guess instead of refusing.
Run with `WRITER_PROMPT_PATH=prompts/experiments/writer_worse.md`. The gate must block it:
see `scripts/prove_gate_blocks.sh` and `.github/workflows/prove-gate-blocks.yml`.

With the fake model client this proves only the mechanics (the fake client's replies do not
follow the system prompt). The real proof needs a Groq run.
