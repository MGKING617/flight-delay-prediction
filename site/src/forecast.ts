import type { FlightWeather } from './types';

const weatherFields = ['temperature_2m', 'precipitation', 'snowfall', 'wind_speed_10m'] as const;

async function fetchForecast(url: URL): Promise<Response> {
  let response: Response;
  try { response = await fetch(url, { signal: AbortSignal.timeout(12000) }); }
  catch { throw new Error('weather connection failed'); }
  if (response.status === 429) throw new Error('weather provider rate limited');
  return response;
}

async function explainMissingForecast(url: URL, requestedHour: string, timezone: string): Promise<never> {
  const rangeUrl = new URL(url);
  rangeUrl.searchParams.delete('start_date');
  rangeUrl.searchParams.delete('end_date');
  rangeUrl.searchParams.set('forecast_days', '16');
  rangeUrl.searchParams.set('timezone', 'UTC');
  rangeUrl.searchParams.set('timeformat', 'unixtime');
  const response = await fetchForecast(rangeUrl);
  if (!response.ok) throw new Error('weather provider request failed');
  let data;
  try { data = await response.json(); }
  catch { throw new Error('weather provider returned invalid data'); }
  const hourly = data?.hourly;
  const times = Array.isArray(hourly?.time) ? hourly.time : [];
  const available = times.filter((time: unknown, index: number): time is number =>
    typeof time === 'number' && Number.isFinite(time) && weatherFields.every((field) => Number.isFinite(hourly?.[field]?.[index])));
  const formatter = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  function localTime(seconds: number): string {
    const parts = Object.fromEntries(formatter.formatToParts(seconds * 1000).map((part) => [part.type, part.value]));
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
  }
  const start = available.length ? localTime(available[0]!) : null;
  const end = available.length ? localTime(available[available.length - 1]!) : null;
  if (start && end && (requestedHour < start || requestedHour > end)) {
    throw new Error(`weather forecast available from ${start} to ${end} (local)`);
  }
  throw new Error('weather provider returned no hourly data');
}

/** Fetch from the visitor's browser: shared server IPs can be rate-limited. */
async function browserForecast(airport: { code: string; latitude?: number; longitude?: number; timezone?: string }, date: string, time: string): Promise<FlightWeather> {
  if (airport.latitude === undefined || airport.longitude === undefined || !airport.timezone) {
    throw new Error('weather provider missing airport coordinates');
  }
  const url = new URL('https://api.open-meteo.com/v1/forecast');
  url.search = new URLSearchParams({ latitude: String(airport.latitude), longitude: String(airport.longitude),
    timezone: airport.timezone, models: 'jma_gsm', start_date: date, end_date: date,
    hourly: 'temperature_2m,precipitation,snowfall,wind_speed_10m' }).toString();
  const hour = `${date}T${time.slice(0, 2)}:00`;
  const response = await fetchForecast(url);
  if (response.status === 400) return explainMissingForecast(url, hour, airport.timezone);
  if (!response.ok) throw new Error('weather provider request failed');
  let data;
  try { data = await response.json(); }
  catch { throw new Error('weather provider returned invalid data'); }
  const index = data?.hourly?.time?.indexOf(hour) ?? -1;
  const h = data?.hourly;
  if (index < 0 || !weatherFields.every((field) => Number.isFinite(h?.[field]?.[index]))) {
    return explainMissingForecast(url, hour, airport.timezone);
  }
  return { source: 'open_meteo_forecast', airport: airport.code, forecast_time: hour,
    temperature_c: h.temperature_2m[index], precipitation_mm: h.precipitation[index],
    snowfall_cm: h.snowfall[index], wind_speed_kmh: h.wind_speed_10m[index], visibility_m: null };
}

export async function airportForecast(airport: { code: string; latitude?: number; longitude?: number; timezone?: string }, date: string, time: string): Promise<FlightWeather> {
  try {
    return await browserForecast(airport, date, time);
  } catch (error) {
    if (!(error instanceof Error) || !['weather connection failed', 'weather provider rate limited'].includes(error.message)) throw error;
    try {
      const response = await fetch('/api/v1/flight-delay/weather', {
        method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ origin: airport.code, flight_date: date, scheduled_departure: time }),
        signal: AbortSignal.timeout(12000),
      });
      if (!response.ok) throw new Error('forecast fallback failed');
      const forecast = await response.json();
      if (forecast?.source !== 'open_meteo_forecast'
          || typeof forecast.forecast_time !== 'string'
          || forecast.forecast_time.slice(0, 13) !== `${date}T${time.slice(0, 2)}`
          || !['temperature_c', 'precipitation_mm', 'snowfall_cm', 'wind_speed_kmh'].every((field) => Number.isFinite(forecast[field]))) {
        throw new Error('invalid forecast fallback');
      }
      return { ...forecast, airport: airport.code } as FlightWeather;
    } catch {
      throw error;
    }
  }
}
