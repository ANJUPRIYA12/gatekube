# 0023 — Demo hosting: Vercel (site) + Render (API) + Neon (Postgres), all free plans

**Status:** proposed (deploy needs the user's sign-ups), 2026-12-26

## Context
The brief fixes the providers and the zero-cost rule. The API is a Docker image with two CPU
models; the index needs Postgres with pgvector.

## Decision
- Neon Free: Postgres with pgvector, 1 GB per project, scales to zero after 5 min idle
  (verified from Neon's docs source). The index is built from a laptop once, not on Render.
- Render free web service from `render.yaml` (Docker, `/healthz`, `autoDeploy: false`, secrets
  `DATABASE_URL` and `GROQ_API_KEY` as `sync: false`). Free instances sleep when idle and have
  512 MB (unverified: render.com was not reachable).
- Vercel Hobby: the static Next.js site. Recommended: Vercel rewrites `/api/*` to the API, so the
  browser stays same-origin and the API needs no CORS headers.
- The Quality page is built from result files in `eval/results/`; it shows only numbers from
  files and labels fake/recorded results "NOT A QUALITY RESULT".

## Alternatives
- One host for everything (e.g. a single VM): no free option with enough RAM that fits the brief.
- Supabase for Postgres: also free with pgvector, but the brief names Neon.

## Consequences
- Cold starts on both Render (sleep) and Neon (scale to zero): the first question is slow; the
  site's loading message says so.
- Whether the API fits in 512 MB is decided by phase 1's measured benchmark, not assumed.
