import { describe, expect, it } from 'vitest';
import { localizedAirline, localizedAirportDetails, localizedCity, searchAirports } from './airportSearch';

const airports = [
  { code: 'NRT', city: 'Tokyo', name: 'Narita International', country: 'Japan' },
  { code: 'HND', city: 'Tokyo', name: 'Tokyo Haneda International', country: 'Japan' },
  { code: 'LGA', city: 'New York', name: 'LaGuardia Airport', country: 'United States' },
  { code: 'JFK', city: 'New York', name: 'John F Kennedy International', country: 'United States' },
  { code: 'CDG', city: 'Paris', name: 'Charles de Gaulle Airport', country: 'France' },
  { code: 'ICN', city: 'Incheon', name: 'Incheon International', country: 'South Korea' },
];

describe('airport search', () => {
  it('maps a Korean city to every airport in that city', () => {
    expect(searchAirports(airports, '도쿄').map((a) => a.code)).toEqual(['NRT', 'HND']);
    expect(searchAirports(airports, '뉴욕').map((a) => a.code)).toEqual(['LGA', 'JFK']);
  });
  it('supports English names, airport codes, Korean country names and exclusions', () => {
    expect(searchAirports(airports, 'narita')[0]?.code).toBe('NRT');
    expect(searchAirports(airports, 'jfk')[0]?.code).toBe('JFK');
    expect(searchAirports(airports, '프랑스')[0]?.code).toBe('CDG');
    expect(searchAirports(airports, 'seoul')[0]?.code).toBe('ICN');
    expect(searchAirports(airports, '도쿄', 'NRT').map((a) => a.code)).toEqual(['HND']);
  });
  it('shows Korean names alongside English in Korean mode only', () => {
    expect(localizedCity(airports[0]!, 'ko')).toBe('Tokyo / 도쿄');
    expect(localizedAirportDetails(airports[0]!, 'ko'))
      .toBe('Narita International / 나리타 국제공항 · Japan / 일본');
    expect(localizedAirportDetails(airports[0]!, 'en')).toBe('Narita International · Japan');
    expect(localizedAirline('KE', 'Korean Air', 'ko')).toBe('Korean Air / 대한항공');
    expect(localizedAirline('DL', 'Delta Air Lines', 'en')).toBe('Delta Air Lines');
  });
  it('keeps unknown proper names in English without guessing a translation', () => {
    const unknown = { code: 'ZZZ', name: 'Example Airport', city: 'Example', country: 'France' };
    expect(localizedCity(unknown, 'ko')).toBe('Example');
    expect(localizedAirportDetails(unknown, 'ko')).toBe('Example Airport · France / 프랑스');
  });
});
