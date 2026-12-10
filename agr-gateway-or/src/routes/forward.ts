// Reenvío simple de una petición a un servicio interno, devolviendo su
// respuesta tal cual (código, tipo de contenido y cuerpo).

import type { ServerResponse } from "node:http";
import { callUpstream, unavailableError, UpstreamError } from "../clients/upstream.ts";
import type { CircuitBreaker, RetryPolicy } from "../resilience/breaker.ts";

export interface ForwardOptions {
  service: string;
  url: string;
  method: string;
  headers?: Record<string, string>;
  body?: Buffer;
  timeoutMs: number;
  breaker?: CircuitBreaker;
  retry?: RetryPolicy;
}

export async function forward(res: ServerResponse, opts: ForwardOptions): Promise<void> {
  let upstream;
  try {
    upstream = await callUpstream({
      service: opts.service,
      url: opts.url,
      method: opts.method,
      headers: opts.headers,
      body: opts.body && opts.body.length > 0 ? opts.body : undefined,
      timeoutMs: opts.timeoutMs,
      breaker: opts.breaker,
      retry: opts.retry,
    });
  } catch (err) {
    if (err instanceof UpstreamError) {
      throw unavailableError(opts.service, err);
    }
    throw err;
  }
  res.statusCode = upstream.status;
  if (upstream.status !== 204) {
    res.setHeader("Content-Type", upstream.contentType);
    res.setHeader("Content-Length", upstream.body.length);
    res.end(upstream.body);
  } else {
    res.end();
  }
}
