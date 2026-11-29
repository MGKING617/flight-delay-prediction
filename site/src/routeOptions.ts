import type { FlightDelayCatalog, FlightAirport, FlightCarrier, InternationalAirport, InternationalRoute } from './types';

type Airport = FlightAirport | InternationalAirport;

function categories(catalog: FlightDelayCatalog, market: string) {
  return market === 'KR' || market === 'US' ? catalog.domestic_categories?.[market] : undefined;
}

export function availableRoutes(catalog: FlightDelayCatalog, ready: boolean, extraReady: boolean): InternationalRoute[] {
  const airports = new Set((catalog.international_airports ?? []).map((airport) => airport.code));
  for (const airport of catalog.airports) airports.add(airport.code);
  const carriers = new Set(catalog.carriers.map((carrier) => carrier.code));
  return (catalog.international_routes ?? []).filter((route) =>
    (route.model === 'INTL2' ? extraReady : ready)
      && airports.has(route.destination) && carriers.has(route.airline));
}

export function originOptions(catalog: FlightDelayCatalog, routes: InternationalRoute[]): FlightAirport[] {
  return catalog.airports.filter((origin) => origin.prediction_origin !== false && (
    routes.some((route) => route.origin === origin.code)
    || (categories(catalog, origin.market)?.origins.includes(origin.code)
      && catalog.airports.some((other) => other.code !== origin.code && other.market === origin.market
        && categories(catalog, origin.market)?.destinations.includes(other.code))
      && catalog.carriers.some((carrier) => carrier.markets.includes(origin.market)
        && categories(catalog, origin.market)?.airlines.includes(carrier.code)))
  ));
}

export function destinationOptions(catalog: FlightDelayCatalog, airports: Airport[], origin: string, routes: InternationalRoute[]): Airport[] {
  const from = catalog.airports.find((airport) => airport.code === origin && airport.prediction_origin !== false);
  if (!from) return [];
  const known = categories(catalog, from.market);
  const domesticCarriers = known?.origins.includes(origin)
    && catalog.carriers.some((carrier) => carrier.markets.includes(from.market) && known.airlines.includes(carrier.code));
  const destinations = new Set(routes.filter((route) => route.origin === origin).map((route) => route.destination));
  if (domesticCarriers) {
    for (const airport of catalog.airports) if (airport.market === from.market && airport.code !== origin
      && known?.destinations.includes(airport.code)) destinations.add(airport.code);
  }
  return airports.filter((airport) => airport.code !== origin && destinations.has(airport.code));
}

export function carrierOptions(catalog: FlightDelayCatalog, origin: string, destination: string, routes: InternationalRoute[]): FlightCarrier[] {
  const from = catalog.airports.find((airport) => airport.code === origin && airport.prediction_origin !== false);
  if (!from || !destination || origin === destination) return [];
  const matching = routes.filter((route) => route.origin === origin && route.destination === destination);
  if (matching.length) {
    const codes = new Set(matching.map((route) => route.airline));
    return catalog.carriers.filter((carrier) => codes.has(carrier.code));
  }
  const to = catalog.airports.find((airport) => airport.code === destination);
  const known = categories(catalog, from.market);
  if (!to || from.market !== to.market || !known?.origins.includes(origin)
    || !known.destinations.includes(destination)) return [];
  return catalog.carriers.filter((carrier) => carrier.markets.includes(from.market) && known.airlines.includes(carrier.code));
}
