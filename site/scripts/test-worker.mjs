import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import worker from '../dist/server/index.js';

const dummy = {
  schema_version: 1, delay_threshold_minutes: 15, market: 'KR', model_id: 'test-only',
  version: 'fixture', weather_data_kind: 'forecast_fixed_lead_assumed_availability', positive_class: 1, intercept: -1, decision_threshold: 0.5, features: [
    { name: 'origin_ICN', coefficient: 0.2, mean: 0, scale: 1 },
    { name: 'destination_CJU', coefficient: 0.3, mean: 0, scale: 1 },
    { name: 'airline_KE', coefficient: 0, mean: 0, scale: 1 },
    { name: 'origin_temperature_c', coefficient: 0.01, mean: 0, scale: 1 },
    { name: 'origin_precipitation_mm', coefficient: 0, mean: 0, scale: 1 },
    { name: 'origin_snowfall_cm', coefficient: 0, mean: 0, scale: 1 },
    { name: 'origin_wind_speed_kmh', coefficient: 0, mean: 0, scale: 1 },
    { name: 'destination_temperature_c', coefficient: 0, mean: 0, scale: 1 },
    { name: 'destination_precipitation_mm', coefficient: 0.1, mean: 0, scale: 1 },
    { name: 'destination_snowfall_cm', coefficient: 0, mean: 0, scale: 1 },
    { name: 'destination_wind_speed_kmh', coefficient: 0, mean: 0, scale: 1 },
  ],
};
const us = { ...dummy, market: 'US' };
const env = { MODEL_KR_COUNT: '1', MODEL_KR_00: JSON.stringify(dummy),
  MODEL_US_COUNT: '1', MODEL_US_00: JSON.stringify(us) };
const siteOrigin = 'https://changmunhae-flight-delay.programmingyu.chatgpt.site';
const request = (path, options = {}) => new Request(`${siteOrigin}${path}`, options);
const post = (path, body, origin = siteOrigin) => worker.fetch(request(path, { method: 'POST',
  headers: { 'content-type': 'application/json', origin },
  body: JSON.stringify(body) }), env);
const originalFetch = globalThis.fetch;
let forecastUrl, temperature = 15, precipitation = 0.1;
const forecastFetch = async (url) => {
  forecastUrl = new URL(url);
  const start = Date.parse(`${forecastUrl.searchParams.get('start_date')}T00:00:00Z`) / 1000;
  return Response.json({ hourly: { time: Array.from({ length: 24 }, (_, i) => start + i * 3600),
    temperature_2m: Array(24).fill(temperature), precipitation: Array(24).fill(precipitation),
    snowfall: Array(24).fill(0), wind_speed_10m: Array(24).fill(14) } });
};
globalThis.fetch = forecastFetch;
assert.equal((await worker.fetch(request('/api/v1/flight-delay/catalog'), env)).status, 200);
assert.equal((await worker.fetch(request('/api/v1/flight-delay/model'), env)).status, 200);
assert.equal((await worker.fetch(request('/api/v1/auth/me'), env)).status, 404);
assert.equal((await worker.fetch(request('/'), env)).status, 200);
assert.equal((await post('/api/v1/flight-delay/predict', {}, 'https://other.example')).status, 403);
assert.equal((await worker.fetch(request('/api/v1/flight-delay/predict', { method: 'POST',
  headers: { origin: siteOrigin, 'content-type': 'text/plain' }, body: '{}' }), env)).status, 415);
assert.equal((await post('/api/v1/flight-delay/predict', { value: 'x'.repeat(9000) })).status, 413);
const forecast = (airport, time) => ({ source: 'open_meteo_forecast', airport,
  forecast_time: `2026-11-05T${time}:00`, temperature_c: 15, precipitation_mm: 0.1,
  snowfall_cm: 0, wind_speed_kmh: 14 });
const body = { flight_date: '2026-11-05', scheduled_departure: '09:00', origin: 'ICN',
  destination: 'CJU', airline: 'KE', arrival_date: '2026-11-05', scheduled_arrival: '11:00',
  origin_forecast: forecast('ICN', '09'), destination_forecast: forecast('CJU', '11') };
const response = await post('/api/v1/flight-delay/predict', body);
assert.equal(response.status, 200);
const prediction = await response.json();
for (const airline of ['YP', '4H', '4V']) {
  assert.equal((await post('/api/v1/flight-delay/predict', { ...body, airline })).status, 422);
}
assert.equal((await post('/api/v1/flight-delay/predict', { ...body, destination: 'YNY' })).status, 422);
const catalog = await (await worker.fetch(request('/api/v1/flight-delay/catalog'), env)).json();
assert.deepEqual(catalog.domestic_categories.KR, { origins: ['ICN'], destinations: ['CJU'], airlines: ['KE'] });
const missingCatalog = await (await worker.fetch(request('/api/v1/flight-delay/catalog'), {})).json();
assert.deepEqual(missingCatalog.domestic_categories, {});
assert.equal(prediction.delay_probability, Number((1 / (1 + Math.exp(0.34))).toFixed(6)));
assert.equal(prediction.weather.temperature_c, 15);
assert.equal(prediction.destination_weather.precipitation_mm, 0.1);
env.MODEL_KR_00 = JSON.stringify({ ...dummy, calibration: { method: 'sigmoid', coefficient: 0.8, intercept: -0.1 } });
const calibrated = await (await post('/api/v1/flight-delay/predict', body)).json();
assert.equal(calibrated.delay_probability, Number((1 / (1 + Math.exp(0.372))).toFixed(6)));
assert.deepEqual(calibrated.factors, []);
env.MODEL_KR_00 = JSON.stringify({ ...dummy, calibration: { method: 'unknown' } });
assert.equal((await post('/api/v1/flight-delay/predict', body)).status, 503);
const treeFixture = { ...dummy, schema_version: 2, calibration: { method: 'none' },
  predictor: { kind: 'xgboost', feature_names: dummy.features.map((item) => item.name),
    base_margin: -1, trees: [[[0, 0.5, 1, 2], [0.2], [-0.2]]] } };
env.MODEL_KR_00 = JSON.stringify(treeFixture);
const treeResult = await (await post('/api/v1/flight-delay/predict', body)).json();
assert.equal(treeResult.delay_probability, Number((1 / (1 + Math.exp(1.2))).toFixed(6)));
assert.equal(treeResult.model.mode, 'trained_xgboost');
env.MODEL_KR_00 = JSON.stringify({ ...treeFixture, predictor: { ...treeFixture.predictor,
  trees: [[[0, 0.5, 0, 2], [0.2], [-0.2]]] } });
assert.equal((await post('/api/v1/flight-delay/predict', body)).status, 503);
env.MODEL_KR_00 = JSON.stringify(dummy);
const changedWeather = await (await post('/api/v1/flight-delay/predict', { ...body,
  origin_forecast: { ...body.origin_forecast, temperature_c: 25 } })).json();
assert.ok(changedWeather.delay_probability > prediction.delay_probability);
const changedRain = await (await post('/api/v1/flight-delay/predict', { ...body,
  destination_forecast: { ...body.destination_forecast, precipitation_mm: 3 } })).json();
assert.ok(changedRain.delay_probability > prediction.delay_probability);
assert.equal((await post('/api/v1/flight-delay/predict', { ...body, scheduled_arrival: '08:00' })).status, 422);
assert.equal((await post('/api/v1/flight-delay/predict', { ...body, destination: 'LAX' })).status, 422);
try {
  const result = await post('/api/v1/flight-delay/weather', {
    origin: 'NRT', flight_date: '2026-11-05', scheduled_departure: '08:15',
  });
  assert.equal(result.status, 200);
  assert.equal((await result.json()).forecast_time, '2026-11-05T08:00:00+09:00');
  assert.equal(forecastUrl.searchParams.get('start_date'), '2026-11-04');
  assert.equal(forecastUrl.searchParams.get('models'), 'jma_gsm');
  globalThis.fetch = async () => Response.json({ reason: 'Too many requests' }, { status: 429 });
  const limited = await post('/api/v1/flight-delay/weather', {
    origin: 'NRT', flight_date: '2026-11-05', scheduled_departure: '08:15',
  });
  assert.equal(limited.status, 502);
  assert.equal((await limited.json()).detail, 'weather provider rate limited');
  assert.equal((await post('/api/v1/flight-delay/predict', { ...body, origin_forecast: null })).status, 422);
  assert.equal((await post('/api/v1/flight-delay/predict', { ...body,
    destination_forecast: { ...body.destination_forecast, airport: 'GMP' } })).status, 422);
} finally {
  globalThis.fetch = forecastFetch;
}

if (process.env.TEST_KR_MODEL && process.env.TEST_US_MODEL) {
  for (const market of ['KR', 'US']) {
    const raw = await readFile(process.env[`TEST_${market}_MODEL`], 'utf8');
    const parts = raw.match(/[\s\S]{1,3500}/g) ?? [];
    env[`MODEL_${market}_COUNT`] = String(parts.length);
    parts.forEach((part, index) => { env[`MODEL_${market}_${String(index).padStart(2, '0')}`] = part; });
  }
  const actual = await post('/api/v1/flight-delay/predict', { ...body, origin: 'GMP',
    origin_forecast: forecast('GMP', '09') });
  assert.equal(actual.status, 200);
  const data = await actual.json();
  assert.equal(data.model.model_id, 'kr-xgboost-weather-none');
  // Cross-checked against the Python feature builder and the actual saved coefficients.
  assert.equal(data.delay_probability, 0.138066);
  const usPrediction = await post('/api/v1/flight-delay/predict', { ...body, origin: 'JFK', destination: 'LAX',
    airline: 'DL', scheduled_arrival: '13:00', origin_forecast: forecast('JFK', '09'),
    destination_forecast: forecast('LAX', '13') });
  assert.equal(usPrediction.status, 200);
  const usData = await usPrediction.json();
  assert.equal(usData.model.model_id, 'us-jma-two-airport-logistic');
  assert.equal(usData.delay_probability, 0.072154);
}
if (process.env.TEST_INTL_MODEL) {
  const internationalBody = { ...body, origin: 'CJJ', destination: 'CTS', airline: 'RF',
    origin_forecast: forecast('CJJ', '09'), arrival_date: '', scheduled_arrival: '', destination_forecast: null };
  assert.equal((await post('/api/v1/flight-delay/predict', internationalBody)).status, 503);
  assert.equal((await (await worker.fetch(request('/api/v1/flight-delay/model'), env)).json()).international_ready, false);
  const raw = await readFile(process.env.TEST_INTL_MODEL, 'utf8');
  const parts = raw.match(/[\s\S]{1,3500}/g) ?? [];
  env.MODEL_INTL_COUNT = String(parts.length);
  parts.forEach((part, index) => { env[`MODEL_INTL_${String(index).padStart(2, '0')}`] = part; });
  assert.equal((await (await worker.fetch(request('/api/v1/flight-delay/model'), env)).json()).international_ready, true);
  const result = await post('/api/v1/flight-delay/predict', internationalBody);
  assert.equal(result.status, 200);
  const data = await result.json();
  assert.equal(data.model.model_id, 'international-xgboost-origin-weather');
  assert.equal(data.model.production_ready, false);
  assert.equal(data.delay_probability, 0.070487); // Python feature builder and exported predictor.
  assert.equal(data.destination_weather, null);
  assert.equal((await post('/api/v1/flight-delay/predict', { ...internationalBody, airline: 'DL' })).status, 422);
  assert.equal((await post('/api/v1/flight-delay/predict', { ...internationalBody, origin_forecast: null })).status, 422);
  for (const [destination, airline] of [['PKX', 'CZ'], ['TFU', 'OZ'], ['FSZ', '7C']]) {
    const result = await post('/api/v1/flight-delay/predict', { ...internationalBody,
      origin: 'ICN', destination, airline, origin_forecast: forecast('ICN', '09') });
    assert.equal(result.status, 200, `${destination} must use the existing international model`);
    assert.equal((await result.json()).model.version, 'outbound-through-2026-05-v1');
  }
  const domestic = await post('/api/v1/flight-delay/predict', body);
  assert.equal(domestic.status, 200);
}
if (process.env.TEST_INTL2_MODEL) {
  const body2 = { ...body, origin: 'ICN', destination: 'TPE', airline: 'KE',
    origin_forecast: forecast('ICN', '09'), arrival_date: '', scheduled_arrival: '', destination_forecast: null };
  assert.equal((await post('/api/v1/flight-delay/predict', body2)).status, 503);
  const raw = await readFile(process.env.TEST_INTL2_MODEL, 'utf8');
  const parts = raw.match(/[\s\S]{1,3500}/g) ?? [];
  env.MODEL_INTL2_COUNT = String(parts.length);
  parts.forEach((part, index) => { env[`MODEL_INTL2_${String(index).padStart(2, '0')}`] = part; });
  assert.equal((await (await worker.fetch(request('/api/v1/flight-delay/model'), env)).json()).international_extra_ready, true);
  const response2 = await post('/api/v1/flight-delay/predict', body2);
  assert.equal(response2.status, 200);
  const data2 = await response2.json();
  assert.equal(data2.model.version, 'outbound-expanded-through-2026-05-v1');
  assert.equal(data2.delay_probability, 0.183666);
  const mongolia = await post('/api/v1/flight-delay/predict', { ...body2, destination: 'UBN' });
  assert.equal(mongolia.status, 200);
  assert.equal((await mongolia.json()).model.version, 'outbound-expanded-through-2026-05-v1');
  assert.equal((await post('/api/v1/flight-delay/predict', { ...body2, destination: 'LAX' })).status, 422);
}
globalThis.fetch = originalFetch;
console.log('Anonymous read-only access, request validation and prediction checks passed.');
