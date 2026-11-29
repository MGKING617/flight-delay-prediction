export interface AirportOption {
  code: string;
  name: string;
  city?: string;
  country?: string;
}

// City aliases apply to every airport in that city, not just one IATA code.
const cities: Record<string, string> = {
  'seoul': '서울', 'incheon': '인천 서울', 'busan': '부산 김해', 'jeju': '제주',
  'daegu': '대구', 'cheongju': '청주', 'gwangju': '광주', 'yeosu': '여수',
  'ulsan': '울산', 'sacheon': '사천 진주', 'gunsan': '군산', 'wonju': '원주',
  'yangyang': '양양', 'pohang': '포항 경주', 'muan': '무안',
  'tokyo': '도쿄 동경', 'osaka': '오사카', 'kyoto': '교토', 'fukuoka': '후쿠오카',
  'sapporo': '삿포로', 'naha': '나하 오키나와', 'okinawa': '오키나와', 'nagoya': '나고야',
  'shizuoka': '시즈오카', 'hiroshima': '히로시마', 'sendai': '센다이', 'kumamoto': '구마모토', 'kagoshima': '가고시마',
  'beijing': '베이징 북경', 'shanghai': '상하이 상해', 'guangzhou': '광저우 광주',
  'shenzhen': '선전 심천', 'qingdao': '칭다오 청도', 'dalian': '다롄 대련',
  'shenyang': '선양 심양', 'chengdu': '청두 성도', 'chongqing': '충칭 중경',
  'xian': '시안 서안', "xi'an": '시안 서안', 'hangzhou': '항저우 항주',
  'xiamen': '샤먼 하문', 'harbin': '하얼빈', 'tianjin': '톈진 천진',
  'hong kong': '홍콩', 'macau': '마카오', 'taipei': '타이베이 대북',
  'kaohsiung': '가오슝', 'taichung': '타이중', 'bangkok': '방콕',
  'phuket': '푸켓', 'chiang mai': '치앙마이', 'hanoi': '하노이',
  'ho chi minh city': '호치민', 'ho chi minh': '호치민', 'da nang': '다낭', 'danang': '다낭',
  'nha trang': '나트랑', 'phu quoc': '푸꾸옥', 'singapore': '싱가포르',
  'kuala lumpur': '쿠알라룸푸르', 'kota kinabalu': '코타키나발루', 'penang': '페낭',
  'manila': '마닐라', 'cebu': '세부', 'clark': '클락', 'jakarta': '자카르타',
  'denpasar': '덴파사르 발리', 'bali': '발리', 'phnom penh': '프놈펜',
  'siem reap': '시엠립', 'vientiane': '비엔티안', 'ulaanbaatar': '울란바토르',
  'delhi': '델리 뉴델리', 'new delhi': '뉴델리 델리', 'mumbai': '뭄바이',
  'dubai': '두바이', 'abu dhabi': '아부다비', 'doha': '도하', 'istanbul': '이스탄불',
  'sydney': '시드니', 'melbourne': '멜버른', 'brisbane': '브리즈번', 'perth': '퍼스',
  'auckland': '오클랜드', 'wellington': '웰링턴', 'christchurch': '크라이스트처치',
  'new york': '뉴욕', 'newark': '뉴어크 뉴욕', 'los angeles': '로스앤젤레스 엘에이',
  'san francisco': '샌프란시스코', 'seattle': '시애틀', 'chicago': '시카고',
  'atlanta': '애틀랜타 애틀란타', 'boston': '보스턴', 'washington': '워싱턴',
  'dallas': '댈러스', 'houston': '휴스턴', 'las vegas': '라스베이거스 라스베가스',
  'san diego': '샌디에이고 샌디에고', 'miami': '마이애미', 'orlando': '올랜도',
  'denver': '덴버', 'detroit': '디트로이트', 'philadelphia': '필라델피아',
  'honolulu': '호놀룰루 하와이', 'anchorage': '앵커리지', 'portland': '포틀랜드',
  'vancouver': '밴쿠버', 'toronto': '토론토', 'montreal': '몬트리올',
  'calgary': '캘거리', 'mexico city': '멕시코시티',
  'london': '런던', 'paris': '파리', 'frankfurt': '프랑크푸르트', 'munich': '뮌헨',
  'berlin': '베를린', 'rome': '로마', 'milan': '밀라노', 'barcelona': '바르셀로나',
  'madrid': '마드리드', 'amsterdam': '암스테르담', 'zurich': '취리히',
  'vienna': '빈 비엔나', 'prague': '프라하', 'budapest': '부다페스트',
  'lisbon': '리스본', 'helsinki': '헬싱키', 'copenhagen': '코펜하겐',
  'stockholm': '스톡홀름', 'oslo': '오슬로', 'warsaw': '바르샤바',
  'athens': '아테네', 'cairo': '카이로', 'cape town': '케이프타운',
  'baltimore': '볼티모어', 'charlotte': '샬럿', 'fort lauderdale': '포트로더데일',
  'minneapolis': '미니애폴리스', 'phoenix': '피닉스', 'salt lake city': '솔트레이크시티',
  'tampa': '탬파',
};

const airportAliases: Record<string, string> = {
  ICN: '인천 서울', GMP: '김포 서울', CJU: '제주', PUS: '김해 부산',
  NRT: '나리타', HND: '하네다', KIX: '간사이', ITM: '이타미', CTS: '치토세',
  PEK: '서우두 수도', PKX: '다싱', PVG: '푸둥', SHA: '훙차오',
  TPE: '타오위안', BKK: '수완나품', DMK: '돈므앙', SIN: '창이',
  JFK: '케네디', LGA: '라과디아', EWR: '뉴어크', LHR: '히스로 히시로',
  LGW: '개트윅', CDG: '샤를드골 샤드골', ORY: '오를리',
};

const airportSearchAliases: Record<string, string> = {
  ICN: 'seoul', GMP: 'seoul', PUS: 'busan gimhae',
  NRT: 'tokyo', HND: 'tokyo', KIX: 'osaka', ITM: 'osaka',
  JFK: 'new york', LGA: 'new york', EWR: 'new york',
};

// These are actual airport names, separate from the broader search aliases above.
const koreanAirports: Record<string, string> = {
  ICN: '인천국제공항', GMP: '김포국제공항', CJU: '제주국제공항', PUS: '김해국제공항',
  TAE: '대구국제공항', CJJ: '청주국제공항', KWJ: '광주공항', RSU: '여수공항',
  USN: '울산공항', HIN: '사천공항', KUV: '군산공항', WJU: '원주공항',
  YNY: '양양국제공항', KPO: '포항경주공항', MWX: '무안국제공항',
  ATL: '하츠필드 잭슨 애틀랜타 국제공항', BOS: '보스턴 로건 국제공항',
  BWI: '볼티모어 워싱턴 국제공항', CLT: '샬럿 더글러스 국제공항',
  DCA: '로널드 레이건 워싱턴 내셔널 공항', DEN: '덴버 국제공항',
  DFW: '댈러스 포트워스 국제공항', DTW: '디트로이트 메트로폴리탄 공항',
  EWR: '뉴어크 리버티 국제공항', FLL: '포트로더데일 할리우드 국제공항',
  HNL: '대니얼 K. 이노우에 국제공항', IAD: '워싱턴 덜레스 국제공항',
  IAH: '조지 부시 인터콘티넨털 공항', JFK: '존 F. 케네디 국제공항',
  LAS: '해리 리드 국제공항', LAX: '로스앤젤레스 국제공항', LGA: '라과디아 공항',
  MCO: '올랜도 국제공항', MDW: '시카고 미드웨이 국제공항', MIA: '마이애미 국제공항',
  MSP: '미니애폴리스 세인트폴 국제공항', ORD: '오헤어 국제공항', PDX: '포틀랜드 국제공항',
  PHL: '필라델피아 국제공항', PHX: '피닉스 스카이하버 국제공항', SAN: '샌디에이고 국제공항',
  SEA: '시애틀 터코마 국제공항', SFO: '샌프란시스코 국제공항',
  SLC: '솔트레이크시티 국제공항', TPA: '탬파 국제공항',
  NRT: '나리타 국제공항', HND: '하네다 공항', KIX: '간사이 국제공항', ITM: '오사카 국제공항',
  FUK: '후쿠오카 공항', CTS: '신치토세 공항', OKA: '나하 공항',
  PEK: '베이징 서우두 국제공항', PKX: '베이징 다싱 국제공항',
  TFU: '청두 톈푸 국제공항', FSZ: '시즈오카 공항', UBN: '칭기즈 칸 국제공항',
  PVG: '상하이 푸둥 국제공항', SHA: '상하이 훙차오 국제공항', HKG: '홍콩 국제공항',
  TPE: '타이완 타오위안 국제공항', BKK: '수완나품 공항', DMK: '돈므앙 국제공항',
  DAD: '다낭 국제공항', SGN: '떤선녓 국제공항', HAN: '노이바이 국제공항',
  SIN: '싱가포르 창이 공항', LHR: '런던 히스로 공항', LGW: '런던 개트윅 공항',
  CDG: '파리 샤를 드 골 공항', ORY: '파리 오를리 공항', FRA: '프랑크푸르트 공항',
  SYD: '시드니 킹스포드 스미스 공항', DXB: '두바이 국제공항',
};

const koreanAirlines: Record<string, string> = {
  AA: '아메리칸 항공', AS: '알래스카 항공', B6: '제트블루 항공', DL: '델타 항공',
  F9: '프론티어 항공', G4: '얼리전트 항공', HA: '하와이안 항공', MQ: '엔보이 항공',
  NK: '스피릿 항공', OO: '스카이웨스트 항공', UA: '유나이티드 항공',
  WN: '사우스웨스트 항공', YV: '메사 항공', YX: '리퍼블릭 항공',
  KE: '대한항공', OZ: '아시아나항공', '7C': '제주항공', LJ: '진에어', TW: '티웨이항공',
  ZE: '이스타항공', BX: '에어부산', RS: '에어서울', RF: '에어로케이', YP: '에어프레미아',
  '4H': '하이에어', '4V': '플라이강원',
};

const normalized = (text: string) => text.normalize('NFKC').trim().toLocaleLowerCase();

// ICU supplies localized ISO country names; no inference from an airport code.
const countries = (() => {
  const result = new Map<string, string>();
  try {
    const english = new Intl.DisplayNames(['en'], { type: 'region' });
    const korean = new Intl.DisplayNames(['ko'], { type: 'region' });
    for (let first = 65; first <= 90; first += 1) {
      for (let second = 65; second <= 90; second += 1) {
        const code = String.fromCharCode(first, second);
        const en = english.of(code), ko = korean.of(code);
        if (en && ko && en !== code && ko !== code) result.set(normalized(en), ko);
      }
    }
  } catch { /* Search by code, city and airport name remains available. */ }
  result.set('south korea', '대한민국 한국');
  result.set('united states', '미국');
  result.set('russia', '러시아');
  result.set('vietnam', '베트남');
  return result;
})();

export function airportKoreanName(airport: AirportOption): string {
  const names = [cities[normalized(airport.city ?? '')], airportAliases[airport.code]].filter(Boolean).join(' ');
  return [...new Set(names.split(/\s+/).filter(Boolean))].join(' ');
}

export function localizedCity(airport: AirportOption, locale: string): string {
  const english = airport.city || airport.name;
  const korean = cities[normalized(airport.city ?? '')]?.split(/\s+/)[0];
  return locale === 'ko' && korean ? `${english} / ${korean}` : english;
}

export function localizedAirportDetails(airport: AirportOption, locale: string): string {
  const airportKo = koreanAirports[airport.code];
  const name = locale === 'ko' && airportKo ? `${airport.name} / ${airportKo}` : airport.name;
  if (!airport.country) return name;
  const countryKo = countries.get(normalized(airport.country))?.split(/\s+/)[0];
  const country = locale === 'ko' && countryKo ? `${airport.country} / ${countryKo}` : airport.country;
  return `${name} · ${country}`;
}

export function localizedAirline(code: string, name: string, locale: string): string {
  const korean = koreanAirlines[code];
  return locale === 'ko' && korean ? `${name} / ${korean}` : name;
}

export function searchAirports(airports: AirportOption[], query: string, exclude = ''): AirportOption[] {
  const search = normalized(query);
  return airports.filter((airport) => airport.code !== exclude).map((airport, index) => {
    const code = normalized(airport.code);
    const fields = [airport.code, airport.name, airport.city ?? '', airport.country ?? '', airportSearchAliases[airport.code] ?? '',
      countries.get(normalized(airport.country ?? '')) ?? '', airportKoreanName(airport)];
    const matches = !search || fields.some((field) => normalized(field).includes(search));
    const rank = code === search ? 0 : code.startsWith(search) ? 1 : 2;
    return { airport, index, matches, rank };
  }).filter((entry) => entry.matches)
    .sort((a, b) => a.rank - b.rank || a.index - b.index)
    .slice(0, 60).map((entry) => entry.airport);
}
