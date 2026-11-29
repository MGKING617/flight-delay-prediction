const ASSETS = __SITE_ASSETS__;
const CATALOG_DATA = __FLIGHT_CATALOG__;
const AIRPORTS = new Map(CATALOG_DATA.airports.map((item) => [item.code, item]));
const WEATHER_AIRPORTS = new Map(Object.entries(CATALOG_DATA.weather_airports));
for (const airport of CATALOG_DATA.airports) WEATHER_AIRPORTS.set(airport.code, airport);
const CARRIERS = new Map(CATALOG_DATA.carriers.map((item) => [item.code, item]));
const INTERNATIONAL_ROUTES = new Map((CATALOG_DATA.international_routes ?? []).map((item) =>
  [`${item.origin}|${item.destination}|${item.airline}`, item.model === 'INTL2' ? 'INTL2' : 'INTL']));
const PUBLIC_CATALOG = { ...CATALOG_DATA };
delete PUBLIC_CATALOG.weather_airports;
PUBLIC_CATALOG.international_airports = PUBLIC_CATALOG.international_airports.map((airport) => {
  const weatherAirport = WEATHER_AIRPORTS.get(airport.code);
  return weatherAirport ? { ...airport, latitude: weatherAirport.latitude, longitude: weatherAirport.longitude,
    timezone: weatherAirport.timezone } : airport;
});
const PUBLIC_ORIGIN = 'https://changmunhae-flight-delay.programmingyu.chatgpt.site';

const fail = (status, detail) => Response.json({ detail }, { status });
const validCode = (value, length) => typeof value === 'string'
  && new RegExp(`^[A-Z0-9]{${length}}$`).test(value);

function modelFromEnvironment(env, market) {
  const international = market === 'INTL' || market === 'INTL2';
  const count = Number(env[`MODEL_${market}_COUNT`]);
  if (!Number.isInteger(count) || count < 1 || count > 50) throw new Error('model not configured');
  const parts = [];
  for (let index = 0; index < count; index += 1) {
    const part = env[`MODEL_${market}_${String(index).padStart(2, '0')}`];
    if (typeof part !== 'string') throw new Error('model part missing');
    parts.push(part);
  }
  const model = JSON.parse(parts.join(''));
  if (![1, 2].includes(model.schema_version) || model.market !== (international ? 'INTL' : market) || model.delay_threshold_minutes !== 15
      || model.weather_data_kind !== 'forecast_fixed_lead_assumed_availability' || model.positive_class !== 1
      || typeof model.model_id !== 'string' || !model.model_id || typeof model.version !== 'string' || !model.version
      || !Number.isFinite(model.decision_threshold) || model.decision_threshold <= 0 || model.decision_threshold >= 1) throw new Error('invalid model');
  let featureNames;
  if (model.schema_version === 1) {
    if (!Array.isArray(model.features) || !model.features.length || !Number.isFinite(model.intercept)
        || !model.features.every((feature) => typeof feature.name === 'string'
          && Number.isFinite(feature.coefficient) && Number.isFinite(feature.mean)
          && Number.isFinite(feature.scale) && feature.scale > 0)) throw new Error('invalid logistic model');
    featureNames = model.features.map((feature) => feature.name);
  } else {
    const predictor = model.predictor;
    if (!predictor || predictor.kind !== 'xgboost' || !Number.isFinite(predictor.base_margin)
        || !Array.isArray(predictor.feature_names) || !predictor.feature_names.length
        || predictor.feature_names.length > 512 || !predictor.feature_names.every((name) => typeof name === 'string')
        || !Array.isArray(predictor.trees) || !predictor.trees.length || predictor.trees.length > 256) throw new Error('invalid tree model');
    for (const tree of predictor.trees) {
      if (!Array.isArray(tree) || !tree.length || tree.length > 1024) throw new Error('invalid tree');
      for (let i = 0; i < tree.length; i += 1) {
        const node = tree[i];
        if (!Array.isArray(node) || (node.length !== 1 && node.length !== 4)) throw new Error('invalid tree node');
        if (node.length === 1 && !Number.isFinite(node[0])) throw new Error('invalid tree leaf');
        if (node.length === 4 && (!Number.isInteger(node[0]) || node[0] < 0 || node[0] >= predictor.feature_names.length
            || !Number.isFinite(node[1]) || !Number.isInteger(node[2]) || node[2] <= i || node[2] >= tree.length
            || !Number.isInteger(node[3]) || node[3] <= i || node[3] >= tree.length)) throw new Error('invalid tree branch');
      }
    }
    featureNames = predictor.feature_names;
  }
  const names = new Set(featureNames);
  if (international && (!Array.isArray(model.weather_sides)
      || model.weather_sides.length !== 1 || model.weather_sides[0] !== 'origin'
      || model.label_definition !== 'gate_departure_at_least_15_minutes')) throw new Error('invalid international model');
  for (const side of international ? ['origin'] : ['origin', 'destination']) {
    for (const field of ['temperature_c', 'precipitation_mm', 'snowfall_cm', 'wind_speed_kmh']) {
      if (!names.has(`${side}_${field}`)) throw new Error('incomplete weather model');
    }
  }
  if (model.calibration !== undefined) {
    const c = model.calibration;
    if (!c || !['none', 'sigmoid'].includes(c.method)
        || (c.method === 'sigmoid' && (!Number.isFinite(c.coefficient) || !Number.isFinite(c.intercept)))) {
      throw new Error('invalid calibration');
    }
  }
  if (international) {
    if (!model.destination_region || typeof model.destination_region !== 'object'
        || !model.regional_calibration || typeof model.regional_calibration !== 'object') throw new Error('invalid regional calibration');
    for (const [region, c] of Object.entries(model.regional_calibration)) {
      if (!['JP', 'CN', 'US', 'EU', 'AS'].includes(region) || !c || c.method !== 'sigmoid'
          || !Number.isFinite(c.coefficient) || !Number.isFinite(c.intercept)) throw new Error('invalid regional calibration');
    }
  }
  return model;
}

function modelStatus(model, destination = null) {
  const comparison = model.comparison ?? {};
  const regional = model.market === 'INTL' ? comparison.region_test?.[model.destination_region?.[destination]] : null;
  return {
    mode: model.schema_version === 2 ? 'trained_xgboost' : 'trained_logistic', production_ready: model.market !== 'INTL', model_id: model.model_id,
    version: model.version, delay_threshold_minutes: 15, trained_at: model.trained_at ?? null,
    training_period: model.training_period ?? null, split_strategy: model.split_strategy ?? null,
    metrics: regional?.metrics ?? model.metrics ?? null, decision_threshold: model.decision_threshold ?? 0.5,
    positive_class: 1, training_rows: comparison.final_train_rows ?? comparison.train_rows ?? null,
    test_rows: regional?.rows ?? comparison.final_test_rows ?? comparison.test_rows ?? null,
    evaluation_scope: regional ? 'destination_region' : 'market',
    evaluation_region: regional ? model.destination_region[destination] : null,
    evaluation_market: model.market, error: null,
  };
}

function domesticCategories(model) {
  const names = model.schema_version === 1
    ? model.features.map((feature) => feature.name) : model.predictor.feature_names;
  const categories = (prefix) => names.filter((name) =>
    new RegExp(`^${prefix}_[A-Z0-9]+$`).test(name)).map((name) => name.slice(prefix.length + 1));
  return { origins: categories('origin'), destinations: categories('destination'), airlines: categories('airline') };
}

function publicCatalog(env) {
  const domestic_categories = {};
  for (const market of ['KR', 'US']) {
    try { domestic_categories[market] = domesticCategories(modelFromEnvironment(env, market)); }
    catch { /* A missing model exposes no domestic choices for that market. */ }
  }
  return { ...PUBLIC_CATALOG, domestic_categories };
}

function dateParts(date, time) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !/^\d{2}:\d{2}(?::\d{2})?$/.test(time)) throw new Error('invalid date or time');
  const [year, month, day] = date.split('-').map(Number);
  const [hour, minute, second = 0] = time.split(':').map(Number);
  const stamp = Date.UTC(year, month - 1, day, hour, minute, second);
  const d = new Date(stamp);
  if (d.getUTCFullYear() !== year || d.getUTCMonth() + 1 !== month || d.getUTCDate() !== day
      || hour > 23 || minute > 59 || second > 59) throw new Error('invalid date or time');
  return { year, month, day, hour, minute, second, stamp };
}

function localParts(timestamp, zone) {
  const fmt = new Intl.DateTimeFormat('en-CA', {
    timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  });
  const values = Object.fromEntries(fmt.formatToParts(timestamp).filter((p) => p.type !== 'literal').map((p) => [p.type, Number(p.value)]));
  return Date.UTC(values.year, values.month - 1, values.day, values.hour, values.minute, values.second);
}

function localToUtc(parts, zone) {
  const offsets = new Set([-36, 0, 36].map((hours) => {
    const when = parts.stamp + hours * 3600000;
    return localParts(when, zone) - when;
  }));
  const candidates = [...offsets].map((offset) => parts.stamp - offset)
    .filter((when) => localParts(when, zone) === parts.stamp);
  if (candidates.length !== 1) throw new Error('ambiguous or nonexistent local time');
  return candidates[0];
}

function localForecastTime(timestamp, zone) {
  const value = localParts(timestamp, zone);
  const offsetMinutes = Math.round((value - timestamp) / 60000);
  const sign = offsetMinutes < 0 ? '-' : '+';
  const offset = Math.abs(offsetMinutes);
  return `${new Date(value).toISOString().slice(0, 19)}${sign}${String(Math.floor(offset / 60)).padStart(2, '0')}:${String(offset % 60).padStart(2, '0')}`;
}

async function weather(payload) {
  const airport = WEATHER_AIRPORTS.get(payload.origin);
  if (!airport) return fail(422, 'unsupported origin airport');
  let stamp;
  try { stamp = localToUtc(dateParts(payload.flight_date, payload.scheduled_departure), airport.timezone); }
  catch { return fail(422, 'invalid or ambiguous local time'); }
  const hour = Math.floor(stamp / 3600000) * 3600000;
  const date = new Date(hour).toISOString().slice(0, 10);
  const url = new URL('https://api.open-meteo.com/v1/forecast');
  url.search = new URLSearchParams({ latitude: String(airport.latitude), longitude: String(airport.longitude),
    hourly: 'temperature_2m,precipitation,snowfall,wind_speed_10m', models: 'jma_gsm',
    timezone: 'UTC', timeformat: 'unixtime', start_date: date, end_date: date }).toString();
  let response, data;
  try { response = await fetch(url, { signal: AbortSignal.timeout(10000) }); data = await response.json(); }
  catch (error) { console.error('Weather provider request failed:', error?.name ?? 'unknown'); return fail(502, 'weather provider request failed'); }
  if (!response.ok) {
    console.error('Weather provider returned status:', response.status);
    if (response.status === 429) return fail(502, 'weather provider rate limited');
    const range = /out of allowed range from (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})/.exec(data?.reason ?? '');
    return fail(502, range ? `weather forecast available from ${range[1]} to ${range[2]} (UTC)` : 'weather provider request failed');
  }
  const index = data?.hourly?.time?.indexOf(hour / 1000) ?? -1;
  const h = data?.hourly;
  const fields = ['temperature_2m', 'precipitation', 'snowfall', 'wind_speed_10m'];
  if (index < 0 || !fields.every((field) => Number.isFinite(h?.[field]?.[index]))) return fail(502, 'weather provider returned no hourly data');
  return Response.json({ source: 'open_meteo_forecast', forecast_time: localForecastTime(hour, airport.timezone),
    temperature_c: h.temperature_2m[index], precipitation_mm: h.precipitation[index],
    snowfall_cm: h.snowfall[index], wind_speed_kmh: h.wind_speed_10m[index], visibility_m: null });
}

async function predict(payload, model) {
  const { origin, destination, airline } = payload;
  const airport = AIRPORTS.get(origin), dest = model.market === 'INTL' ? WEATHER_AIRPORTS.get(destination) : AIRPORTS.get(destination), carrier = CARRIERS.get(airline);
  const supported = model.market === 'INTL'
    ? INTERNATIONAL_ROUTES.has(`${origin}|${destination}|${airline}`)
    : Boolean(airport && dest && carrier && airport.market === dest.market && carrier.markets.includes(airport.market));
  if (!validCode(origin, 3) || !validCode(destination, 3) || !validCode(airline, 2)
      || !airport || !dest || !carrier || airport.prediction_origin === false
      || origin === destination || !supported) return fail(422, 'invalid flight selection');
  if (model.market !== 'INTL') {
    const categories = domesticCategories(model);
    if (!categories.origins.includes(origin) || !categories.destinations.includes(destination)
        || !categories.airlines.includes(airline)) return fail(422, 'invalid flight selection');
  }
  let parts, departureUtc, arrivalUtc;
  try {
    parts = dateParts(payload.flight_date, payload.scheduled_departure);
    departureUtc = localToUtc(parts, airport.timezone);
    if (model.market !== 'INTL') {
      arrivalUtc = localToUtc(dateParts(payload.arrival_date, payload.scheduled_arrival), dest.timezone);
      if (arrivalUtc <= departureUtc || arrivalUtc - departureUtc > 24 * 3600000) throw new Error('invalid duration');
    }
  } catch { return fail(422, 'invalid scheduled arrival time'); }
  // Browser-supplied forecast values are validated, but their source is not verified.
  const originWeather = payload.origin_forecast, destinationWeather = payload.destination_forecast;
  function validForecast(forecast, code, date, time) {
    return forecast && typeof forecast === 'object' && forecast.source === 'open_meteo_forecast'
      && forecast.airport === code && typeof forecast.forecast_time === 'string'
      && forecast.forecast_time.slice(0, 13) === `${date}T${time.slice(0, 2)}`
      && Number.isFinite(forecast.temperature_c) && forecast.temperature_c >= -100 && forecast.temperature_c <= 70
      && Number.isFinite(forecast.precipitation_mm) && forecast.precipitation_mm >= 0 && forecast.precipitation_mm <= 500
      && Number.isFinite(forecast.snowfall_cm) && forecast.snowfall_cm >= 0 && forecast.snowfall_cm <= 500
      && Number.isFinite(forecast.wind_speed_kmh) && forecast.wind_speed_kmh >= 0 && forecast.wind_speed_kmh <= 500;
  }
  if (!validForecast(originWeather, origin, payload.flight_date, payload.scheduled_departure)
      || (model.market !== 'INTL' && !validForecast(destinationWeather, destination, payload.arrival_date, payload.scheduled_arrival))) {
    return fail(422, 'weather provider returned no hourly data');
  }
  const hour = parts.hour + parts.minute / 60, angle = 2 * Math.PI * hour / 24;
  const month = 2 * Math.PI * (parts.month - 1) / 12;
  const day = new Date(Date.UTC(parts.year, parts.month - 1, parts.day)).getUTCDay();
  const numeric = { hour_sin: Math.sin(angle), hour_cos: Math.cos(angle), month_sin: Math.sin(month),
    month_cos: Math.cos(month), is_weekend: day === 0 || day === 6 ? 1 : 0 };
  for (const [side, forecast] of model.market === 'INTL' ? [['origin', originWeather]] : [['origin', originWeather], ['destination', destinationWeather]]) {
    for (const field of ['temperature_c', 'precipitation_mm', 'snowfall_cm', 'wind_speed_kmh']) {
      if (!Number.isFinite(forecast[field])) return fail(502, 'weather provider returned no hourly data');
      numeric[`${side}_${field}`] = forecast[field];
    }
  }
  const factors = [];
  const featureValue = (name) => {
    let value = numeric[name];
    if (value === undefined) {
      const match = /^(origin|destination|airline)_([A-Z0-9]+)$/.exec(name);
      if (!match) throw new Error('unsupported flight model artifact');
      value = Number(payload[match[1]] === match[2]);
    }
    return value;
  };
  let logit;
  if (model.schema_version === 1) {
    logit = model.intercept;
    for (const feature of model.features) {
      const contribution = feature.coefficient * ((featureValue(feature.name) - feature.mean) / feature.scale);
      logit += contribution;
      if (Math.abs(contribution) >= 1e-12) factors.push({ feature: feature.name, label: feature.name,
        direction: contribution >= 0 ? 'increase' : 'decrease', contribution: Number(contribution.toFixed(6)) });
    }
  } else {
    const predictor = model.predictor;
    const values = predictor.feature_names.map((name) => Math.fround(featureValue(name)));
    logit = predictor.base_margin;
    for (const tree of predictor.trees) {
      let i = 0;
      while (tree[i].length === 4) {
        const [featureIndex, threshold, left, right] = tree[i];
        i = values[featureIndex] < Math.fround(threshold) ? left : right;
      }
      logit += tree[i][0];
    }
  }
  factors.sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  let probability = 1 / (1 + Math.exp(-Math.max(-35, Math.min(35, logit))));
  const calibration = model.market === 'INTL'
    ? model.regional_calibration[model.destination_region[destination]] ?? model.calibration
    : model.calibration;
  if (calibration?.method === 'sigmoid') {
    const clipped = Math.max(1e-7, Math.min(1 - 1e-7, probability));
    const calibratedLogit = calibration.coefficient * Math.log(clipped / (1 - clipped)) + calibration.intercept;
    probability = 1 / (1 + Math.exp(-Math.max(-35, Math.min(35, calibratedLogit))));
  }
  return Response.json({ prediction_id: crypto.randomUUID(), delay_probability: Number(probability.toFixed(6)),
    predicted_class: Number(probability >= model.decision_threshold), delay_threshold_minutes: 15,
    factors: calibration?.method === 'sigmoid' ? [] : factors.slice(0, 6), model: modelStatus(model, destination), weather: originWeather,
    destination_weather: model.market === 'INTL' ? null : destinationWeather, warnings: [] });
}

function staticResponse(path) {
  const entry = ASSETS[path === '/' ? '/index.html' : path];
  if (!entry) return new Response('Not found', { status: 404 });
  const bytes = Uint8Array.from(atob(entry.data), (c) => c.charCodeAt(0));
  return new Response(bytes, { headers: { 'content-type': entry.type, 'x-content-type-options': 'nosniff',
    'cache-control': path.startsWith('/assets/') ? 'public, max-age=31536000, immutable' : 'no-cache' } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith('/api/')) return staticResponse(url.pathname);
    if (url.pathname === '/api/v1/flight-delay/catalog' && request.method === 'GET') return Response.json(publicCatalog(env));
    if (url.pathname === '/api/v1/flight-delay/model' && request.method === 'GET') {
      try {
        const kr = modelFromEnvironment(env, 'KR'), us = modelFromEnvironment(env, 'US');
        let internationalReady = false, internationalExtraReady = false;
        try { modelFromEnvironment(env, 'INTL'); internationalReady = true; } catch { /* Other markets remain available. */ }
        try { modelFromEnvironment(env, 'INTL2'); internationalExtraReady = true; } catch { /* The other models remain available. */ }
        return Response.json({ ...modelStatus(us), model_id: 'flight-delay-market-router',
          version: `us:${us.version}; kr:${kr.version}`, metrics: null, international_ready: internationalReady,
          international_extra_ready: internationalExtraReady });
      } catch { return fail(503, 'flight model unavailable'); }
    }
    if (request.method !== 'POST' || !['/api/v1/flight-delay/weather', '/api/v1/flight-delay/predict'].includes(url.pathname)) return fail(404, 'not found');
    // Origin and body-size checks are not a rate limiter.
    if (url.origin !== PUBLIC_ORIGIN || request.headers.get('origin') !== PUBLIC_ORIGIN) return fail(403, 'request verification failed');
    if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get('content-type') ?? '')) return fail(415, 'application/json required');
    if (Number(request.headers.get('content-length') ?? 0) > 8192) return fail(413, 'request too large');
    let payload;
    try {
      const body = await request.text();
      if (new TextEncoder().encode(body).byteLength > 8192) return fail(413, 'request too large');
      payload = JSON.parse(body);
    } catch { return fail(400, 'invalid request'); }
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return fail(400, 'invalid request');
    if (url.pathname === '/api/v1/flight-delay/weather') return weather(payload);
    if (url.pathname === '/api/v1/flight-delay/predict') {
      const airport = AIRPORTS.get(payload.origin);
      if (!airport) return fail(422, 'invalid flight selection');
      const international = INTERNATIONAL_ROUTES.get(`${payload.origin}|${payload.destination}|${payload.airline}`);
      try { return await predict(payload, modelFromEnvironment(env, international ?? airport.market)); }
      catch { return fail(503, 'flight model unavailable'); }
    }
    return fail(404, 'not found');
  },
};
