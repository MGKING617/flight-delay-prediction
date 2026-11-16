<script lang="ts">
  import { onMount } from 'svelte';

  import { api } from '../api';
  import { calculateArrival } from '../flightTime';
  import AirportSearch from '../components/AirportSearch.svelte';
  import AirlineSearch from '../components/AirlineSearch.svelte';
  import { localizedCity } from '../components/airportSearch';
  import {
    factorLabel,
    localizedError,
    t,
    type Locale,
    type MessageKey,
  } from '../i18n';
  import type {
    FlightDelayCatalog,
    FlightDelayModelInfo,
    FlightDelayPrediction,
    FlightDelayRequest,
    FlightWeather,
  } from '../types';

  interface Props {
    locale?: Locale;
  }

  interface UiFailure {
    error: unknown;
    fallback: MessageKey;
  }

  let { locale = 'ko' }: Props = $props();

  let catalog = $state<FlightDelayCatalog | null>(null);
  let model = $state<FlightDelayModelInfo | null>(null);
  let loading = $state(true);
  let loadFailure = $state<UiFailure | null>(null);
  let weatherFailure = $state<UiFailure | null>(null);
  let arrivalWeatherFailure = $state<UiFailure | null>(null);
  let predictionFailure = $state<UiFailure | null>(null);
  let weatherBusy = $state(false);
  let arrivalWeatherBusy = $state(false);
  let predictionBusy = $state(false);
  let fetchedWeather = $state<FlightWeather | null>(null);
  let arrivalWeather = $state<FlightWeather | null>(null);
  let prediction = $state<FlightDelayPrediction | null>(null);

  let flightDate = $state(defaultFlightDate());
  let scheduledDeparture = $state('09:00');
  let arrivalDate = $state('');
  let scheduledArrival = $state('');
  let origin = $state('');
  let destination = $state('');
  let airline = $state('');
  let notice = $state<'airline' | 'route' | null>(null);
  let noticeDialog = $state<HTMLDialogElement>();
  let arrivalMode = $state<'direct' | 'duration'>('direct');
  let durationHours = $state<number | undefined>(undefined);
  let durationMinutes = $state<number | undefined>(undefined);
  let weatherRevision = 0;
  let arrivalWeatherRevision = 0;

  const today = localDate(new Date());
  const allAirports = $derived.by(() => {
    const airports = new Map((catalog?.international_airports ?? []).map((airport) => [airport.code, airport]));
    for (const airport of catalog?.airports ?? []) {
      const existing = airports.get(airport.code);
      airports.set(airport.code, { ...existing, ...airport, city: airport.city ?? existing?.city ?? '',
        country: airport.country ?? existing?.country ?? '', timezone: airport.timezone ?? existing?.timezone ?? '' });
    }
    return [...airports.values()];
  });
  const selectedOrigin = $derived(catalog?.airports.find((airport) => airport.code === origin));
  const selectedDestination = $derived(catalog?.airports.find((airport) => airport.code === destination));
  const market = $derived(selectedOrigin?.market);
  const supportedRoute = $derived(Boolean(selectedOrigin && selectedDestination
    && selectedOrigin.prediction_origin !== false && selectedOrigin.market === selectedDestination.market
    && origin !== destination));
  const allCarriers = $derived(catalog?.carriers ?? []);
  $effect(() => {
    if (notice && noticeDialog && !noticeDialog.open) noticeDialog.showModal();
  });
  const durationResult = $derived.by(() => {
    if (arrivalMode !== 'duration' || !origin || !destination || !flightDate || !scheduledDeparture
      || (durationHours === undefined && durationMinutes === undefined)) return null;
    const hours = durationHours ?? 0;
    const minutes = durationMinutes ?? 0;
    try {
      if (!Number.isInteger(hours) || hours < 0 || hours > 24 || !Number.isInteger(minutes) || minutes < 0 || minutes > 59) throw new Error('invalid duration');
      const originAirport = allAirports.find((airport) => airport.code === origin);
      const destinationAirport = allAirports.find((airport) => airport.code === destination);
      return { value: calculateArrival(flightDate, scheduledDeparture, originAirport?.timezone ?? '', destinationAirport?.timezone ?? '', hours * 60 + minutes), error: false };
    } catch {
      return { value: null, error: true };
    }
  });

  $effect(() => {
    if (arrivalMode !== 'duration') return;
    const result = durationResult?.value;
    arrivalDate = result?.date ?? '';
    scheduledArrival = result?.time ?? '';
    clearArrivalWeather();
  });
  const probabilityPercent = $derived(Math.round((prediction?.delay_probability ?? 0) * 100));
  const isDelayDecision = $derived(prediction?.predicted_class === 1);
  const evaluationMetrics = $derived(prediction?.model.metrics ?? null);
  const hasConfusionMatrix = $derived(
    ['true_negative', 'false_positive', 'false_negative', 'true_positive'].every(
      (key) => typeof evaluationMetrics?.[key] === 'number',
    ),
  );
  const loadError = $derived(
    loadFailure ? localizedError(locale, loadFailure.error, loadFailure.fallback) : '',
  );
  const weatherError = $derived(
    weatherFailure ? localizedError(locale, weatherFailure.error, weatherFailure.fallback) : '',
  );
  const arrivalWeatherError = $derived(
    arrivalWeatherFailure
      ? localizedError(locale, arrivalWeatherFailure.error, arrivalWeatherFailure.fallback)
      : '',
  );
  const predictionError = $derived(
    predictionFailure
      ? localizedError(locale, predictionFailure.error, predictionFailure.fallback)
      : '',
  );
  const availabilityError = $derived(
    !loading && model && !model.production_ready ? t(locale, 'modelUnavailable') : '',
  );
  const visibleFactors = $derived(prediction?.factors.slice(0, 3) ?? []);
  const maxContribution = $derived.by(() => {
    const values = prediction?.factors.map((factor) => Math.abs(factor.contribution)) ?? [];
    return Math.max(...values, 0.01);
  });

  onMount(() => {
    let current = true;
    void Promise.allSettled([api.flightDelayCatalog(), api.flightDelayModel()])
      .then(([catalogResult, modelResult]) => {
        if (!current) return;
        if (catalogResult.status === 'fulfilled') {
          catalog = catalogResult.value;
        } else {
          loadFailure = { error: catalogResult.reason, fallback: 'airportLoadFailed' };
        }
        if (modelResult.status === 'fulfilled') {
          model = modelResult.value;
        } else {
          loadFailure ??= { error: modelResult.reason, fallback: 'modelStatusFailed' };
        }
      })
      .finally(() => {
        if (current) loading = false;
      });
    return () => {
      current = false;
    };
  });

  function localDate(date: Date): string {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }

  function defaultFlightDate(): string {
    const date = new Date();
    date.setDate(date.getDate() + 1);
    return localDate(date);
  }

  function airportLabel(code: string): string {
    const airport = allAirports.find((item) => item.code === code);
    if (!airport) return code;
    return `${airport.code} · ${localizedCity(airport, locale)}`;
  }

  function clearFetchedWeather() {
    weatherRevision += 1;
    fetchedWeather = null;
    weatherFailure = null;
    prediction = null;
  }

  function clearArrivalWeather() {
    arrivalWeatherRevision += 1;
    arrivalWeather = null;
    arrivalWeatherFailure = null;
    prediction = null;
  }

  function changeDestination() {
    prediction = null;
    clearArrivalWeather();
    checkRoute();
  }

  function checkRoute() {
    if (!origin || !destination || !catalog || origin === destination) return;
    const from = catalog.airports.find((airport) => airport.code === origin);
    const to = catalog.airports.find((airport) => airport.code === destination);
    if (!from || !to || from.prediction_origin === false || from.market !== to.market) notice = 'route';
  }

  function selectOrigin() {
    const originMarket = catalog?.airports.find((airport) => airport.code === origin)?.market;
    if (origin && origin === destination) {
      destination = '';
      clearArrivalWeather();
    }
    const selectedCarrier = catalog?.carriers.find((carrier) => carrier.code === airline);
    if (selectedCarrier && originMarket && !selectedCarrier.markets.includes(originMarket)) {
      airline = '';
      notice = 'airline';
    } else {
      checkRoute();
    }
    clearFetchedWeather();
  }

  async function fetchWeather(): Promise<FlightWeather | null> {
    if (!origin || !flightDate || !scheduledDeparture) {
      weatherFailure = { error: null, fallback: 'selectRouteFirst' };
      return null;
    }
    weatherBusy = true;
    weatherFailure = null;
    const revision = weatherRevision;
    try {
      const weather = await api.flightWeather(
        {
          flight_date: flightDate,
          scheduled_departure: scheduledDeparture,
          origin,
        },
      );
      if (revision === weatherRevision) fetchedWeather = weather;
      return weather;
    } catch (error) {
      if (revision === weatherRevision) {
        fetchedWeather = null;
        weatherFailure = { error, fallback: 'weatherLoadFailed' };
      }
      return null;
    } finally {
      weatherBusy = false;
    }
  }

  async function fetchArrivalWeather() {
    const code = destination.trim().toUpperCase();
    if (!code || !arrivalDate || !scheduledArrival) {
      arrivalWeatherFailure = { error: null, fallback: 'selectDestination' };
      return;
    }
    arrivalWeatherBusy = true;
    arrivalWeatherFailure = null;
    const revision = arrivalWeatherRevision;
    try {
      const weather = await api.flightWeather(
        { flight_date: arrivalDate, scheduled_departure: scheduledArrival, origin: code },
      );
      if (revision === arrivalWeatherRevision) arrivalWeather = weather;
    } catch (error) {
      if (revision === arrivalWeatherRevision) {
        arrivalWeather = null;
        arrivalWeatherFailure = { error, fallback: 'weatherLoadFailed' };
      }
    } finally {
      arrivalWeatherBusy = false;
    }
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (predictionBusy || !catalog || !supportedRoute || !airline) return;
    predictionFailure = null;
    weatherFailure = null;

    const weather: FlightDelayRequest['weather'] = fetchedWeather
      ? {
          source: 'open_meteo_forecast',
          temperature_c: fetchedWeather.temperature_c,
          precipitation_mm: fetchedWeather.precipitation_mm,
          snowfall_cm: fetchedWeather.snowfall_cm,
          wind_speed_kmh: fetchedWeather.wind_speed_kmh,
          visibility_m: fetchedWeather.visibility_m,
        }
      : undefined;

    predictionBusy = true;
    try {
      const nextPrediction = await api.predictFlightDelay(
        {
          flight_date: flightDate,
          scheduled_departure: scheduledDeparture,
          origin,
          destination,
          airline,
          weather,
        },
      );
      prediction = nextPrediction;
      model = nextPrediction.model;
    } catch (error) {
      prediction = null;
      predictionFailure = { error, fallback: 'predictionFailed' };
    } finally {
      predictionBusy = false;
    }
  }

  function metric(name: string): number | null {
    const value = evaluationMetrics?.[name];
    return typeof value === 'number' && Number.isFinite(value) ? value : null;
  }

  function metricText(name: string): string {
    const value = metric(name);
    return value === null ? '—' : value.toFixed(3);
  }

  function countText(name: string): string {
    const value = metric(name);
    return value === null ? '—' : Math.round(value).toLocaleString(locale === 'ko' ? 'ko-KR' : 'en-US');
  }

  function displayDate(value: string): string {
    const date = new Date(`${value}T00:00:00`);
    return new Intl.DateTimeFormat(locale === 'ko' ? 'ko-KR' : 'en-US', {
      month: 'short',
      day: 'numeric',
      weekday: 'short',
    }).format(date);
  }
</script>

<main class="prediction-page" id="main-content" tabindex="-1">
  <header class="workspace-heading">
    <h1>{t(locale, 'predictionHeading')}</h1>
  </header>

  {#if loadError || availabilityError}
    <p class="inline-alert" role="alert">{loadError || availabilityError}</p>
  {/if}

  <div class="prediction-layout">
    <form class="flight-form" onsubmit={submit}>
      <fieldset disabled={loading || predictionBusy}>
        <legend>{t(locale, 'flight')}</legend>

        <div class="route-grid">
          <AirportSearch id="origin-airport" label={t(locale, 'origin')} airports={allAirports} {locale} bind:value={origin} exclude={destination} onSelectionChange={selectOrigin} />
          <span class="route-arrow" aria-hidden="true">→</span>
          <AirportSearch id="destination-airport" label={t(locale, 'destination')} airports={allAirports} {locale} bind:value={destination} exclude={origin} onSelectionChange={changeDestination} />
        </div>

        <div class="form-grid form-grid--time">
          <label>
            <span>{t(locale, 'departureDate')}</span>
            <input required type="date" min={today} bind:value={flightDate} oninput={clearFetchedWeather} />
          </label>
          <label>
            <span>{t(locale, 'scheduledTime')}</span>
            <input required type="time" bind:value={scheduledDeparture} oninput={clearFetchedWeather} />
          </label>
        </div>

        <AirlineSearch carriers={allCarriers} {locale} {market} bind:value={airline} onSelectionChange={() => { prediction = null; }} onUnsupported={() => { notice = 'airline'; }} />

        <p class="weather-window">{t(locale, 'weatherWindow')}</p>
        <div class="weather-tools weather-tools--origin">
          <div>
            <strong>{t(locale, 'originWeather')}</strong>
            {#if origin}<span>{airportLabel(origin)} · {scheduledDeparture}</span>{/if}
          </div>
          <button
            class="button button--outline"
            type="button"
            disabled={weatherBusy || !origin}
            onclick={fetchWeather}
          >{weatherBusy
              ? t(locale, 'weatherLoading')
              : fetchedWeather
                ? t(locale, 'refresh')
                : t(locale, 'loadWeather')}</button>
        </div>

        {#if fetchedWeather}
          <div class="weather-strip" aria-label={t(locale, 'forecastWeather')}>
            <span><b>{fetchedWeather.temperature_c.toFixed(1)}°</b>{t(locale, 'temperature')}</span>
            <span><b>{fetchedWeather.precipitation_mm.toFixed(1)} mm</b>{t(locale, 'precipitation')}</span>
            <span><b>{fetchedWeather.wind_speed_kmh.toFixed(1)} km/h</b>{t(locale, 'wind')}</span>
            <span><b>{Math.round(fetchedWeather.visibility_m / 1000)} km</b>{t(locale, 'visibility')}</span>
          </div>
        {/if}

        {#if weatherError}
          <p class="field-error" role="alert">{weatherError}</p>
        {/if}

        <div class="arrival-section">
          <div class="arrival-mode" role="group" aria-label={t(locale, 'arrivalInputMode')}>
            <label><input type="radio" name="arrival-mode" value="direct" bind:group={arrivalMode} /> {t(locale, 'directArrival')}</label>
            <label><input type="radio" name="arrival-mode" value="duration" bind:group={arrivalMode} /> {t(locale, 'durationArrival')}</label>
          </div>
          {#if arrivalMode === 'duration'}
            <div class="form-grid form-grid--time">
              <label><span>{t(locale, 'durationHours')}</span><input type="number" min="0" max="24" step="1" bind:value={durationHours} /></label>
              <label><span>{t(locale, 'durationMinutes')}</span><input type="number" min="0" max="59" step="1" bind:value={durationMinutes} /></label>
            </div>
            {#if durationResult?.error}<p class="field-error" role="alert">{t(locale, 'arrivalCalculationFailed')}</p>{/if}
          {/if}
          <div class="form-grid form-grid--time">
            <label>
              <span>{t(locale, 'arrivalDate')}</span>
              <input type="date" readonly={arrivalMode === 'duration'} bind:value={arrivalDate} oninput={clearArrivalWeather} />
            </label>
            <label>
              <span>{t(locale, 'arrivalTime')}</span>
              <input type="time" readonly={arrivalMode === 'duration'} bind:value={scheduledArrival} oninput={clearArrivalWeather} />
            </label>
          </div>
          <div class="weather-tools weather-tools--arrival">
            <div>
              <strong>{t(locale, 'arrivalWeather')}</strong>
              {#if destination && scheduledArrival}<span>{airportLabel(destination)} · {scheduledArrival}</span>{/if}
            </div>
            <button
              class="button button--outline"
              type="button"
              aria-label={t(locale, 'loadArrivalWeather')}
              disabled={arrivalWeatherBusy || !destination || !arrivalDate || !scheduledArrival}
              onclick={fetchArrivalWeather}
            >{arrivalWeatherBusy
                ? t(locale, 'weatherLoading')
                : arrivalWeather
                  ? t(locale, 'refresh')
                  : t(locale, 'loadWeather')}</button>
          </div>
          {#if arrivalWeather}
            <div class="weather-strip" aria-label={t(locale, 'arrivalWeather')}>
              <span><b>{arrivalWeather.temperature_c.toFixed(1)}°</b>{t(locale, 'temperature')}</span>
              <span><b>{arrivalWeather.precipitation_mm.toFixed(1)} mm</b>{t(locale, 'precipitation')}</span>
              <span><b>{arrivalWeather.wind_speed_kmh.toFixed(1)} km/h</b>{t(locale, 'wind')}</span>
              <span><b>{Math.round(arrivalWeather.visibility_m / 1000)} km</b>{t(locale, 'visibility')}</span>
            </div>
            {#if arrivalWeather.forecast_time}
              <p class="forecast-time">{t(locale, 'forecastAt', {
                  time: arrivalWeather.forecast_time.slice(0, 16).replace('T', ' '),
                })}</p>
            {/if}
          {/if}
          {#if arrivalWeatherError}
            <p class="field-error" role="alert">{arrivalWeatherError}</p>
          {/if}
        </div>
        <p class="weather-note">{t(locale, 'weatherNotInModel')}</p>
      </fieldset>

      <button class="predict-button" type="submit" disabled={loading || predictionBusy || !catalog || !supportedRoute || !airline || Boolean(availabilityError)}>
        {predictionBusy ? t(locale, 'calculating') : t(locale, 'calculateRisk')}
      </button>
    </form>

    <section class="result-panel" aria-labelledby="result-title" aria-live="polite">
      <h2 id="result-title">{t(locale, 'predictionResult')}</h2>

      {#if predictionError}
        <div class="result-empty result-empty--error" role="alert">
          <p>{predictionError}</p>
        </div>
      {:else if !prediction}
        <div class="result-empty" aria-hidden="true"></div>
      {:else}
        <div class="result-hero">
          <div class="result-probability" aria-label={t(locale, 'delayProbability', { percent: probabilityPercent })}>
            <span>{t(locale, 'delayProbabilityLabel')}</span>
            <strong>{probabilityPercent}<small>%</small></strong>
            <p>{t(locale, market === 'KR' ? 'overMinutes' : 'atLeastMinutes', {
                count: prediction.delay_threshold_minutes,
              })}</p>
          </div>
          <div class="result-verdict">
            <h3>{isDelayDecision ? t(locale, 'delayLikely') : t(locale, 'onTimeLikely')}</h3>
            <p>{origin} → {destination}</p>
            <small>{displayDate(flightDate)} · {scheduledDeparture} · {airline}</small>
          </div>
        </div>

        <div class="probability-track" aria-hidden="true">
          <i class:prediction-positive={isDelayDecision} style={`width:${prediction.delay_probability * 100}%`}></i>
        </div>

        {#if visibleFactors.length}
          <section class="factor-list" aria-label={t(locale, 'keyFactors')}>
            <h3>{t(locale, 'keyFactors')}</h3>
            {#each visibleFactors as factor (factor.feature)}
              <div class="factor-row">
                <div>
                  <strong>{factorLabel(locale, factor.feature, factor.label)}</strong>
                  <span class:decrease={factor.direction === 'decrease'}>
                    {factor.direction === 'decrease' ? t(locale, 'decrease') : t(locale, 'increase')}
                  </span>
                </div>
                <div class="factor-bar" aria-hidden="true">
                  <i
                    class:decrease={factor.direction === 'decrease'}
                    style={`width:${Math.max(8, Math.abs(factor.contribution) / maxContribution * 100)}%`}
                  ></i>
                </div>
              </div>
            {/each}
          </section>
        {/if}

        {#if evaluationMetrics}
          <details class="model-evaluation">
            <summary>{t(locale, 'modelPerformance')}</summary>
            <div class="evaluation-body">
              <p>{prediction.model.test_rows
                  ? t(locale, 'testSamples', { count: prediction.model.test_rows })
                  : ''} · {t(locale, 'modelDecisionRule', {
                    percent: Math.round(prediction.model.decision_threshold * 100),
                  })}</p>
              <dl class="metric-board">
                <div><dt>{t(locale, 'accuracy')}</dt><dd>{metricText('accuracy')}</dd></div>
                <div><dt>{t(locale, 'precision')}</dt><dd>{metricText('precision')}</dd></div>
                <div><dt>{t(locale, 'recall')}</dt><dd>{metricText('recall')}</dd></div>
                <div><dt>{t(locale, 'f1Score')}</dt><dd>{metricText('f1')}</dd></div>
                <div><dt>{t(locale, 'rocAuc')}</dt><dd>{metricText('roc_auc')}</dd></div>
                <div><dt>{t(locale, 'brierScore')}</dt><dd>{metricText('brier_score')}</dd></div>
              </dl>

              {#if hasConfusionMatrix}
                <details class="confusion-panel">
                  <summary>{t(locale, 'confusionMatrix')}</summary>
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">{t(locale, 'actualClass')}</th>
                        <th scope="col">{t(locale, 'predictedNormal')}</th>
                        <th scope="col">{t(locale, 'predictedDelay')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <th scope="row">{t(locale, 'actualNormal')}</th>
                        <td>{countText('true_negative')}</td>
                        <td>{countText('false_positive')}</td>
                      </tr>
                      <tr>
                        <th scope="row">{t(locale, 'actualDelay')}</th>
                        <td>{countText('false_negative')}</td>
                        <td>{countText('true_positive')}</td>
                      </tr>
                    </tbody>
                  </table>
                </details>
              {/if}
            </div>
          </details>
        {/if}
      {/if}
    </section>
  </div>
</main>

<dialog class="support-dialog" bind:this={noticeDialog} aria-labelledby="support-notice-title"
  onclose={() => { notice = null; }} oncancel={() => { notice = null; }}>
  {#if notice}
    <h2 id="support-notice-title">{t(locale, notice === 'airline' ? 'unsupportedAirlineTitle' : 'unsupportedRouteTitle')}</h2>
    <p>{t(locale, notice === 'airline' ? 'unsupportedAirlineMessage' : 'unsupportedRouteMessage')}</p>
    <button type="button" class="button button--outline" onclick={() => { notice = null; noticeDialog?.close(); }}>{t(locale, 'closeNotice')}</button>
  {/if}
</dialog>
