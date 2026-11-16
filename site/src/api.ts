import type {
  FlightDelayCatalog,
  FlightDelayModelInfo,
  FlightDelayPrediction,
  FlightDelayRequest,
  FlightWeather,
  FlightWeatherRequest,
} from './types';

export interface RequestOptions {
  signal?: AbortSignal;
}

export interface ApiClientOptions {
  baseUrl?: string;
  fetch?: typeof fetch;
}

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly payload: unknown) {
    super(message);
    this.name = 'ApiError';
  }
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = options.baseUrl ?? '';
    this.fetchImpl = options.fetch ?? globalThis.fetch.bind(globalThis);
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const url = this.baseUrl ? `${this.baseUrl.replace(/\/$/, '')}${path}` : path;
    const response = await this.fetchImpl(url, {
      ...init,
      credentials: 'omit',
      headers: { Accept: 'application/json', ...init.headers },
    });
    const text = await response.text();
    let payload: unknown = null;
    if (text) {
      try { payload = JSON.parse(text) as unknown; } catch { /* Server returned non-JSON. */ }
    }
    if (!response.ok) {
      const detail = typeof payload === 'object' && payload !== null && 'detail' in payload
        && typeof payload.detail === 'string' ? payload.detail : `HTTP ${response.status}`;
      throw new ApiError(response.status, detail, payload);
    }
    return payload as T;
  }

  flightDelayCatalog(options: RequestOptions = {}): Promise<FlightDelayCatalog> {
    return this.request('/api/v1/flight-delay/catalog', { signal: options.signal });
  }

  flightDelayModel(options: RequestOptions = {}): Promise<FlightDelayModelInfo> {
    return this.request('/api/v1/flight-delay/model', { signal: options.signal });
  }

  flightWeather(request: FlightWeatherRequest, options: RequestOptions = {}): Promise<FlightWeather> {
    return this.request('/api/v1/flight-delay/weather', {
      method: 'POST', signal: options.signal, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    });
  }

  predictFlightDelay(request: FlightDelayRequest, options: RequestOptions = {}): Promise<FlightDelayPrediction> {
    return this.request('/api/v1/flight-delay/predict', {
      method: 'POST', signal: options.signal, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    });
  }
}

export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  return new ApiClient(options);
}

export const api = createApiClient();
