import { describe, expect, it, vi } from 'vitest';
import { createApiClient } from './api';

describe('anonymous flight API client', () => {
  it('returns a readable error when the server rejects a request', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ detail: 'model unavailable' }), {
      status: 503, headers: { 'Content-Type': 'application/json' },
    }));
    const client = createApiClient({ fetch: fetchMock as typeof fetch });
    await expect(client.flightDelayCatalog()).rejects.toEqual(
      expect.objectContaining({ name: 'ApiError', status: 503, message: 'model unavailable' }),
    );
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/flight-delay/catalog',
      expect.objectContaining({ credentials: 'omit' }));
  });

  it('posts weather and flight information without credentials', async () => {
    const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }));
    const client = createApiClient({ fetch: fetchMock as typeof fetch });
    const request = { flight_date: '2026-10-08', scheduled_departure: '09:00', origin: 'JFK',
      destination: 'LAX', airline: 'DL', arrival_date: '2026-10-08', scheduled_arrival: '12:00' };
    await client.flightWeather({ flight_date: request.flight_date, scheduled_departure: '09:00', origin: 'JFK' });
    await client.predictFlightDelay(request);
    expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/v1/flight-delay/weather',
      expect.objectContaining({ method: 'POST', credentials: 'omit' }));
    expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/v1/flight-delay/predict',
      expect.objectContaining({ method: 'POST', credentials: 'omit' }));
  });
});
