import { describe, expect, it } from 'vitest';
import { factorLabel, localizedError, t } from './i18n';

describe('flight interface translations', () => {
  it('interpolates Korean and English labels', () => {
    expect(t('ko', 'pageTitle')).toBe('창의적문제해결 TermProject');
    expect(t('en', 'minutes', { count: 15 })).toBe('15 min');
    expect(factorLabel('en', 'origin_JFK', '출발 공항 JFK')).toBe('Origin airport JFK');
  });

  it('localizes weather and API errors', () => {
    expect(localizedError('ko', new Error('weather provider rate limited'), 'weatherLoadFailed'))
      .toBe('날씨 서비스의 요청 한도에 도달했어요. 잠시 후 다시 시도해 주세요.');
    expect(localizedError('en', new Error('weather provider request failed'), 'weatherLoadFailed'))
      .toBe('The weather service is unavailable. Please try again later.');
  });
});
