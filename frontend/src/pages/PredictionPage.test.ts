import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { api } from '../api';
import type {
  FlightDelayCatalog,
  FlightDelayModelInfo,
  FlightDelayPrediction,
  FlightWeather,
} from '../types';
import PredictionPage from './PredictionPage.svelte';

const mocks = vi.hoisted(() => ({
  flightDelayCatalog: vi.fn(),
  flightDelayModel: vi.fn(),
  flightWeather: vi.fn(),
  predictFlightDelay: vi.fn(),
}));

vi.mock('../api', () => ({
  ApiError: class ApiError extends Error {
    readonly status = 400;
  },
  api: mocks,
}));

const catalog: FlightDelayCatalog = {
  delay_threshold_minutes: 15,
  international_airports: [
    { code: 'NRT', name: 'Narita International', city: 'Tokyo', country: 'Japan', timezone: 'Asia/Tokyo' },
    { code: 'LAX', name: 'Los Angeles International', city: 'Los Angeles', country: 'United States', timezone: 'America/Los_Angeles' },
  ],
  airports: [
    { code: 'JFK', name: 'John F. Kennedy International', city: 'New York', market: 'US' },
    { code: 'LAX', name: 'Los Angeles International', city: 'Los Angeles', market: 'US' },
    { code: 'ICN', name: 'Incheon International', city: 'Incheon', market: 'KR' },
    { code: 'CJU', name: 'Jeju International', city: 'Jeju', market: 'KR' },
    {
      code: 'KWJ',
      name: 'Gwangju Airport',
      city: 'Gwangju',
      market: 'KR',
      prediction_origin: false,
    },
  ],
  carriers: [
    { code: 'DL', name: 'Delta Air Lines', markets: ['US'] },
    { code: 'KE', name: 'Korean Air', markets: ['KR'] },
  ],
};

const model: FlightDelayModelInfo = {
  mode: 'trained_logistic',
  production_ready: true,
  model_id: 'flight-delay-logistic',
  version: '1',
  delay_threshold_minutes: 15,
  trained_at: null,
  training_period: null,
  split_strategy: null,
  metrics: {
    accuracy: 0.783,
    precision: 0.356,
    recall: 0.012,
    f1: 0.023,
    roc_auc: 0.781,
    brier_score: 0.16,
    true_negative: 130_373,
    false_positive: 760,
    false_negative: 35_542,
    true_positive: 421,
  },
  decision_threshold: 0.5,
  positive_class: 1,
  training_rows: 349_710,
  test_rows: 167_096,
  error: null,
};

const weather: FlightWeather = {
  source: 'open_meteo_forecast',
  forecast_time: '2026-10-08T09:00:00-04:00',
  temperature_c: 18.2,
  precipitation_mm: 4.5,
  snowfall_cm: 0,
  wind_speed_kmh: 31,
  visibility_m: 8_000,
};

const prediction: FlightDelayPrediction = {
  prediction_id: 'prediction-1234',
  delay_probability: 0.72,
  predicted_class: 1,
  delay_threshold_minutes: 15,
  factors: [
    { feature: 'origin_JFK', label: '출발 공항 JFK', direction: 'increase', contribution: 0.14 },
    { feature: 'hour_sin', label: '출발 시각', direction: 'decrease', contribution: -0.03 },
  ],
  model,
  weather,
  warnings: [],
};

async function fillFlight() {
  await selectAirport('출발지', 'JFK');
  await selectAirport('도착지', 'LAX');
  await selectAirport('항공사', 'DL');
}

async function selectAirport(label: string, code: string) {
  const input = await screen.findByRole('combobox', { name: label });
  await waitFor(() => expect(input).toBeEnabled());
  await fireEvent.focus(input);
  await fireEvent.input(input, { target: { value: code } });
  await fireEvent.click(screen.getByRole('option', { name: new RegExp(`^${code}\\b`) }));
}

describe('PredictionPage', () => {
  beforeEach(() => {
    mocks.flightDelayCatalog.mockResolvedValue(catalog);
    mocks.flightDelayModel.mockResolvedValue(model);
    mocks.flightWeather.mockResolvedValue(weather);
    mocks.predictFlightDelay.mockResolvedValue(prediction);
  });

  it('loads Open-Meteo weather and renders the returned prediction', async () => {
    render(PredictionPage);
    await fillFlight();

    await fireEvent.click(screen.getByRole('button', { name: '날씨 불러오기' }));
    expect(await screen.findByText('18.2°')).toBeInTheDocument();
    expect(api.flightWeather).toHaveBeenCalledWith(
      expect.objectContaining({ origin: 'JFK', scheduled_departure: '09:00' }),
    );

    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));

    expect(await screen.findByText('72')).toBeInTheDocument();
    expect(screen.getByText('지연 확률')).toBeInTheDocument();
    expect(screen.getByText('지연 가능성이 높아요')).toBeInTheDocument();
    expect(screen.getByText('출발 공항 JFK')).toBeInTheDocument();
    expect(screen.getByText('예측에 영향을 준 항목')).toBeInTheDocument();
    expect(screen.queryByText('+0.140')).not.toBeInTheDocument();
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();

    const evaluation = screen.getByText('모델 성능 보기').closest('details');
    expect(evaluation).toBeInTheDocument();
    expect(evaluation).not.toHaveAttribute('open');
    expect(api.predictFlightDelay).toHaveBeenCalledWith(
      expect.objectContaining({
        origin: 'JFK',
        destination: 'LAX',
        airline: 'DL',
        weather: expect.objectContaining({ source: 'open_meteo_forecast' }),
      }),
    );
  });

  it('renders the full prediction flow in English', async () => {
    render(PredictionPage, { locale: 'en' });
    await selectAirport('Origin', 'JFK');
    await selectAirport('Destination', 'LAX');
    await selectAirport('Airline', 'DL');

    await fireEvent.click(screen.getByRole('button', { name: 'Load weather' }));
    expect(await screen.findByLabelText('Forecast weather values')).toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: 'Check delay probability' }));

    expect(await screen.findByText(/Delay.*likely/i)).toBeInTheDocument();
    expect(screen.getByText('Delay probability')).toBeInTheDocument();
    expect(screen.getByText('Origin airport JFK')).toBeInTheDocument();
    expect(screen.getByText('Key factors')).toBeInTheDocument();
    expect(screen.queryByText('DELAY = 1')).not.toBeInTheDocument();
    expect(screen.queryByText(/0.72 ≥ 0.50/)).not.toBeInTheDocument();

    const evaluation = screen.getByText('View model performance').closest('details');
    expect(evaluation).toBeInTheDocument();
    expect(evaluation).not.toHaveAttribute('open');
  });

  it('allows schedule-only prediction without loading reference weather', async () => {
    render(PredictionPage);
    await fillFlight();
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));

    await waitFor(() => expect(api.predictFlightDelay).toHaveBeenCalled());
    expect(api.flightWeather).not.toHaveBeenCalled();
    expect(api.predictFlightDelay).toHaveBeenCalledWith(
      expect.objectContaining({
        origin: 'JFK',
        weather: undefined,
      }),
    );
  });

  it('uses the model result for the plain-language verdict without a threshold control', async () => {
    mocks.predictFlightDelay.mockResolvedValue({
      ...prediction,
      predicted_class: 0,
    });

    render(PredictionPage);
    await fillFlight();
    await fireEvent.click(screen.getByRole('button', { name: '지연 가능성 확인' }));

    expect(await screen.findByText('정상 출발 가능성이 높아요')).toBeInTheDocument();
    expect(screen.getByText('72')).toBeInTheDocument();
    expect(screen.queryByRole('slider')).not.toBeInTheDocument();
  });

  it('shows airlines from all markets and rejects unsupported choices', async () => {
    render(PredictionPage);
    const origin = await screen.findByRole('combobox', { name: '출발지' });
    await waitFor(() => expect(origin).toBeEnabled());
    await fireEvent.focus(origin);
    expect(screen.getByRole('option', { name: /JFK/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /ICN/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /NRT/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /KWJ/ })).toBeInTheDocument();
    await fireEvent.blur(origin);
    await fireEvent.focus(screen.getByRole('combobox', { name: '항공사' }));
    expect(screen.getByRole('option', { name: /Delta Air Lines/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Korean Air/ })).toBeInTheDocument();
    await fireEvent.blur(screen.getByRole('combobox', { name: '항공사' }));
    await selectAirport('출발지', 'ICN');
    await fireEvent.focus(screen.getByRole('combobox', { name: '항공사' }));
    expect(screen.getByRole('option', { name: /Korean Air/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Delta Air Lines/ })).toBeInTheDocument();
    await fireEvent.blur(screen.getByRole('combobox', { name: '항공사' }));

    await selectAirport('도착지', 'CJU');
    await selectAirport('항공사', 'KE');
    await selectAirport('출발지', 'JFK');
    expect(screen.getByLabelText('도착지')).toHaveValue('CJU · Jeju / 제주');
    expect(screen.getByLabelText('항공사')).toHaveValue('');
    expect(screen.queryByText('선택한 노선은 아직 지연 예측을 지원하지 않아요.')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeDisabled();
  });

  it('disables prediction when the configured model is unavailable', async () => {
    mocks.flightDelayModel.mockResolvedValue({
      ...model,
      mode: 'unavailable',
      production_ready: false,
      model_id: 'broken.json',
      metrics: null,
      error: 'unsupported flight model artifact schema',
    });

    render(PredictionPage);

    expect(await screen.findByText('현재 예측을 사용할 수 없어요.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeDisabled();
  });

  it('allows Korean international airport search and arrival weather without inventing a prediction', async () => {
    render(PredictionPage);
    await selectAirport('출발지', 'ICN');
    await selectAirport('도착지', 'NRT');
    await fireEvent.input(screen.getByLabelText('도착 예정일 (현지)'), { target: { value: '2026-11-05' } });
    await fireEvent.input(screen.getByLabelText('도착 예정 시각 (현지)'), { target: { value: '18:30' } });

    expect(screen.getByRole('button', { name: '지연 가능성 확인' })).toBeDisabled();
    expect(screen.queryByText('선택한 노선은 아직 지연 예측을 지원하지 않아요.')).not.toBeInTheDocument();
    await fireEvent.click(screen.getByRole('button', { name: '도착지 날씨 불러오기' }));
    await waitFor(() => expect(api.flightWeather).toHaveBeenCalledWith({
      flight_date: '2026-11-05', scheduled_departure: '18:30', origin: 'NRT',
    }));
    expect(await screen.findByLabelText('도착지 날씨')).toBeInTheDocument();
    expect(api.predictFlightDelay).not.toHaveBeenCalled();
  });

  it('finds Korean airports by name and supports keyboard selection', async () => {
    render(PredictionPage);
    const origin = await screen.findByRole('combobox', { name: '출발지' });
    await waitFor(() => expect(origin).toBeEnabled());
    await fireEvent.focus(origin);
    await fireEvent.input(origin, { target: { value: '인천' } });
    expect(screen.getByRole('option', { name: /ICN/ })).toBeInTheDocument();
    await fireEvent.keyDown(origin, { key: 'Enter' });
    expect(origin).toHaveValue('ICN · Incheon / 인천');

    const destination = screen.getByRole('combobox', { name: '도착지' });
    await fireEvent.focus(destination);
    await fireEvent.input(destination, { target: { value: '제주' } });
    await fireEvent.keyDown(destination, { key: 'Enter' });
    expect(destination).toHaveValue('CJU · Jeju / 제주');
  });
});
