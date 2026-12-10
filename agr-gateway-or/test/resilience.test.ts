// CF4 · Circuit Breaker + Retry. Pruebas del circuito con un reloj simulado y del
// gateway completo contra servicios simulados. No necesitan Docker:
//   node --test test/

import assert from "node:assert/strict";
import { createServer } from "node:http";
import type { Server, ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { after, before, beforeEach, describe, test } from "node:test";
import { createGateway } from "../src/app.ts";
import type { Config } from "../src/config.ts";
import { CircuitBreaker } from "../src/resilience/breaker.ts";
import type { CircuitState } from "../src/resilience/breaker.ts";

// ---------------------------------------------------------------------------
// El circuito, con un reloj que se mueve a mano
// ---------------------------------------------------------------------------

function newBreaker(threshold = 3, resetMs = 10_000) {
  let now = 0;
  const changes: string[] = [];
  const breaker = new CircuitBreaker(
    "Election Service",
    { failureThreshold: threshold, resetTimeoutMs: resetMs },
    (_s, from: CircuitState, to: CircuitState) => changes.push(`${from}->${to}`),
    () => now,
  );
  return { breaker, changes, advance: (ms: number) => (now += ms) };
}

describe("CF4 · circuito", () => {
  test("se abre al llegar al umbral de fallos seguidos", () => {
    const { breaker, changes } = newBreaker(3);
    for (let i = 0; i < 2; i++) {
      assert.ok(breaker.tryAcquire());
      breaker.recordFailure("timeout");
    }
    assert.equal(breaker.currentState, "closed");
    assert.ok(breaker.tryAcquire());
    breaker.recordFailure("timeout");
    assert.equal(breaker.currentState, "open");
    assert.deepEqual(changes, ["closed->open"]);
  });

  test("un éxito reinicia la cuenta de fallos", () => {
    const { breaker } = newBreaker(3);
    breaker.tryAcquire();
    breaker.recordFailure("refused");
    breaker.tryAcquire();
    breaker.recordFailure("refused");
    breaker.tryAcquire();
    breaker.recordSuccess();
    breaker.tryAcquire();
    breaker.recordFailure("refused");
    assert.equal(breaker.currentState, "closed");
    assert.equal(breaker.snapshot().consecutive_failures, 1);
  });

  test("abierto rechaza sin llamar hasta que pasa el tiempo de espera", () => {
    const { breaker, advance } = newBreaker(1, 10_000);
    breaker.tryAcquire();
    breaker.recordFailure("timeout");
    assert.equal(breaker.tryAcquire(), false);
    assert.equal(breaker.retryAfterSeconds(), 10);
    advance(9_000);
    assert.equal(breaker.tryAcquire(), false);
    assert.equal(breaker.retryAfterSeconds(), 1);
    assert.equal(breaker.snapshot().rejected_total, 2);
  });

  test("semiabierto deja pasar una sola llamada de prueba", () => {
    const { breaker, advance } = newBreaker(1, 10_000);
    breaker.tryAcquire();
    breaker.recordFailure("timeout");
    advance(10_000);
    assert.equal(breaker.tryAcquire(), true, "la llamada de prueba sale");
    assert.equal(breaker.currentState, "half_open");
    assert.equal(breaker.tryAcquire(), false, "otra llamada mientras tanto se rechaza");
  });

  test("si la prueba sale bien se cierra; si falla se vuelve a abrir", () => {
    const ok = newBreaker(1, 1_000);
    ok.breaker.tryAcquire();
    ok.breaker.recordFailure("timeout");
    ok.advance(1_000);
    ok.breaker.tryAcquire();
    ok.breaker.recordSuccess();
    assert.equal(ok.breaker.currentState, "closed");
    assert.deepEqual(ok.changes, ["closed->open", "open->half_open", "half_open->closed"]);

    const bad = newBreaker(1, 1_000);
    bad.breaker.tryAcquire();
    bad.breaker.recordFailure("timeout");
    bad.advance(1_000);
    bad.breaker.tryAcquire();
    bad.breaker.recordFailure("timeout");
    assert.equal(bad.breaker.currentState, "open");
    assert.equal(bad.breaker.tryAcquire(), false);
    assert.deepEqual(bad.changes, ["closed->open", "open->half_open", "half_open->open"]);
  });
});

// ---------------------------------------------------------------------------
// El gateway completo con circuitos y reintentos activos
// ---------------------------------------------------------------------------

type Mode = "ok" | "error" | "hang";

class Fake {
  server: Server;
  calls = 0;
  mode: Mode = "ok";
  body: unknown = {};

  constructor() {
    this.server = createServer((req, res) => {
      req.resume();
      this.calls += 1;
      if (this.mode === "hang") return; // nunca responde
      if (this.mode === "error") return send(res, 503, { detail: "caído" });
      send(res, req.method === "POST" && req.url?.startsWith("/voters") ? 200 : 200, this.body);
    });
  }

  async start(): Promise<string> {
    await new Promise<void>((r) => this.server.listen(0, "127.0.0.1", r));
    return `http://127.0.0.1:${(this.server.address() as AddressInfo).port}`;
  }

  stop(): Promise<void> {
    this.server.closeAllConnections();
    return new Promise((r) => this.server.close(() => r()));
  }
}

function send(res: ServerResponse, status: number, body: unknown): void {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json");
  res.end(JSON.stringify(body));
}

const ELECTION = {
  id: 1,
  name: "Elección 2026",
  is_open: true,
  candidates: [
    { id: 1, number: 1, name: "Ana Torres" },
    { id: 2, number: 2, name: "Luis Herrera" },
  ],
};

const THRESHOLD = 3;
const RESET_MS = 400;
const TIMEOUT_MS = 300;

const auth = new Fake();
const election = new Fake();
const voter = new Fake();
const vote = new Fake();
const results = new Fake();
let gateway: Server;
let base = "";
let voterPaths: string[] = [];
const logs: string[] = [];

before(async () => {
  auth.body = { valid: true, voterId: 7 };
  election.body = ELECTION;
  vote.body = { status: "recorded" };
  results.body = { counts: { "1": 2 } };
  // El Voter Service simulado registra qué rutas recibe (marcar y desmarcar).
  voter.server.removeAllListeners("request");
  voter.server.on("request", (req, res) => {
    req.resume();
    voter.calls += 1;
    voterPaths.push(req.url ?? "");
    send(res, 200, { status: "ok" });
  });

  const cfg: Config = {
    port: 0,
    authUrl: await auth.start(),
    electionUrl: await election.start(),
    voterUrl: await voter.start(),
    voteUrl: await vote.start(),
    resultsUrl: await results.start(),
    auditUrl: "http://127.0.0.1:1",
    adminApiKey: "admin-key",
    serviceApiKey: "service-key",
    corsOrigins: [],
    upstreamTimeoutMs: TIMEOUT_MS,
    maxBodyBytes: 1024 * 1024,
    breakerFailureThreshold: THRESHOLD,
    breakerResetMs: RESET_MS,
    retryMax: 2,
    retryBaseMs: 10,
  };
  gateway = createGateway(cfg, (m) => logs.push(m));
  await new Promise<void>((r) => gateway.listen(0, "127.0.0.1", r));
  base = `http://127.0.0.1:${(gateway.address() as AddressInfo).port}`;
});

after(async () => {
  gateway.closeAllConnections();
  await new Promise<void>((r) => gateway.close(() => r()));
  await Promise.all([auth, election, voter, vote, results].map((s) => s.stop()));
});

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Espera a que el circuito pase a semiabierto y lo cierra con una llamada buena. */
async function healAll(): Promise<void> {
  for (const s of [auth, election, voter, vote, results]) s.mode = "ok";
  await sleep(RESET_MS + 20);
  await fetch(`${base}/elections`);
  await fetch(`${base}/results/1`);
  await castVote();
}

function castVote(): Promise<Response> {
  return fetch(`${base}/votes`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer jwt-ok" },
    body: JSON.stringify({ election_id: 1, candidate_id: 2 }),
  });
}

async function timed(url: string): Promise<{ status: number; ms: number; res: Response }> {
  const started = performance.now();
  const res = await fetch(url);
  await res.arrayBuffer();
  return { status: res.status, ms: performance.now() - started, res };
}

beforeEach(async () => {
  await healAll();
  for (const s of [auth, election, voter, vote, results]) s.calls = 0;
  voterPaths = [];
  logs.length = 0;
});

describe("CF4 · gateway con circuitos", () => {
  test("lecturas: reintenta un 503 pasajero y el usuario recibe 200", async () => {
    let n = 0;
    election.server.removeAllListeners("request");
    election.server.on("request", (req, res) => {
      req.resume();
      election.calls += 1;
      n += 1;
      if (n === 1) return send(res, 503, { detail: "reiniciando" });
      send(res, 200, [ELECTION]);
    });
    try {
      const res = await fetch(`${base}/elections`);
      assert.equal(res.status, 200);
      assert.equal(election.calls, 2, "un intento fallido y un reintento");
    } finally {
      election.server.removeAllListeners("request");
      election.server.on("request", (req, res) => {
        req.resume();
        election.calls += 1;
        if (election.mode === "hang") return;
        if (election.mode === "error") return send(res, 503, { detail: "caído" });
        send(res, 200, election.body);
      });
    }
  });

  test("tras el umbral de fallos responde 503 con Retry-After sin llamar al servicio", async () => {
    election.mode = "error";
    for (let i = 0; i < THRESHOLD; i++) {
      const r = await fetch(`${base}/elections`);
      assert.equal(r.status, 503, "el 503 del servicio llega tal cual");
      assert.equal(r.headers.get("retry-after"), null, "todavía no es el circuito el que responde");
    }
    const callsWhenOpened = election.calls;
    const res = await fetch(`${base}/elections`);
    assert.equal(res.status, 503);
    assert.ok(Number(res.headers.get("retry-after")) >= 1);
    assert.match(((await res.json()) as { detail: string }).detail, /no está disponible/);
    assert.equal(election.calls, callsWhenOpened, "con el circuito abierto no sale ninguna llamada");
    assert.ok(logs.some((l) => l.includes('"circuit":"Election Service"') && l.includes('"to":"open"')));
  });

  test("con un servicio colgado, el circuito abierto responde de inmediato", async () => {
    election.mode = "hang";
    const slow = [];
    for (let i = 0; i < THRESHOLD; i++) slow.push(await timed(`${base}/elections`));
    for (const r of slow) {
      assert.equal(r.status, 502);
      assert.ok(r.ms >= TIMEOUT_MS - 20, `sin circuito se espera el tiempo máximo (${r.ms.toFixed(0)} ms)`);
    }
    const fast = await timed(`${base}/elections`);
    assert.equal(fast.status, 503);
    assert.ok(fast.ms < 50, `con el circuito abierto responde enseguida (${fast.ms.toFixed(0)} ms)`);
  });

  test("cuando el servicio vuelve, la llamada de prueba cierra el circuito", async () => {
    election.mode = "error";
    for (let i = 0; i < THRESHOLD; i++) await fetch(`${base}/elections`);
    assert.equal((await fetch(`${base}/elections`)).status, 503);

    election.mode = "ok";
    await sleep(RESET_MS + 20);
    assert.equal((await fetch(`${base}/elections`)).status, 200, "la llamada de prueba sale y funciona");
    assert.equal((await fetch(`${base}/elections`)).status, 200);
    assert.ok(logs.some((l) => l.includes('"to":"half_open"')));
    assert.ok(logs.some((l) => l.includes('"from":"half_open"') && l.includes('"to":"closed"')));
  });

  test("/admin/circuits muestra el estado de cada circuito", async () => {
    election.mode = "error";
    for (let i = 0; i < THRESHOLD; i++) await fetch(`${base}/elections`);
    const res = await fetch(`${base}/admin/circuits`, { headers: { "X-API-Key": "admin-key" } });
    assert.equal(res.status, 200);
    const { circuits } = (await res.json()) as { circuits: { service: string; state: string; retry_after_s: number }[] };
    const e = circuits.find((c) => c.service === "Election Service")!;
    assert.equal(e.state, "open");
    assert.ok(e.retry_after_s >= 1);
    assert.equal((await fetch(`${base}/admin/circuits`)).status, 401, "sin llave no se ve");
  });

  test("saga: con el circuito del Vote Service abierto responde 503 y compensa", async () => {
    vote.mode = "error";
    for (let i = 0; i < THRESHOLD; i++) await castVote();
    const voteCalls = vote.calls;
    voterPaths = [];

    const res = await castVote();
    assert.equal(res.status, 503);
    assert.match(((await res.json()) as { detail: string }).detail, /no quedó registrado/);
    assert.equal(vote.calls, voteCalls, "el voto no salió del gateway");
    assert.deepEqual(voterPaths, ["/voters/mark-voted", "/voters/unmark-voted"], "se desmarca: el votante puede volver a votar");
  });

  test("las escrituras no se reintentan", async () => {
    vote.mode = "error";
    await castVote();
    assert.equal(vote.calls, 1, "POST /votes con 503 sale una sola vez");
  });
});
