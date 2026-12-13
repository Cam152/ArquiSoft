// R5 · Carga constante para las pruebas de confiabilidad (C1 Hot Spare, C3 Cluster y C4 Circuit Breaker, PLAN_P4).
//
// Mantiene VUS usuarios durante DURATION (por defecto 60 usuarios, 3 min) mientras otra persona borra un pod,
// apaga un nodo o detiene un servicio. Cada iteración es un votante que mira las elecciones y los resultados y,
// con probabilidad VOTE_RATIO, inicia sesión y vota:
//   GET  /elections
//   GET  /results/{id}
//   POST /auth/login + POST /votes     (solo VOTE_RATIO de las iteraciones; votantes sembrados con seed.sh)
//
// La pregunta que responde es "¿cuántas peticiones fallaron y durante cuánto tiempo?". Por eso run.sh guarda
// cada petición con su hora (requests.csv.gz, salida csv de k6) y make_charts.py dibuja la tasa de error por
// segundo con la hora de la falla marcada (FAULT_AT, que run.sh anota cuando se le pide).
//
//   p4/perf/run.sh c3_nodo r5-steady.js https://<IP de un nodo>/api
//   p4/perf/run.sh c1_pod   r5-steady.js https://<IP de un nodo>/api VUS=100 DURATION=5m VOTE_RATIO=0
//
// Variables: VUS (60), DURATION (3m), SLEEP (1), VOTE_RATIO (0.2), VOTER_OFFSET (30000: usa los votantes
// 9030001 en adelante, para no chocar con R2), ITER_CAP (300), VOTER_PREFIX (9), VOTER_PASSWORD (123456).
// Los votos los rechaza la saga si el votante ya votó (409): antes de repetir, p4/perf/seed.sh reset.

import http from 'k6/http';
import exec from 'k6/execution';
import { check, sleep } from 'k6';
import { Counter, Rate } from 'k6/metrics';
import { BASE_URL, LABEL, SLEEP } from './lib/common.js';

const VUS = Number(__ENV.VUS || 60);
const DURATION = __ENV.DURATION || '3m';
const VOTE_RATIO = Number(__ENV.VOTE_RATIO ?? 0.2);
const VOTER_OFFSET = Number(__ENV.VOTER_OFFSET || 30000);
const ITER_CAP = Number(__ENV.ITER_CAP || 300);
const PREFIX = __ENV.VOTER_PREFIX || '9';
const PASSWORD = __ENV.VOTER_PASSWORD || '123456';
const JSON_HEADERS = { 'Content-Type': 'application/json' };

// Errores vistos por el usuario: 5xx, timeouts y conexiones rechazadas. Un 409 (ya votó) no cuenta.
const userErrors = new Rate('agora_user_errors');
const votesOk = new Counter('agora_votes_ok');

export const options = {
  scenarios: {
    steady: { executor: 'constant-vus', exec: 'steady', vus: VUS, duration: DURATION, gracefulStop: '15s' },
  },
  thresholds: {
    agora_user_errors: ['rate>=0'],
    'http_req_duration{name:GET /elections}': ['max>=0'],
    'http_req_duration{name:GET /results/{id}}': ['max>=0'],
    'http_req_duration{name:POST /votes}': ['max>=0'],
  },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
  insecureSkipTLSVerify: true,
  setupTimeout: '60s',
  tags: { label: LABEL },
};

export function setup() {
  const res = http.get(`${BASE_URL}/elections`);
  if (res.status !== 200) throw new Error(`GET /elections respondió ${res.status}: ${res.body}`);
  const open = res.json().find((e) => e.status === 'active' || e.is_open) || res.json()[0];
  if (!open) throw new Error('No hay elecciones');
  const detail = http.get(`${BASE_URL}/elections/${open.id}`).json();
  return { electionId: open.id, candidates: (detail.candidates || []).map((c) => c.id) };
}

function record(res, okStatuses) {
  const ok = okStatuses.includes(res.status);
  // status 0 = timeout o conexión rechazada
  userErrors.add(res.status === 0 || res.status >= 500);
  return ok;
}

export function steady(data) {
  const list = http.get(`${BASE_URL}/elections`, { tags: { name: 'GET /elections' } });
  check(list, { 'elections 200': (r) => record(r, [200]) });

  const results = http.get(`${BASE_URL}/results/${data.electionId}`, { tags: { name: 'GET /results/{id}' } });
  check(results, { 'results 200': (r) => record(r, [200]) });

  if (data.candidates.length && Math.random() < VOTE_RATIO && exec.vu.iterationInInstance < ITER_CAP) {
    const n = VOTER_OFFSET + (exec.vu.idInTest - 1) * ITER_CAP + exec.vu.iterationInInstance + 1;
    const document = `${PREFIX}${String(n).padStart(6, '0')}`;
    const login = http.post(`${BASE_URL}/auth/login`, JSON.stringify({ document, password: PASSWORD }), {
      headers: JSON_HEADERS,
      tags: { name: 'POST /auth/login' },
    });
    if (check(login, { 'login 200': (r) => record(r, [200]) })) {
      const ballot = http.post(
        `${BASE_URL}/votes`,
        JSON.stringify({ election_id: data.electionId, candidate_id: data.candidates[n % data.candidates.length] }),
        { headers: { ...JSON_HEADERS, Authorization: `Bearer ${login.json('access_token')}` }, tags: { name: 'POST /votes' } },
      );
      if (check(ballot, { 'vote 201': (r) => record(r, [201, 409]) }) && ballot.status === 201) votesOk.add(1);
    }
  }
  sleep(SLEEP);
}

export function handleSummary(data) {
  const m = (k) => data.metrics[k];
  const reqs = m('http_reqs').values.count;
  const errRate = m('agora_user_errors') ? m('agora_user_errors').values.rate : 0;
  const ep = (name) => {
    const d = m(`http_req_duration{name:${name}}`);
    return d ? { p50_ms: d.values.med, p95_ms: d.values['p(95)'], max_ms: d.values.max } : null;
  };
  const summary = {
    label: LABEL,
    base_url: BASE_URL,
    vus: VUS,
    duration: DURATION,
    vote_ratio: VOTE_RATIO,
    reqs,
    rps: reqs / (data.state.testRunDurationMs / 1000),
    user_error_rate: errRate,
    user_errors: Math.round(errRate * (m('agora_user_errors') ? m('agora_user_errors').values.passes + m('agora_user_errors').values.fails : 0)),
    votes_ok: m('agora_votes_ok') ? m('agora_votes_ok').values.count : 0,
    p95_ms: m('http_req_duration').values['p(95)'],
    endpoints: { elections: ep('GET /elections'), results: ep('GET /results/{id}'), votes: ep('POST /votes') },
  };
  const text =
    `# ${LABEL} · ${BASE_URL} · ${VUS} VUs · ${DURATION}\n` +
    `peticiones ${reqs} · ${summary.rps.toFixed(1)} req/s · p95 ${summary.p95_ms.toFixed(1)} ms\n` +
    `errores vistos por el usuario (5xx, timeout, conexión) ${summary.user_errors} (${(100 * errRate).toFixed(2)} %)\n` +
    `votos aceptados ${summary.votes_ok}\n`;
  const out = __ENV.OUT_DIR || '/out';
  return {
    stdout: text,
    [`${out}/summary.txt`]: text,
    [`${out}/summary.json`]: JSON.stringify({ ...summary, raw: data }, null, 2),
  };
}
