// k6 load test for POST /ask. RECORDED AI REPLIES ONLY.
//
// The API under test must run with LLM_MODE=recorded (replies replayed from recorded files, no
// Groq calls). Every response is checked: if any reply says llm != "recorded", the test aborts,
// so a load test can never spend the Groq free-tier budget or be mistaken for a quality result.
//
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e RATES=0.5,1 -e STAGE_SECONDS=60 loadtest/k6/ask.js
import http from 'k6/http';
import { check, fail } from 'k6';
import exec from 'k6/execution';
import { QUERIES, VERSIONS, pick } from './queries.js';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const RATES = (__ENV.RATES || '0.5,1').split(',').map(Number);
const STAGE_SECONDS = Number(__ENV.STAGE_SECONDS || 60);
const SUMMARY_FILE = __ENV.SUMMARY_FILE || 'ask-summary.json';

const scenarios = {};
const thresholds = { http_req_failed: ['rate<0.01'] };
RATES.forEach((rate, i) => {
  scenarios[`rate_${String(rate).replace('.', '_')}`] = {
    executor: 'constant-arrival-rate',
    rate: Math.round(rate * 10),
    timeUnit: '10s',
    duration: `${STAGE_SECONDS}s`,
    preAllocatedVUs: Math.max(5, Math.ceil(rate * 10)),
    maxVUs: Math.max(20, Math.ceil(rate * 40)),
    startTime: `${i * (STAGE_SECONDS + 5)}s`,
    tags: { stage: `${rate}rps` },
  };
  thresholds[`http_req_duration{stage:${rate}rps}`] = ['p(95)>=0'];
});

export const options = {
  scenarios,
  thresholds,
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  const res = http.post(
    `${BASE_URL}/ask`,
    JSON.stringify({ question: 'what is a pod', version: 'v1.38' }),
    { headers: { 'Content-Type': 'application/json' }, timeout: '60s' },
  );
  if (res.status !== 200 || res.json('llm') !== 'recorded') {
    fail(`refusing to load test: /ask must run with LLM_MODE=recorded (status=${res.status}, llm=${res.status === 200 ? res.json('llm') : 'n/a'})`);
  }
}

export default function () {
  const body = JSON.stringify({ question: pick(QUERIES), version: pick(VERSIONS) });
  const res = http.post(`${BASE_URL}/ask`, body, {
    headers: { 'Content-Type': 'application/json' },
    tags: { name: 'POST /ask' },
    timeout: '60s',
  });
  check(res, {
    'status 200': (r) => r.status === 200,
    'status field valid': (r) =>
      r.status === 200 && ['answered', 'refused', 'budget_exhausted'].includes(r.json('status')),
  });
  if (res.status === 200 && res.json('llm') !== 'recorded') {
    exec.test.abort('reply was not from recorded AI replies; aborting');
  }
}

export function handleSummary(data) {
  return {
    [SUMMARY_FILE]: JSON.stringify(data, null, 2),
    stdout: `\nsummary written to ${SUMMARY_FILE}\n`,
  };
}
