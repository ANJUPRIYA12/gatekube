// k6 load test for GET /search. No AI model is called by /search.
//
//   k6 run -e BASE_URL=http://127.0.0.1:18080 -e MODE=hybrid_rerank -e RATES=0.5,1,2 \
//          -e STAGE_SECONDS=60 loadtest/k6/search.js
//
// Each rate in RATES is one constant-arrival-rate stage (requests/second), run one after another.
// Results per stage are tagged stage=<rate>rps. The summary is written to SUMMARY_FILE (JSON).
import http from 'k6/http';
import { check } from 'k6';
import { QUERIES, VERSIONS, pick } from './queries.js';

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const MODE = __ENV.MODE || 'hybrid_rerank';
const RATES = (__ENV.RATES || '1,2').split(',').map(Number);
const STAGE_SECONDS = Number(__ENV.STAGE_SECONDS || 60);
const GAP_SECONDS = 5;
const SUMMARY_FILE = __ENV.SUMMARY_FILE || 'search-summary.json';

const scenarios = {};
const thresholds = {};
RATES.forEach((rate, i) => {
  const name = `rate_${String(rate).replace('.', '_')}`;
  // constant-arrival-rate needs an integer rate: express fractional rates per 10 s.
  scenarios[name] = {
    executor: 'constant-arrival-rate',
    rate: Math.round(rate * 10),
    timeUnit: '10s',
    duration: `${STAGE_SECONDS}s`,
    preAllocatedVUs: Math.max(5, Math.ceil(rate * 10)),
    maxVUs: Math.max(20, Math.ceil(rate * 40)),
    startTime: `${i * (STAGE_SECONDS + GAP_SECONDS)}s`,
    tags: { stage: `${rate}rps` },
    gracefulStop: '30s',
  };
  // Sub-metric thresholds make k6 report per-stage numbers in the summary.
  thresholds[`http_req_duration{stage:${rate}rps}`] = ['p(95)>=0'];
  thresholds[`http_req_failed{stage:${rate}rps}`] = ['rate>=0'];
  thresholds[`dropped_iterations{stage:${rate}rps}`] = ['count>=0'];
  thresholds[`iterations{stage:${rate}rps}`] = ['count>=0'];
});
// Global pass/fail lines (informational for local runs; CI may tighten them).
thresholds['http_req_failed'] = ['rate<0.01'];

export const options = {
  scenarios,
  thresholds,
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const q = encodeURIComponent(pick(QUERIES));
  const v = pick(VERSIONS);
  const res = http.get(`${BASE_URL}/search?q=${q}&version=${v}&mode=${MODE}`, {
    tags: { name: 'GET /search' },
    timeout: '30s',
  });
  check(res, {
    'status 200': (r) => r.status === 200,
    'has hits': (r) => r.status === 200 && r.json('hits').length > 0,
  });
}

export function handleSummary(data) {
  return {
    [SUMMARY_FILE]: JSON.stringify(data, null, 2),
    stdout: `\nsummary written to ${SUMMARY_FILE}\n`,
  };
}
