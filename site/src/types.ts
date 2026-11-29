export type IsoDateTime = string;

export type FlightMarket = "US" | "KR" | "INTL";

export interface FlightAirport {
  code: string;
  name: string;
  market: FlightMarket;
  city?: string;
  state?: string;
  country?: string;
  prediction_origin?: boolean;
  latitude?: number;
  longitude?: number;
  timezone?: string;
}

export interface FlightCarrier {
  code: string;
  name: string;
  name_ko?: string;
  markets: FlightMarket[];
}

export interface InternationalRoute {
  model?: 'INTL2';
  origin: string;
  destination: string;
  airline: string;
}

export interface InternationalAirport {
  code: string;
  name: string;
  city: string;
  country: string;
  timezone: string;
  latitude?: number;
  longitude?: number;
}

export interface FlightDelayCatalog {
  domestic_categories?: Partial<Record<'KR' | 'US', {
    origins: string[];
    destinations: string[];
    airlines: string[];
  }>>;
  airports: FlightAirport[];
  international_airports?: InternationalAirport[];
  carriers: FlightCarrier[];
  international_routes?: InternationalRoute[];
  delay_threshold_minutes: number;
}

export interface FlightDelayModelInfo {
  mode: string;
  production_ready: boolean;
  international_ready?: boolean;
  international_extra_ready?: boolean;
  model_id: string;
  version: string | null;
  delay_threshold_minutes: number;
  trained_at: IsoDateTime | null;
  training_period: { start: string; end: string } | string | null;
  split_strategy: string | null;
  metrics: Record<string, number> | null;
  decision_threshold: number;
  positive_class: number;
  training_rows: number | null;
  test_rows: number | null;
  evaluation_scope?: 'destination_region' | 'market';
  evaluation_region?: string | null;
  evaluation_market?: FlightMarket;
  error: string | null;
}

export type FlightWeatherSource = "open_meteo_forecast" | "manual";

export interface FlightWeather {
  source: FlightWeatherSource | string;
  airport?: string;
  forecast_time: IsoDateTime | null;
  temperature_c: number;
  precipitation_mm: number;
  snowfall_cm: number;
  wind_speed_kmh: number;
  visibility_m: number | null;
}

export interface FlightWeatherRequest {
  flight_date: string;
  scheduled_departure: string;
  origin: string;
}

export interface FlightDelayRequest {
  flight_date: string;
  scheduled_departure: string;
  origin: string;
  destination: string;
  airline: string;
  arrival_date?: string;
  scheduled_arrival?: string;
  weather?: Omit<FlightWeather, "forecast_time">;
  origin_forecast?: FlightWeather;
  destination_forecast?: FlightWeather;
}

export interface FlightDelayFactor {
  feature: string;
  label: string;
  direction: "increase" | "decrease" | "neutral" | string;
  contribution: number;
}

export interface FlightDelayPrediction {
  prediction_id: string;
  delay_probability: number;
  predicted_class: 0 | 1;
  delay_threshold_minutes: number;
  factors: FlightDelayFactor[];
  model: FlightDelayModelInfo;
  weather: FlightWeather | null;
  destination_weather?: FlightWeather | null;
  warnings: string[];
}
