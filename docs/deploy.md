# Deploying the live demo (Neon + Render + Vercel, free plans)

Nothing in this repository deploys anything by itself. These are the steps for **you** to
follow when you decide to go live. Every service below is used on its free plan only.

## 0. Sign-ups you must do yourself, before any deploy

| Service | What for | Plan |
|---|---|---|
| **Groq** (console.groq.com) | the API key for real answers (`GROQ_API_KEY`) | free tier |
| **Neon** (neon.com) | Postgres + pgvector for the live index | Free |
| **Render** (render.com) | runs the API Docker image | Free web service |
| **Vercel** (vercel.com) | the Next.js site (Ask + Quality pages) | Hobby |

GitHub is already needed for the repository and Actions. No credit card should be needed for
these plans; if any sign-up asks for one or offers a trial of a paid plan, stop and decline.
Never paste keys into chat or commit them: each key goes only into that provider's dashboard
(or GitHub → Settings → Secrets for `GROQ_API_KEY` in Actions).

## Free-plan facts and how they were checked

Checked on **2026-12-26**. The build environment could not reach render.com, vercel.com,
neon.com or console.groq.com (blocked by its network policy), so only Neon could be checked,
through Neon's own docs source on GitHub. Everything marked **unverified** comes from
memory or the brief: check it on the official page before relying on it.

| Fact | Status | Source |
|---|---|---|
| Neon Free: $0/month; 100 projects; 100 CU-hours per project per month; 1 GB Postgres storage per project (20 GB total); 5 GB egress per project per month, after which the compute is suspended (HTTP 402) until next period; compute scales to zero after 5 min inactivity (cannot disable); up to 2 CU | verified | github.com/neondatabase/website `content/docs/introduction/plans.md` (main @ 7f4434e), source of neon.com/docs/introduction/plans |
| Neon supports pgvector via `CREATE EXTENSION IF NOT EXISTS vector;` | verified | same repo, `content/docs/extensions/pgvector.md` |
| Render Blueprint fields `type: web`, `runtime`, `plan: free`, `autoDeploy` | verified | github.com/render-examples/fastapi `render.yaml` (official Render example) |
| Render free web service: 512 MB RAM, sleeps after ~15 min without traffic, first request after sleep takes up to about a minute, ~750 free instance hours/month | **unverified** | https://render.com/docs/free (not reachable from here) |
| Render Blueprint fields `dockerfilePath`, `dockerContext`, `healthCheckPath`, `region: singapore`, `envVars[].sync: false`; Render routes to the port in `PORT` | **unverified** | https://render.com/docs/blueprint-spec (not reachable) |
| Vercel Hobby: free, for personal non-commercial use; builds Next.js with Root Directory `web` | **unverified** | https://vercel.com/docs/plans/hobby (not reachable) |
| Vercel can include files outside the Root Directory (`../eval/results`) in the build | **unverified** | Vercel project settings → Root Directory |
| Groq free tier: 10 requests/min, 100/day, 8,000 tokens/min, 200,000 tokens/day per model | from the brief (26 Dec 2026), **unverified here** | https://console.groq.com/docs/rate-limits — also read the `x-ratelimit-*` reply headers |

Consequences for this project:
- **512 MB (Render, unverified):** the API loads two small ONNX models on CPU. Whether it fits
  in 512 MB is what phase 1's `gatekube bench` measures in a `--memory 512m` container; use that
  measured number, not a guess. If it does not fit, the demo cannot run on Render free.
- **Sleeping (Render, unverified):** the first question after idle is slow. The site's loading
  message says so. Do not add a keep-alive pinger: it would burn free hours and is against the
  spirit of the free plan.
- **Neon 1 GB:** the index holds ~5,200 distinct section texts with 384-dim vectors (from the
  phase 1 index report). Its size on disk was **not measured**; check
  `SELECT pg_size_pretty(pg_database_size(current_database()));` after loading and keep it under
  1 GB.
- **Neon scale-to-zero:** the first query after 5 idle minutes waits for the compute to start.

## 1. Neon (database)

1. Create a project (Free plan). Pick the region closest to your Render region.
2. Copy the connection string (it includes `sslmode=require`).
3. Enable pgvector (the app's migration also runs this): `CREATE EXTENSION IF NOT EXISTS vector;`
4. Load the index from your machine (one time; downloads docs + models, embeds on your CPU):
   ```bash
   DATABASE_URL='<neon connection string>' uv run gatekube fetch
   DATABASE_URL='<neon connection string>' uv run gatekube index
   ```
   Put the URL in your shell only for this command (or in `.env`, which is git-ignored).

## 2. Render (API)

1. Render → New → Blueprint → pick this repository. It reads `render.yaml`
   (service `gatekube-api`, Docker, free plan, health check `/healthz`, `autoDeploy: false`).
2. Fill the two secrets when asked (they are `sync: false`, so never stored in git):
   `DATABASE_URL` (Neon string) and `GROQ_API_KEY`. Leaving `GROQ_API_KEY` empty runs the fake
   client: answers are then labelled as demo replies, never quality results.
3. Deploy, then check `https://<service>.onrender.com/healthz` returns `{"status":"ok"}`.
4. Budgets: the demo uses at most 40 Groq calls per model per day (`LLM_DAILY_BUDGET_DEMO`);
   when they are used up the site shows the best matching sections without a written answer.

## 3. Vercel (site)

1. Vercel → Add New Project → import this repository. Set **Root Directory** to `web`
   (framework: Next.js). Keep "include files outside the root directory" enabled so the build
   can read `../eval/results` (the Quality page data).
2. Environment variables (Production):
   - Recommended, no CORS needed: `API_PROXY_TARGET=https://<service>.onrender.com` and
     `NEXT_PUBLIC_API_URL=/api`. The site forwards `/api/*` to the API (Next.js rewrite).
   - Or call the API directly: `NEXT_PUBLIC_API_URL=https://<service>.onrender.com`. This needs
     the API to send CORS headers for the Vercel origin, which `src/gatekube/api.py` does not
     do yet.
3. Deploy. The build runs `scripts/copy-quality.mjs`, which copies the newest retrieval and
   answer result files from `eval/results/` into the Quality page. With none, the page says
   "Not measured yet". Results from the fake client carry a "NOT A QUALITY RESULT" banner.

The Quality page updates when Vercel rebuilds, e.g. after `full-eval.yml` commits a finished
80-question run to `eval/results/` on `main`.

## Costs

All four plans are free. Possible ways to incur cost, all avoided by default: upgrading a plan,
adding a card and buying credits (Neon AI Gateway, Groq paid tier), or Render paid instances.
Do none of these.
