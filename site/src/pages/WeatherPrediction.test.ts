import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PredictionPage from './PredictionPage.svelte';

const mocks = vi.hoisted(() => ({
  flightDelayCatalog: vi.fn(), flightDelayModel: vi.fn(), flightWeather: vi.fn(), predictFlightDelay: vi.fn(),
  airportForecast: vi.fn(),
}));
vi.mock('../api', () => ({ api: mocks, ApiError: class ApiError extends Error {} }));
vi.mock('../forecast', () => ({ airportForecast: mocks.airportForecast }));

const domestic_categories = { KR: { origins: ['GMP', 'CJU'], destinations: ['GMP', 'CJU'], airlines: ['KE'] }, US: { origins: ['JFK', 'LAX'], destinations: ['JFK', 'LAX'], airlines: ['DL'] } };

const weather = { source: 'open_meteo_forecast', forecast_time: null, temperature_c: 18,
  precipitation_mm: 1, snowfall_cm: 0, wind_speed_kmh: 12, visibility_m: null };
const model = { mode: 'trained_logistic', production_ready: true, model_id: 'fixture', version: '1',
  metrics: null, decision_threshold: 0.5 };

async function select(label: string, code: string) {
  const input = await screen.findByRole('combobox', { name: label });
  await waitFor(() => expect(input).toBeEnabled());
  await fireEvent.focus(input);
  await fireEvent.input(input, { target: { value: code } });
  await fireEvent.click(screen.getByRole('option', { name: new RegExp(`^${code}\\b`) }));
}

describe('two-airport forecast prediction', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories, international_airports: [], airports: [
      { code: 'GMP', city: 'Seoul', name: 'Gimpo', market: 'KR', timezone: 'Asia/Seoul' },
      { code: 'CJU', city: 'Jeju', name: 'Jeju', market: 'KR', timezone: 'Asia/Seoul' },
    ], carriers: [{ code: 'KE', name: 'Korean Air', markets: ['KR'] }] });
    mocks.flightDelayModel.mockResolvedValue(model);
    mocks.airportForecast.mockResolvedValue(weather);
    mocks.predictFlightDelay.mockResolvedValue({ prediction_id: 'fixture', delay_probability: 0.2,
      predicted_class: 0, delay_threshold_minutes: 15, factors: [], model,
      weather, destination_weather: weather, warnings: [] });
  });

  it('requires arrival time and submits it for server-side forecast lookup', async () => {
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'CJU');
    await select('항공사', 'KE');
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    expect(mocks.predictFlightDelay).not.toHaveBeenCalled();
    await fireEvent.input(screen.getByLabelText('도착 예정일 (현지)'), { target: { value: '2026-11-09' } });
    await fireEvent.input(screen.getByLabelText('도착 예정 시각 (현지)'), { target: { value: '11:00' } });
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    await waitFor(() => expect(mocks.predictFlightDelay).toHaveBeenCalledWith(expect.objectContaining({
      origin: 'GMP', destination: 'CJU', arrival_date: '2026-11-09', scheduled_arrival: '11:00',
      origin_forecast: weather, destination_forecast: weather,
    })));
    expect(await screen.findByText('20')).toBeInTheDocument();
    expect(screen.getAllByText('18.0°')).toHaveLength(2);
  });

  it('shows a weather error instead of a fabricated result', async () => {
    mocks.predictFlightDelay.mockRejectedValue(new Error('weather provider returned no hourly data'));
    render(PredictionPage, { locale: 'en' });
    await select('Origin', 'GMP');
    await select('Destination', 'CJU');
    await select('Airline', 'KE');
    await fireEvent.input(screen.getByLabelText('Arrival date (local)'), { target: { value: '2026-11-09' } });
    await fireEvent.input(screen.getByLabelText('Arrival time (local)'), { target: { value: '11:00' } });
    await fireEvent.click(screen.getByRole('button', { name: 'Check delay probability' }));
    expect(await screen.findByText('No forecast data is available for the selected time.')).toBeInTheDocument();
    expect(screen.queryByText('20')).not.toBeInTheDocument();
  });

  it('locks inputs while waiting and discards a stale prediction after a forced input change', async () => {
    let resolve!: (value: unknown) => void;
    mocks.predictFlightDelay.mockReturnValue(new Promise((done) => { resolve = done; }));
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'CJU');
    await select('항공사', 'KE');
    await fireEvent.input(screen.getByLabelText('도착 예정일 (현지)'), { target: { value: '2030-11-09' } });
    await fireEvent.input(screen.getByLabelText('도착 예정 시각 (현지)'), { target: { value: '11:00' } });
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    await waitFor(() => expect(mocks.predictFlightDelay).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('combobox', { name: '출발지' })).toBeDisabled();
    expect(screen.getByLabelText('예정 시각')).toBeDisabled();
    // Programmatic event deliberately bypasses the fieldset's native input lock.
    await fireEvent.input(screen.getByLabelText('예정 시각'), { target: { value: '10:00' } });
    resolve({ prediction_id: 'old', delay_probability: 0.2, predicted_class: 0,
      delay_threshold_minutes: 15, factors: [], model, weather, destination_weather: weather, warnings: [] });
    await waitFor(() => expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeEnabled());
    expect(screen.queryByText('20')).not.toBeInTheDocument();
  });

  it('does not submit mixed conditions when selection changes while forecasts are pending', async () => {
    let resolve!: (value: unknown) => void;
    const pending = new Promise((done) => { resolve = done; });
    mocks.airportForecast.mockReturnValue(pending);
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'CJU');
    await select('항공사', 'KE');
    await fireEvent.input(screen.getByLabelText('도착 예정일 (현지)'), { target: { value: '2030-11-09' } });
    await fireEvent.input(screen.getByLabelText('도착 예정 시각 (현지)'), { target: { value: '11:00' } });
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    await waitFor(() => expect(mocks.airportForecast).toHaveBeenCalledTimes(2));
    await fireEvent.input(screen.getByLabelText('예정 시각'), { target: { value: '10:00' } });
    resolve(weather);
    await waitFor(() => expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeEnabled());
    expect(mocks.predictFlightDelay).not.toHaveBeenCalled();
  });

  it('hides domestic categories absent from the loaded model', async () => {
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories,
      airports: ['GMP', 'CJU', 'YNY'].map((code) => ({ code, name: code, city: code, market: 'KR' })),
      carriers: ['KE', 'YP', '4H', '4V'].map((code) => ({ code, name: code, markets: ['KR'] })) });
    render(PredictionPage);
    await select('출발지', 'GMP');
    await fireEvent.focus(screen.getByRole('combobox', { name: '도착지' }));
    expect(screen.queryByRole('option', { name: /^YNY/ })).not.toBeInTheDocument();
    await select('도착지', 'CJU');
    await fireEvent.focus(screen.getByRole('combobox', { name: '항공사' }));
    for (const code of ['YP', '4H', '4V']) expect(screen.queryByRole('option', { name: new RegExp(`^${code}`) })).not.toBeInTheDocument();
  });

  it('identifies the airport and actual forecast range when prediction weather is unavailable', async () => {
    mocks.airportForecast.mockImplementation(async (airport: { code: string }) => {
      if (airport.code === 'CJU') throw new Error('weather forecast available from 2026-11-11T09:00 to 2026-11-21T21:00 (local)');
      return weather;
    });
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'CJU');
    await select('항공사', 'KE');
    await fireEvent.input(screen.getByLabelText('도착 예정일 (현지)'), { target: { value: '2026-11-30' } });
    await fireEvent.input(screen.getByLabelText('도착 예정 시각 (현지)'), { target: { value: '11:00' } });
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    expect(await screen.findByText('CJU · 예보 기간을 벗어났어요. 조회 가능: 2026-11-11 09:00 ~ 2026-11-21 21:00 (공항 현지 시간)')).toBeInTheDocument();
    expect(mocks.predictFlightDelay).not.toHaveBeenCalled();
  });

  it('searches airlines in Korean and calculates arrival before fetching destination weather', async () => {
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'CJU');
    const carrier = screen.getByRole('combobox', { name: '항공사' });
    await fireEvent.focus(carrier);
    await fireEvent.input(carrier, { target: { value: '대한' } });
    await fireEvent.click(screen.getByRole('option', { name: /KE.*대한항공/ }));
    await fireEvent.input(screen.getByLabelText('출발일'), { target: { value: '2030-11-12' } });
    await fireEvent.input(screen.getByLabelText('예정 시각'), { target: { value: '23:30' } });
    await fireEvent.click(screen.getByLabelText('비행시간으로 계산'));
    await fireEvent.input(screen.getByLabelText('비행시간 · 시간'), { target: { value: '1' } });
    await fireEvent.input(screen.getByLabelText('비행시간 · 분'), { target: { value: '30' } });
    await waitFor(() => expect(screen.getByLabelText('도착 예정일 (현지)')).toHaveValue('2030-11-13'));
    expect(screen.getByLabelText('도착 예정 시각 (현지)')).toHaveValue('01:00');
    await fireEvent.click(screen.getByRole('button', { name: '도착지 날씨 불러오기' }));
    await waitFor(() => expect(mocks.airportForecast).toHaveBeenCalledWith(expect.objectContaining({ code: 'CJU' }), '2030-11-13', '01:00'));
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    await waitFor(() => expect(mocks.predictFlightDelay).toHaveBeenCalledWith(expect.objectContaining({ airline: 'KE', arrival_date: '2030-11-13', scheduled_arrival: '01:00' })));
    await fireEvent.input(screen.getByLabelText('비행시간 · 시간'), { target: { value: '2' } });
    await waitFor(() => expect(screen.getByLabelText('도착 예정 시각 (현지)')).toHaveValue('02:00'));
    expect(screen.queryByText('20')).not.toBeInTheDocument();
  });

  it('only offers airlines that can be used on the selected route', async () => {
    render(PredictionPage);
    await select('출발지', 'GMP');
    expect(screen.getByRole('combobox', { name: '항공사' })).toBeDisabled();
    await select('도착지', 'CJU');
    const input = screen.getByRole('combobox', { name: '항공사' });
    await fireEvent.focus(input);
    await fireEvent.input(input, { target: { value: '에미레이트' } });
    expect(screen.queryByRole('option', { name: /에미레이트/ })).not.toBeInTheDocument();
    await select('항공사', 'KE');
    expect(input).toHaveValue('KE · Korean Air / 대한항공');
  });

  it('hides unsupported destinations from the selection', async () => {
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories, international_airports: [
      { code: 'NRT', city: 'Tokyo', name: 'Narita', country: 'Japan', timezone: 'Asia/Tokyo' },
    ], airports: [{ code: 'GMP', city: 'Seoul', name: 'Gimpo', market: 'KR', timezone: 'Asia/Seoul' },
      { code: 'CJU', city: 'Jeju', name: 'Jeju', market: 'KR', timezone: 'Asia/Seoul' }],
    carriers: [{ code: 'KE', name: 'Korean Air', markets: ['KR'] }] });
    render(PredictionPage, { locale: 'en' });
    await select('Origin', 'GMP');
    const destination = screen.getByRole('combobox', { name: 'Destination' });
    await fireEvent.focus(destination);
    await fireEvent.input(destination, { target: { value: 'NRT' } });
    expect(screen.queryByRole('option', { name: /^NRT/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Check delay probability' })).toBeDisabled();
    expect(mocks.predictFlightDelay).not.toHaveBeenCalled();
  });

  it('clears dependent choices when changing the origin', async () => {
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'CJU');
    await select('항공사', 'KE');
    await fireEvent.input(screen.getByRole('combobox', { name: '출발지' }), { target: { value: 'CJU' } });
    expect(screen.getByRole('combobox', { name: '도착지' })).toHaveValue('');
    expect(screen.getByRole('combobox', { name: '항공사' })).toHaveValue('');
    expect(screen.getByRole('combobox', { name: '항공사' })).toBeDisabled();
  });

  it('predicts a supported international flight with origin weather only', async () => {
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories, international_airports: [
      { code: 'NRT', city: 'Tokyo', name: 'Narita', country: 'Japan', timezone: 'Asia/Tokyo' },
    ], airports: [{ code: 'GMP', city: 'Seoul', name: 'Gimpo', market: 'KR', timezone: 'Asia/Seoul' }],
    carriers: [{ code: 'KE', name: 'Korean Air', markets: ['KR', 'INTL'] }],
    international_routes: [{ origin: 'GMP', destination: 'NRT', airline: 'KE' }] });
    mocks.flightDelayModel.mockResolvedValue({ ...model, international_ready: true });
    mocks.predictFlightDelay.mockResolvedValue({ prediction_id: 'fixture', delay_probability: 0.2,
      predicted_class: 1, delay_threshold_minutes: 15, factors: [],
      model: { ...model, model_id: 'international-fixture', production_ready: false },
      weather, destination_weather: null, warnings: [] });
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'NRT');
    await select('항공사', 'KE');
    expect(screen.getByText('국제선 모델은 검증 중이며 출발지 날씨만 반영합니다.')).toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));
    await waitFor(() => expect(mocks.predictFlightDelay).toHaveBeenCalledWith(expect.objectContaining({
      origin: 'GMP', destination: 'NRT', origin_forecast: weather, destination_forecast: undefined,
    })));
    expect(mocks.airportForecast).toHaveBeenCalledTimes(1);
    expect(await screen.findByText('20')).toBeInTheDocument();
    expect(screen.getByText('15분 이상 지연')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeEnabled();
  });

  it('enables a route served by the second international model', async () => {
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories, international_airports: [
      { code: 'TPE', city: 'Taipei', name: 'Taoyuan', country: 'Taiwan', timezone: 'Asia/Taipei' },
    ], airports: [{ code: 'GMP', city: 'Seoul', name: 'Gimpo', market: 'KR', timezone: 'Asia/Seoul' }],
    carriers: [{ code: 'KE', name: 'Korean Air', markets: ['KR', 'INTL'] }],
    international_routes: [{ origin: 'GMP', destination: 'TPE', airline: 'KE', model: 'INTL2' }] });
    mocks.flightDelayModel.mockResolvedValue({ ...model, international_ready: true, international_extra_ready: true });
    render(PredictionPage);
    await select('출발지', 'GMP');
    await select('도착지', 'TPE');
    await select('항공사', 'KE');
    expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeEnabled();
  });

  it('keeps a new route unavailable if its model is missing', async () => {
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories, international_airports: [
      { code: 'TPE', city: 'Taipei', name: 'Taoyuan', country: 'Taiwan', timezone: 'Asia/Taipei' },
      { code: 'NRT', city: 'Tokyo', name: 'Narita', country: 'Japan', timezone: 'Asia/Tokyo' },
    ], airports: [{ code: 'GMP', city: 'Seoul', name: 'Gimpo', market: 'KR', timezone: 'Asia/Seoul' }],
    carriers: [{ code: 'KE', name: 'Korean Air', markets: ['KR', 'INTL'] }],
    international_routes: [{ origin: 'GMP', destination: 'TPE', airline: 'KE', model: 'INTL2' },
      { origin: 'GMP', destination: 'NRT', airline: 'KE' }] });
    mocks.flightDelayModel.mockResolvedValue({ ...model, international_ready: true, international_extra_ready: false });
    render(PredictionPage);
    await select('출발지', 'GMP');
    const destination = screen.getByRole('combobox', { name: '도착지' });
    await fireEvent.focus(destination);
    await fireEvent.input(destination, { target: { value: 'TPE' } });
    expect(screen.queryByRole('option', { name: /^TPE/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeDisabled();
    expect(mocks.predictFlightDelay).not.toHaveBeenCalled();
  });

  it('searches in English and recalculates local arrival when the departure date changes', async () => {
    mocks.flightDelayCatalog.mockResolvedValue({ domestic_categories, international_airports: [], airports: [
      { code: 'JFK', city: 'New York', name: 'Kennedy', market: 'US', timezone: 'America/New_York' },
      { code: 'LAX', city: 'Los Angeles', name: 'Los Angeles', market: 'US', timezone: 'America/Los_Angeles' },
    ], carriers: [{ code: 'DL', name: 'Delta Air Lines', markets: ['US'] }] });
    render(PredictionPage, { locale: 'en' });
    await select('Origin', 'JFK');
    await select('Destination', 'LAX');
    const carrier = screen.getByRole('combobox', { name: 'Airline' });
    await fireEvent.focus(carrier);
    await fireEvent.input(carrier, { target: { value: 'delta' } });
    await fireEvent.keyDown(carrier, { key: 'Enter' });
    expect(carrier).toHaveValue('DL · Delta Air Lines');
    await fireEvent.input(screen.getByLabelText('Departure date'), { target: { value: '2026-12-01' } });
    await fireEvent.input(screen.getByLabelText('Scheduled time'), { target: { value: '09:00' } });
    await fireEvent.click(screen.getByLabelText('Calculate from flight duration'));
    await fireEvent.input(screen.getByLabelText('Flight duration · hours'), { target: { value: '6' } });
    await waitFor(() => expect(screen.getByLabelText('Arrival time (local)')).toHaveValue('12:00'));
    await fireEvent.input(screen.getByLabelText('Scheduled time'), { target: { value: '23:00' } });
    await waitFor(() => expect(screen.getByLabelText('Arrival date (local)')).toHaveValue('2026-12-02'));
    expect(screen.getByLabelText('Arrival time (local)')).toHaveValue('02:00');
  });
});
