import { afterEach, describe, expect, it, vi } from 'vitest';
import { airportForecast } from './forecast';
import { localizedError } from './i18n';

const airport = { code: 'GMP', latitude: 37.5583, longitude: 126.7906, timezone: 'Asia/Seoul' };
afterEach(() => vi.unstubAllGlobals());

describe('browser weather forecast', () => {
  it('requests the JMA forecast for the local scheduled hour', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ hourly: {
      time: ['2026-11-10T09:00'], temperature_2m: [14], precipitation: [0.2],
      snowfall: [0], wind_speed_10m: [11],
    } }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    const result = await airportForecast(airport, '2026-11-10', '09:45');
    const requested = new URL(fetchMock.mock.calls[0]![0]);
    expect(requested.searchParams.get('models')).toBe('jma_gsm');
    expect(requested.searchParams.get('timezone')).toBe('Asia/Seoul');
    expect(result).toMatchObject({ airport: 'GMP', forecast_time: '2026-11-10T09:00', temperature_c: 14 });
  });

  it('fails instead of fabricating missing forecast values', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => new Response(JSON.stringify({ hourly: {
      time: ['2026-11-10T09:00'], temperature_2m: [null], precipitation: [0.2],
      snowfall: [0], wind_speed_10m: [11],
    } }), { status: 200 })));
    await expect(airportForecast(airport, '2026-11-10', '09:00')).rejects.toThrow('no hourly data');
  });

  it('reports the actual available local-hour range when a date is outside the model horizon', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response('{}', { status: 400 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ hourly: {
        time: ['2026-11-10T15:00:00Z', '2026-11-21T11:00:00Z', '2026-11-21T12:00:00Z'].map((time) => Date.parse(time) / 1000),
        temperature_2m: [14, 12, null], precipitation: [0, 0, null],
        snowfall: [0, 0, null], wind_speed_10m: [11, 9, null],
      } }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    try {
      await airportForecast(airport, '2026-11-30', '09:00');
      throw new Error('expected forecast to be unavailable');
    } catch (error) {
      expect(localizedError('ko', error, 'weatherLoadFailed')).toBe('예보 기간을 벗어났어요. 조회 가능: 2026-11-11 00:00 ~ 2026-11-21 20:00 (공항 현지 시간)');
      expect(localizedError('en', error, 'weatherLoadFailed')).toContain('2026-11-21 20:00');
    }
    const rangeUrl = new URL(fetchMock.mock.calls[1]![0]);
    expect(rangeUrl.searchParams.get('forecast_days')).toBe('16');
    expect(rangeUrl.searchParams.get('models')).toBe('jma_gsm');
    expect(rangeUrl.searchParams.has('start_date')).toBe(false);
  });

  it('distinguishes rate limiting, connection failures, and provider errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 429 })));
    await expect(airportForecast(airport, '2026-11-10', '09:00')).rejects.toThrow('rate limited');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network error')));
    await expect(airportForecast(airport, '2026-11-10', '09:00')).rejects.toThrow('connection failed');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 503 })));
    await expect(airportForecast(airport, '2026-11-10', '09:00')).rejects.toThrow('provider request failed');
  });

  it('uses the server forecast when the browser cannot reach the weather service', async () => {
    const fetchMock = vi.fn()
      .mockRejectedValueOnce(new TypeError('network error'))
      .mockResolvedValueOnce(new Response(JSON.stringify({ source: 'open_meteo_forecast',
        forecast_time: '2026-11-10T09:00:00+09:00', temperature_c: 14,
        precipitation_mm: 0.2, snowfall_cm: 0, wind_speed_kmh: 11 }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    expect(await airportForecast(airport, '2026-11-10', '09:45')).toMatchObject({ airport: 'GMP', temperature_c: 14 });
    expect(fetchMock.mock.calls[1]![0]).toBe('/api/v1/flight-delay/weather');
  });
});
