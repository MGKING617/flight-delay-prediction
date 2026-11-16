# 해외 공항 참조 목록과 예측 범위

- 원천: [OpenFlights Airport Database](https://openflights.org/data.php),
  [airports.dat](https://raw.githubusercontent.com/jpatokal/openflights/master/data/airports.dat).
- 저장된 원본: `src/lecture_helper/data/openflights-airports.dat`
- 확보일: 2026-11-04; SHA-256:
  `9387cdb38df5bd664da823f8ccb69fdd9b33a1888f5b7cca09c34a3cd9ff59f9`.
- 라이선스: [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
  개별 데이터는 [Database Contents License](https://opendatacommons.org/licenses/dbcl/1-0/).
  정보 제공자가 데이터의 정확성과 최신성을 보증하지 않는다.
- API는 유효한 IATA 3자 코드, 좌표, IANA 타임존을 가진
  한국 외 공항만 검색 목록에 넣는다. 이 목록은 실제 운항
  중인 노선이나 시간표가 아니며 모든 현역 공항의 포함을 보증하지 않는다.
- 출발지와 도착지 날씨는 Open-Meteo의 시간별 예보다. 도착 날짜와
  시각은 사용자가 도착 공항 현지 기준으로 직접 입력한다. UTC 시간별
  예보를 조회하고 현지 시간으로 표시한다. 서머타임 전환으로 유일하지
  않은 시각은 거절한다.
- 로컬 API는 국내선 모델을 사용한다. 공개 사이트의 국제선 지원 범위와
  별도 모델 검증은 [국제선 실험](international_origin_weather_experiment.md)에 있다.
  국제선 모델은 출발지 날씨만 사용한다.
- 회항·대체공항 착륙·비행 중 지연은 출발 지연과 다른 정답이다.
  회항 표시가 원본에 있어도 건수와 의미를 확인해야 하며,
  대체공항과 비행 중 상태에 대해서는 별도 검증된 데이터가 필요하다.
