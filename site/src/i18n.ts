export type Locale = 'ko' | 'en';

export const LOCALE_STORAGE_KEY = 'delay-check-locale';

const ko = {
  loading: '불러오는 중',
  skipToContent: '본문 바로가기',
  homeLabel: '창의적문제해결 TermProject 홈',
  switchToEnglish: 'Switch to English',
  switchToKorean: '한국어로 전환',
  pageTitle: '창의적문제해결 TermProject',
  pageDescription: '항공편 정보로 출발 지연 확률을 확인하는 웹서비스',
  predictionHeading: '출발 지연 가능성',
  airportLoadFailed: '공항 목록을 불러오지 못했습니다.',
  modelStatusFailed: '모델 상태를 확인하지 못했습니다.',
  modelUnavailable: '현재 예측을 사용할 수 없어요.',
  selectRouteFirst: '출발지와 출발 시각을 먼저 선택하세요.',
  weatherLoadFailed: '날씨를 불러오지 못했습니다.',
  weatherRequired: '기상값을 모두 입력하세요.',
  weatherNumeric: '기상값을 숫자로 입력하세요.',
  predictionFailed: '예측 요청에 실패했습니다.',
  flight: '항공편 정보',
  market: '운항 지역',
  unitedStates: '미국',
  southKorea: '대한민국',
  routeType: '노선',
  domestic: '국내선',
  international: '국제선',
  airportSearch: '공항명 또는 코드 검색',
  noAirportsFound: '검색 결과 없음',
  selectInternationalAirport: '목록에서 공항을 선택하세요.',
  weatherNotInModel: '현재 예측에는 날씨가 반영되지 않아요.',
  arrivalDate: '도착 예정일 (현지)',
  arrivalTime: '도착 예정 시각 (현지)',
  arrivalInputMode: '도착 시각 입력 방식',
  directArrival: '직접 입력',
  durationArrival: '비행시간으로 계산',
  durationHours: '비행시간 · 시간',
  durationMinutes: '비행시간 · 분',
  arrivalCalculationFailed: '시간대와 비행시간을 확인해 주세요. 서머타임 전환으로 겹치거나 없는 시각은 지원하지 않아요.',
  invalidArrivalTime: '도착 예정일과 시각을 확인해 주세요.',
  arrivalWeather: '도착지 날씨',
  loadArrivalWeather: '도착지 날씨 불러오기',
  forecastAt: '예보 시각: {{time}} (현지)',
  selectDestination: '도착 공항과 현지 도착 시간을 입력하세요.',
  departureDate: '출발일',
  scheduledTime: '예정 시각',
  origin: '출발지',
  destination: '도착지',
  selectAirport: '공항 선택',
  airline: '항공사',
  selectAirline: '항공사 선택',
  airlineSearch: '항공사명 또는 코드 검색',
  noAirlinesFound: '검색 결과 없음',
  selectTypedAirline: '{{name}} 선택',
  unsupportedAirlineTitle: '지원하지 않는 항공사',
  unsupportedAirlineMessage: '선택한 항공사로는 현재 지연 예측을 할 수 없습니다.',
  unsupportedRouteTitle: '지원하지 않는 노선',
  unsupportedRouteMessage: '현재는 한국과 미국의 일부 국내선만 예측할 수 있습니다.',
  closeNotice: '확인',
  originWeather: '출발지 날씨',
  selectOrigin: '출발지를 선택하세요',
  weatherLoading: '불러오는 중',
  refresh: '새로고침',
  loadWeather: '날씨 불러오기',
  forecastWeather: '예보 기상값',
  temperature: '기온',
  precipitation: '강수',
  snowfall: '적설',
  wind: '바람',
  windSpeed: '풍속',
  visibility: '가시거리',
  calculating: '계산 중',
  calculateRisk: '지연 가능성 확인',
  predictionResult: '예측 결과',
  delayProbability: '지연 확률 {{percent}}%',
  delayProbabilityLabel: '지연 확률',
  delayLikely: '지연 가능성이 높아요',
  onTimeLikely: '정상 출발 가능성이 높아요',
  minutes: '{{count}}분',
  atLeastMinutes: '{{count}}분 이상 지연',
  overMinutes: '{{count}}분 초과 지연',
  keyFactors: '예측에 영향을 준 항목',
  modelPerformance: '모델 성능 보기',
  modelDecisionRule: '판정 기준 {{percent}}%',
  accuracy: '정확도',
  precision: '정밀도',
  recall: '재현율',
  f1Score: 'F1 점수',
  rocAuc: 'ROC-AUC',
  brierScore: 'Brier',
  confusionMatrix: '혼동행렬',
  actualClass: '실제값',
  predictedNormal: '예측 정상',
  predictedDelay: '예측 지연',
  actualNormal: '실제 정상',
  actualDelay: '실제 지연',
  testSamples: '평가 {{count}}건',
  evaluationScope: '{{scope}} 전체 평가 결과',
  evaluationKR: '한국 국내선',
  evaluationUS: '미국 국내선',
  evaluationINTL: '한국 출발 국제선',
  evaluationJP: '일본행',
  evaluationCN: '중국행',
  evaluationEU: '유럽행',
  evaluationAS: '기타 아시아행',
  conditionsOnly: '입력한 운항 조건을 기준으로 예측합니다. 실제 항공편 운항 여부는 항공사 일정에서 확인하세요.',
  excludesDisruptions: '취소·회항편을 제외한 운항 기록을 기준으로 계산한 출발 지연 확률입니다.',
  arrivalReferenceOnly: '참고용 · 도착 시각과 날씨는 지연 확률 계산에 반영하지 않습니다.',
  forecastEvaluation: '11일은 날씨 조회 범위입니다. 모델 평가는 출발 24시간 전을 가정한 과거 예보를 사용했습니다.',
  decrease: '낮춤',
  increase: '높임',
  requestRejected: '요청을 다시 확인하세요.',
  invalidFlightSelection: '항공편 입력값을 확인하세요.',
  weatherUnavailable: '선택한 시각의 예보 데이터가 제공되지 않아요.',
  weatherRateLimited: '날씨 서비스의 요청 한도에 도달했어요. 잠시 후 다시 시도해 주세요.',
  weatherWindow: '날씨는 최대 11일까지 확인 가능합니다',
  internationalOriginWeather: '국제선 모델은 검증 중이며 출발지 날씨만 반영합니다.',
  weatherActualRange: '예보 기간을 벗어났어요. 조회 가능: {{start}} ~ {{end}} (공항 현지 시간)',
  weatherConnectionFailed: '날씨 서비스에 연결할 수 없어요. 인터넷 연결을 확인해 주세요.',
  weatherServiceFailed: '날씨 서비스가 응답하지 않아요. 잠시 후 다시 시도해 주세요.',
  weatherLocationMissing: '이 공항의 위치 정보가 없어 날씨를 조회할 수 없어요.',
  weatherForecastRange: '조회 가능한 예보 기간: {{start}}~{{end}} (UTC 기준)',
  lateNightDeparture: '심야 출발 시각',
  eveningDeparture: '오후·저녁 출발 시각',
  morningDeparture: '오전 출발 시각',
  weekendFlight: '주말 운항',
  seasonalAdjustment: '계절 영향',
  busyOrigin: '대형 출발 공항',
  busyDestination: '대형 도착 공항',
  hourlyPrecipitation: '시간당 강수량',
  hourlySnowfall: '시간당 적설량',
  strongWind: '강한 바람',
  lowVisibility: '낮은 가시거리',
  extremeTemperature: '극단 기온',
  favorableWeather: '양호한 기상',
  departureTimeCycle: '출발 시각',
  operatingMonthCycle: '운항 월',
  weekend: '주말 여부',
  originAirport: '출발 공항 {{code}}',
  destinationAirport: '도착 공항 {{code}}',
  airlineFactor: '항공사 {{code}}',
} as const;

export type MessageKey = keyof typeof ko;

const en: Record<MessageKey, string> = {
  loading: 'Loading',
  skipToContent: 'Skip to main content',
  homeLabel: '창의적문제해결 TermProject home',
  switchToEnglish: 'Switch to English',
  switchToKorean: '한국어로 전환',
  pageTitle: '창의적문제해결 TermProject',
  pageDescription: 'Check a flight\'s departure delay probability.',
  predictionHeading: 'Departure delay probability',
  airportLoadFailed: 'Could not load the airport list.',
  modelStatusFailed: 'Could not check the model status.',
  modelUnavailable: 'Prediction is currently unavailable.',
  selectRouteFirst: 'Select an origin and departure time first.',
  weatherLoadFailed: 'Could not load the weather forecast.',
  weatherRequired: 'Enter every weather value.',
  weatherNumeric: 'Enter numeric weather values.',
  predictionFailed: 'The prediction request failed.',
  flight: 'Flight details',
  market: 'Operating market',
  unitedStates: 'United States',
  southKorea: 'South Korea',
  routeType: 'Route',
  domestic: 'Domestic',
  international: 'International',
  airportSearch: 'Search airport or code',
  noAirportsFound: 'No airports found',
  selectInternationalAirport: 'Choose an airport from the list.',
  weatherNotInModel: 'Weather is not included in the current prediction.',
  arrivalDate: 'Arrival date (local)',
  arrivalTime: 'Arrival time (local)',
  arrivalInputMode: 'Arrival time entry',
  directArrival: 'Enter directly',
  durationArrival: 'Calculate from flight duration',
  durationHours: 'Flight duration · hours',
  durationMinutes: 'Flight duration · minutes',
  arrivalCalculationFailed: 'Check the time zones and duration. Repeated or missing daylight saving transition times are not supported.',
  invalidArrivalTime: 'Check the scheduled arrival date and time.',
  arrivalWeather: 'Destination weather',
  loadArrivalWeather: 'Load destination weather',
  forecastAt: 'Forecast time: {{time}} (local)',
  selectDestination: 'Select a destination and enter the local arrival time.',
  departureDate: 'Departure date',
  scheduledTime: 'Scheduled time',
  origin: 'Origin',
  destination: 'Destination',
  selectAirport: 'Select airport',
  airline: 'Airline',
  selectAirline: 'Select airline',
  airlineSearch: 'Search airline or code',
  noAirlinesFound: 'No airlines found',
  selectTypedAirline: 'Select {{name}}',
  unsupportedAirlineTitle: 'Airline not supported',
  unsupportedAirlineMessage: 'Delay prediction is not available for this airline.',
  unsupportedRouteTitle: 'Route not supported',
  unsupportedRouteMessage: 'Prediction is available for selected domestic routes in South Korea and the United States.',
  closeNotice: 'OK',
  originWeather: 'Origin weather',
  selectOrigin: 'Select an origin',
  weatherLoading: 'Loading',
  refresh: 'Refresh',
  loadWeather: 'Load weather',
  forecastWeather: 'Forecast weather values',
  temperature: 'Temperature',
  precipitation: 'Precipitation',
  snowfall: 'Snowfall',
  wind: 'Wind',
  windSpeed: 'Wind speed',
  visibility: 'Visibility',
  calculating: 'Calculating',
  calculateRisk: 'Check delay probability',
  predictionResult: 'Prediction result',
  delayProbability: '{{percent}}% delay probability',
  delayProbabilityLabel: 'Delay probability',
  delayLikely: 'Delay likely',
  onTimeLikely: 'On-time departure more likely',
  minutes: '{{count}} min',
  atLeastMinutes: '{{count}}+ min delay',
  overMinutes: 'Over {{count}} min delay',
  keyFactors: 'Key factors',
  modelPerformance: 'View model performance',
  modelDecisionRule: '{{percent}}% decision threshold',
  accuracy: 'Accuracy',
  precision: 'Precision',
  recall: 'Recall',
  f1Score: 'F1',
  rocAuc: 'ROC-AUC',
  brierScore: 'Brier',
  confusionMatrix: 'Confusion matrix',
  actualClass: 'Actual',
  predictedNormal: 'Predicted on time',
  predictedDelay: 'Predicted delay',
  actualNormal: 'Actual on time',
  actualDelay: 'Actual delay',
  testSamples: '{{count}} evaluation rows',
  evaluationScope: 'Evaluation across {{scope}}',
  evaluationKR: 'Korean domestic flights',
  evaluationUS: 'US domestic flights',
  evaluationINTL: 'international departures from Korea',
  evaluationJP: 'Japan-bound flights',
  evaluationCN: 'China-bound flights',
  evaluationEU: 'Europe-bound flights',
  evaluationAS: 'other Asia-bound flights',
  conditionsOnly: 'Predictions use the conditions you enter. Check the airline schedule to confirm an actual flight operates.',
  excludesDisruptions: 'Departure delay probability is estimated from records excluding cancelled and diverted flights.',
  arrivalReferenceOnly: 'For reference · Arrival time and weather do not affect the delay probability.',
  forecastEvaluation: '11 days is the weather lookup range. Model evaluation used archived forecasts assuming prediction 24 hours before departure.',
  decrease: 'Down',
  increase: 'Up',
  requestRejected: 'Check the request and try again.',
  invalidFlightSelection: 'Check the flight details.',
  weatherUnavailable: 'No forecast data is available for the selected time.',
  weatherRateLimited: 'The weather service rate limit was reached. Please try again later.',
  weatherWindow: 'Weather forecasts are available for up to 11 days.',
  internationalOriginWeather: 'The international model is under evaluation and uses departure weather only.',
  weatherActualRange: 'Outside the forecast period. Available: {{start}} to {{end}} (airport local time)',
  weatherConnectionFailed: 'Could not connect to the weather service. Check your internet connection.',
  weatherServiceFailed: 'The weather service is unavailable. Please try again later.',
  weatherLocationMissing: 'Weather is unavailable because this airport has no location data.',
  weatherForecastRange: 'Available forecast dates: {{start}} to {{end}} (UTC).',
  lateNightDeparture: 'Late-night departure',
  eveningDeparture: 'Afternoon or evening departure',
  morningDeparture: 'Morning departure',
  weekendFlight: 'Weekend flight',
  seasonalAdjustment: 'Seasonal effect',
  busyOrigin: 'Major origin airport',
  busyDestination: 'Major destination airport',
  hourlyPrecipitation: 'Hourly precipitation',
  hourlySnowfall: 'Hourly snowfall',
  strongWind: 'Strong wind',
  lowVisibility: 'Low visibility',
  extremeTemperature: 'Extreme temperature',
  favorableWeather: 'Favorable weather',
  departureTimeCycle: 'Departure time',
  operatingMonthCycle: 'Operating month',
  weekend: 'Weekend',
  originAirport: 'Origin airport {{code}}',
  destinationAirport: 'Destination airport {{code}}',
  airlineFactor: 'Airline {{code}}',
};

const messages: Record<Locale, Record<MessageKey, string>> = { ko, en };

export function t(
  locale: Locale,
  key: MessageKey,
  values: Record<string, string | number> = {},
): string {
  return Object.entries(values).reduce(
    (text, [name, value]) => text.replaceAll(`{{${name}}}`, String(value)),
    messages[locale][key],
  );
}

export function readLocale(): Locale {
  try {
    return localStorage.getItem(LOCALE_STORAGE_KEY) === 'en' ? 'en' : 'ko';
  } catch {
    return 'ko';
  }
}

export function applyLocale(locale: Locale): void {
  try {
    localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  } catch {
    // Storage may be disabled. The selected language still applies for this page.
  }
  document.documentElement.lang = locale;
  document.title = t(locale, 'pageTitle');
  document
    .querySelector('meta[name="description"]')
    ?.setAttribute('content', t(locale, 'pageDescription'));
}

const serverMessageRules: Array<[RegExp, MessageKey]> = [
  [/invalid scheduled arrival time/i, 'invalidArrivalTime'],
  [/weather provider rate limited/i, 'weatherRateLimited'],
  [/weather connection failed/i, 'weatherConnectionFailed'],
  [/weather provider missing airport/i, 'weatherLocationMissing'],
  [/weather provider request failed|weather provider returned invalid data/i, 'weatherServiceFailed'],
  [/요청 검증 실패|요청 출처 확인 실패|request verification/i, 'requestRejected'],
  [/unsupported (?:origin|destination) airport|unsupported airline|origin and destination must differ/i, 'invalidFlightSelection'],
  [/weather provider|outside the weather forecast|no hourly data|예보/i, 'weatherUnavailable'],
  [/unsupported flight model artifact|invalid flight model|artifact schema/i, 'modelUnavailable'],
  [/flight model unavailable/i, 'modelUnavailable'],
];

export function localizedError(
  locale: Locale,
  error: unknown,
  fallback: MessageKey,
): string {
  const raw = error instanceof Error ? error.message.trim() : typeof error === 'string' ? error.trim() : '';
  const localRange = /weather forecast available from (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}) to (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}) \(local\)/.exec(raw);
  if (localRange) return t(locale, 'weatherActualRange', { start: localRange[1]!.replace('T', ' '), end: localRange[2]!.replace('T', ' ') });
  const forecastRange = /weather forecast available from (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}) \(UTC\)/.exec(raw);
  if (forecastRange) return t(locale, 'weatherForecastRange', { start: forecastRange[1]!, end: forecastRange[2]! });
  const rule = serverMessageRules.find(([pattern]) => pattern.test(raw));
  if (rule) return t(locale, rule[1]);
  if (raw && locale === 'ko' && /[가-힣]/.test(raw)) return raw;
  if (raw && locale === 'en' && !/[가-힣]/.test(raw) && !/^HTTP \d+$/.test(raw)) return raw;
  return t(locale, fallback);
}

const factorKeys: Record<string, MessageKey> = {
  hour_sin: 'departureTimeCycle',
  hour_cos: 'departureTimeCycle',
  month_sin: 'operatingMonthCycle',
  month_cos: 'operatingMonthCycle',
  is_weekend: 'weekend',
  temperature_c: 'temperature',
  precipitation_mm: 'hourlyPrecipitation',
  snowfall_cm: 'hourlySnowfall',
  wind_speed_kmh: 'windSpeed',
  visibility_km: 'visibility',
  scheduled_departure: 'departureTimeCycle',
  month: 'seasonalAdjustment',
  weather: 'favorableWeather',
};

const factorLabelKeys: Record<string, MessageKey> = {
  '심야 출발 시각': 'lateNightDeparture',
  '오후·저녁 출발 시각': 'eveningDeparture',
  '오전 출발 시각': 'morningDeparture',
  '주말 운항': 'weekendFlight',
  '시간당 강수량': 'hourlyPrecipitation',
  '시간당 적설량': 'hourlySnowfall',
  '강한 바람': 'strongWind',
  '낮은 가시거리': 'lowVisibility',
  '극단 기온': 'extremeTemperature',
  '양호한 기상 입력': 'favorableWeather',
};

export function factorLabel(locale: Locale, feature: string, label: string): string {
  const labelKey = factorLabelKeys[label];
  if (labelKey) return t(locale, labelKey);
  const featureKey = factorKeys[feature];
  if (featureKey) return t(locale, featureKey);
  const category = /^(origin|destination|airline)_([A-Z0-9]+)$/.exec(feature);
  if (category) {
    const key: MessageKey = category[1] === 'origin'
      ? 'originAirport'
      : category[1] === 'destination'
        ? 'destinationAirport'
        : 'airlineFactor';
    return t(locale, key, { code: category[2]! });
  }
  if (locale === 'en' && /[가-힣]/.test(label)) {
    return feature.replaceAll('_', ' ').replace(/\b\w/g, (value) => value.toUpperCase());
  }
  return label;
}
