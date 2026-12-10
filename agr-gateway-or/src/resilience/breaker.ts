// CF4 · Circuit Breaker + Retry (Prototipo 4).
//
// Un circuito por servicio interno. Sus tres estados:
//
//   closed     normal: las llamadas pasan y se cuentan los fallos seguidos.
//   open       tras `failureThreshold` fallos seguidos. Las llamadas se rechazan de
//              inmediato, sin tocar la red, durante `resetTimeoutMs`.
//   half_open  pasado ese tiempo se deja pasar UNA llamada de prueba: si sale bien el
//              circuito se cierra; si falla, vuelve a abrirse otro `resetTimeoutMs`.
//
// Cuenta como fallo que el servicio no responda (rechazo, tiempo máximo o conexión
// cortada) o que responda 5xx. Un 4xx es una respuesta válida: el servicio está vivo.
//
// Retry: solo para lecturas (GET), con espera creciente y sin reintentar tiempos
// máximos, que multiplicarían la espera del usuario.

export type CircuitState = "closed" | "open" | "half_open";

export interface BreakerOptions {
  failureThreshold: number;
  resetTimeoutMs: number;
}

export interface RetryPolicy {
  /** Reintentos además del primer intento. */
  maxRetries: number;
  /** Espera antes del primer reintento; se duplica en cada uno. */
  baseDelayMs: number;
}

export type Clock = () => number;
export type StateListener = (service: string, from: CircuitState, to: CircuitState, reason: string) => void;

export interface CircuitSnapshot {
  service: string;
  state: CircuitState;
  consecutive_failures: number;
  /** Segundos que faltan para la llamada de prueba (solo con el circuito abierto). */
  retry_after_s: number | null;
  opened_total: number;
  rejected_total: number;
}

export class CircuitBreaker {
  readonly service: string;
  private readonly opts: BreakerOptions;
  private readonly now: Clock;
  private readonly onChange: StateListener;
  private state: CircuitState = "closed";
  private failures = 0;
  private openedAt = 0;
  private trialInFlight = false;
  private openedTotal = 0;
  private rejectedTotal = 0;

  constructor(service: string, opts: BreakerOptions, onChange: StateListener = () => {}, now: Clock = Date.now) {
    this.service = service;
    this.opts = opts;
    this.onChange = onChange;
    this.now = now;
  }

  get currentState(): CircuitState {
    return this.state;
  }

  /** ¿Puede salir esta llamada? Si devuelve true, hay que informar el resultado. */
  tryAcquire(): boolean {
    if (this.state === "open") {
      if (this.now() - this.openedAt < this.opts.resetTimeoutMs) {
        this.rejectedTotal += 1;
        return false;
      }
      this.transition("half_open", "pasó el tiempo de espera: llamada de prueba");
    }
    if (this.state === "half_open") {
      if (this.trialInFlight) {
        this.rejectedTotal += 1;
        return false;
      }
      this.trialInFlight = true;
    }
    return true;
  }

  recordSuccess(): void {
    this.trialInFlight = false;
    this.failures = 0;
    if (this.state !== "closed") this.transition("closed", "la llamada de prueba salió bien");
  }

  recordFailure(reason: string): void {
    this.trialInFlight = false;
    if (this.state === "half_open") {
      this.open(`la llamada de prueba falló (${reason})`);
      return;
    }
    this.failures += 1;
    if (this.state === "closed" && this.failures >= this.opts.failureThreshold) {
      this.open(`${this.failures} fallos seguidos (último: ${reason})`);
    }
  }

  /** Segundos hasta la llamada de prueba, para el encabezado Retry-After. */
  retryAfterSeconds(): number {
    const remaining = this.openedAt + this.opts.resetTimeoutMs - this.now();
    return Math.max(1, Math.ceil(remaining / 1000));
  }

  snapshot(): CircuitSnapshot {
    return {
      service: this.service,
      state: this.state,
      consecutive_failures: this.failures,
      retry_after_s: this.state === "open" ? this.retryAfterSeconds() : null,
      opened_total: this.openedTotal,
      rejected_total: this.rejectedTotal,
    };
  }

  private open(reason: string): void {
    this.openedAt = this.now();
    this.openedTotal += 1;
    this.transition("open", reason);
  }

  private transition(to: CircuitState, reason: string): void {
    const from = this.state;
    this.state = to;
    this.onChange(this.service, from, to, reason);
  }
}

/** Un circuito por servicio, compartido por todos los clientes del gateway. */
export class Breakers {
  readonly retry: RetryPolicy | undefined;
  private readonly opts: BreakerOptions | undefined;
  private readonly onChange: StateListener;
  private readonly now: Clock;
  private readonly circuits = new Map<string, CircuitBreaker>();

  /**
   * Sin `opts` el gateway funciona como antes (sin circuitos); igual sin `retry`.
   */
  constructor(opts: BreakerOptions | undefined, retry: RetryPolicy | undefined, onChange: StateListener = () => {}, now: Clock = Date.now) {
    this.opts = opts;
    this.retry = retry;
    this.onChange = onChange;
    this.now = now;
  }

  for(service: string): CircuitBreaker | undefined {
    if (!this.opts) return undefined;
    let circuit = this.circuits.get(service);
    if (!circuit) {
      circuit = new CircuitBreaker(service, this.opts, this.onChange, this.now);
      this.circuits.set(service, circuit);
    }
    return circuit;
  }

  snapshot(): CircuitSnapshot[] {
    return [...this.circuits.values()].map((c) => c.snapshot());
  }
}
