-- Model-call bookkeeping (phase 2). Applied by gatekube.llm.ledger.migrate_llm; idempotent.

-- Calls made per UTC day, model and purpose ("demo" 40 / "tests" 60 of Groq's 100/day).
CREATE TABLE IF NOT EXISTS llm_budget (
    day     date NOT NULL,
    model   text NOT NULL,
    purpose text NOT NULL,
    used    int  NOT NULL DEFAULT 0,
    PRIMARY KEY (day, model, purpose)
);

-- Saved replies, keyed by sha256(model, messages, params). Reused replies cost no budget.
CREATE TABLE IF NOT EXISTS llm_cache (
    key        text PRIMARY KEY,
    model      text NOT NULL,
    reply      jsonb NOT NULL,
    source     text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
