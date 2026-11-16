import { describe, expect, it } from 'vitest';
import { calculateArrival } from './flightTime';

describe('arrival in airport local time', () => {
  it('handles the date line and seasonal offsets', () => {
    expect(calculateArrival('2026-06-01', '18:00', 'Asia/Seoul', 'America/Los_Angeles', 720)).toEqual({ date: '2026-06-01', time: '14:00' });
    expect(calculateArrival('2026-12-01', '18:00', 'Asia/Seoul', 'America/Los_Angeles', 720)).toEqual({ date: '2026-12-01', time: '13:00' });
    expect(calculateArrival('2026-12-31', '23:30', 'Asia/Seoul', 'Asia/Seoul', 90)).toEqual({ date: '2027-01-01', time: '01:00' });
    expect(calculateArrival('2026-06-01', '23:30', 'Asia/Kathmandu', 'Asia/Seoul', 90)).toEqual({ date: '2026-06-02', time: '04:15' });
  });
  it('accounts for a daylight saving transition during flight', () => {
    expect(calculateArrival('2026-03-08', '01:30', 'America/New_York', 'America/New_York', 120)).toEqual({ date: '2026-03-08', time: '04:30' });
  });
  it('rejects missing, repeated, impossible or invalid local times', () => {
    expect(() => calculateArrival('2026-03-08', '02:30', 'America/New_York', 'Asia/Seoul', 60)).toThrow();
    expect(() => calculateArrival('2026-11-01', '01:30', 'America/New_York', 'Asia/Seoul', 60)).toThrow();
    expect(() => calculateArrival('2026-11-01', '00:30', 'America/New_York', 'America/New_York', 60)).toThrow();
    expect(() => calculateArrival('2026-02-30', '12:00', 'Asia/Seoul', 'Asia/Seoul', 60)).toThrow();
    expect(() => calculateArrival('2026-02-01', '12:00', 'Asia/Seoul', 'Asia/Seoul', 0)).toThrow();
    expect(() => calculateArrival('2026-02-01', '12:00', 'Asia/Seoul', 'unknown', 60)).toThrow();
  });
});
