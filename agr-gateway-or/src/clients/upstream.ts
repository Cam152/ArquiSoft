// Cliente HTTP genérico hacia los servicios internos, con tiempo máximo y, desde el
// Prototipo 4, con circuit breaker y reintentos (CF4, src/resilience/breaker.ts).
// Distingue los casos que la saga del voto trata distinto:
//   - el servicio respondió (con cualquier código)          -> UpstreamResponse
//   - no aceptó la conexión (caído, nombre no resuelve)     -> UpstreamError "refused"
//     La petición nunca llegó: es seguro asumir que no hizo nada.
//   - no respondió a tiempo                                 -> UpstreamError "timeout"
//   - la conexión se cortó a mitad de camino                -> UpstreamError "unreachable"
//     En estos dos últimos no se sabe si alcanzó a procesar la petición.
//   - el circuito del servicio está abierto                 -> CircuitOpenError ("refused")
//     La petición ni siquiera salió del gateway: igual que un rechazo.

import { HttpError } from "../http.ts";
import type { CircuitBreaker, RetryPolicy } from "../resilience/breaker.ts";

export interface UpstreamResponse {
  status: number;
  contentType: string;
  body: Buffer;
}

export type FailureKind = "refused" | "timeout" | "unreachable";

export class UpstreamError extends Error {
  readonly kind: FailureKind;
  readonly service: string;

  constructor(kind: FailureKind, service: string, cause?: unknown) {
    super(`${service}: ${kind}`, { cause });
    this.kind = kind;
    this.service = service;
  }
}

/** El circuito del servicio está abierto: la petición no se envió. */
export class CircuitOpenError extends UpstreamError {
  readonly retryAfterSeconds: number;

  constructor(service: string, retryAfterSeconds: number) {
    super("refused", service);
    this.message = `${service}: circuito abierto`;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/**
 * Error público cuando un servicio no está disponible: 503 con Retry-After si el
 * circuito está abierto, 502 si el servicio no respondió.
 */
export function unavailableError(service: string, err: UpstreamError): HttpError {
  if (err instanceof CircuitOpenError) {
    return new HttpError(503, `El ${service} no está disponible en este momento. Intenta de nuevo en unos segundos.`, {
      "Retry-After": String(err.retryAfterSeconds),
    });
  }
  return new HttpError(502, `El ${service} no responde`);
}

const REFUSED_CODES = new Set(["ECONNREFUSED", "ENOTFOUND", "EAI_AGAIN", "EHOSTUNREACH"]);

function errorCode(err: unknown): string | undefined {
  let current: unknown = err;
  for (let depth = 0; depth < 4 && current && typeof current === "object"; depth++) {
    const code = (current as { code?: unknown }).code;
    if (typeof code === "string") return code;
    current = (current as { cause?: unknown }).cause;
  }
  return undefined;
}

export interface UpstreamRequest {
  service: string;
  url: string;
  method?: string;
  headers?: Record<string, string>;
  body?: Buffer | string;
  timeoutMs: number;
  /** Circuito del servicio. Sin él, la llamada sale siempre (comportamiento del Prototipo 3). */
  breaker?: CircuitBreaker;
  /** Reintentos. Solo se aplican a GET: una lectura repetida no cambia nada. */
  retry?: RetryPolicy;
}

/** Respuestas 5xx que pueden ser pasajeras (un pod reiniciando, un reemplazo en curso). */
const RETRYABLE_STATUS = new Set([502, 503, 504]);

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/**
 * Llama a un servicio interno pasando por su circuito y, en lecturas, reintentando.
 * El circuito cuenta una llamada lógica (con sus reintentos) como un solo resultado.
 */
export async function callUpstream(req: UpstreamRequest): Promise<UpstreamResponse> {
  const breaker = req.breaker;
  if (breaker && !breaker.tryAcquire()) {
    throw new CircuitOpenError(req.service, breaker.retryAfterSeconds());
  }

  const method = (req.method ?? "GET").toUpperCase();
  const retries = req.retry && method === "GET" ? req.retry.maxRetries : 0;

  let response: UpstreamResponse | undefined;
  let failure: unknown;
  for (let attempt = 0; attempt <= retries; attempt++) {
    if (attempt > 0) {
      // Espera creciente con algo de azar, para no llegar todos a la vez.
      const base = req.retry!.baseDelayMs * 2 ** (attempt - 1);
      await sleep(base + Math.random() * (base / 2));
    }
    try {
      response = await callOnce(req);
      failure = undefined;
      if (!RETRYABLE_STATUS.has(response.status)) break;
    } catch (err) {
      response = undefined;
      failure = err;
      // Un tiempo máximo no se reintenta: el usuario ya esperó todo ese tiempo.
      if (!(err instanceof UpstreamError) || err.kind === "timeout") break;
    }
  }

  if (breaker) {
    if (response && response.status < 500) breaker.recordSuccess();
    else breaker.recordFailure(response ? `HTTP ${response.status}` : failure instanceof UpstreamError ? failure.kind : "error");
  }
  if (response) return response;
  throw failure;
}

async function callOnce(req: UpstreamRequest): Promise<UpstreamResponse> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), req.timeoutMs);
  try {
    const res = await fetch(req.url, {
      method: req.method ?? "GET",
      headers: req.headers,
      body: req.body,
      signal: controller.signal,
    });
    const body = Buffer.from(await res.arrayBuffer());
    return {
      status: res.status,
      contentType: res.headers.get("content-type") ?? "application/json",
      body,
    };
  } catch (err) {
    if (controller.signal.aborted) {
      throw new UpstreamError("timeout", req.service, err);
    }
    const code = errorCode(err);
    if (code && REFUSED_CODES.has(code)) {
      throw new UpstreamError("refused", req.service, err);
    }
    throw new UpstreamError("unreachable", req.service, err);
  } finally {
    clearTimeout(timer);
  }
}

/** Interpreta el cuerpo de una respuesta como JSON; devuelve null si no lo es. */
export function jsonOf(res: UpstreamResponse): unknown {
  try {
    return JSON.parse(res.body.toString("utf8"));
  } catch {
    return null;
  }
}

/** Extrae el "detail" de un error de otro servicio, si viene. */
export function detailOf(res: UpstreamResponse): string | null {
  const data = jsonOf(res);
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
  }
  return null;
}
