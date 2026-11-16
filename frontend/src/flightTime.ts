type WallTime = { date: string; time: string };

function wallStamp(date: string, time: string): number {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !/^\d{2}:\d{2}$/.test(time)) throw new Error('invalid time');
  const [year = NaN, month = NaN, day = NaN] = date.split('-').map(Number);
  const [hour = NaN, minute = NaN] = time.split(':').map(Number);
  const stamp = Date.UTC(year, month - 1, day, hour, minute);
  const check = new Date(stamp);
  if (check.getUTCFullYear() !== year || check.getUTCMonth() + 1 !== month || check.getUTCDate() !== day || hour > 23 || minute > 59) throw new Error('invalid time');
  return stamp;
}

function localStamp(stamp: number, zone: string): number {
  const formatter = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
  const parts = Object.fromEntries(formatter.formatToParts(stamp).filter((part) => part.type !== 'literal').map((part) => [part.type, Number(part.value)]));
  return Date.UTC(parts.year ?? NaN, (parts.month ?? NaN) - 1, parts.day, parts.hour, parts.minute, parts.second);
}

function utcForLocal(stamp: number, zone: string): number {
  const offsets = new Set([-36, 0, 36].map((hours) => {
    const sample = stamp + hours * 3_600_000;
    return localStamp(sample, zone) - sample;
  }));
  const matches = [...offsets].map((offset) => stamp - offset).filter((candidate) => localStamp(candidate, zone) === stamp);
  if (matches.length !== 1) throw new Error('ambiguous or nonexistent local time');
  return matches[0]!;
}

export function calculateArrival(date: string, time: string, originZone: string, destinationZone: string, minutes: number): WallTime {
  if (!originZone || !destinationZone || !Number.isInteger(minutes) || minutes < 1 || minutes > 1440) throw new Error('invalid duration');
  const departure = utcForLocal(wallStamp(date, time), originZone);
  const arrival = departure + minutes * 60_000;
  const destinationStamp = localStamp(arrival, destinationZone);
  // The prediction API rejects repeated local times during a DST fall-back.
  if (utcForLocal(destinationStamp, destinationZone) !== arrival) throw new Error('ambiguous local arrival');
  const iso = new Date(destinationStamp).toISOString();
  return { date: iso.slice(0, 10), time: iso.slice(11, 16) };
}
