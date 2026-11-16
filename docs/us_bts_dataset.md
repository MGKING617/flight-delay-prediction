# 미국 항공편 데이터

원본은 미국 교통부 BTS의 `Reporting Carrier On-Time Performance
(1987-present)` 월별 PREZIP이다. Kaggle 재배포본이 아닌 공식 자료를
받는다.

- 테이블: <https://www.transtats.bts.gov/TableInfo.asp?QO_fu146_anzr=b0-gvzr&gnoyr_VQ=FGJ>
- 다운로드: `https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip`
- 범위: 2019~2023년, 매년 1·4·7·10월
- 표본 계약: 월별 최대 25,000건, 완료 시 연도별 최대
  100,000건·전체 최대 500,000건
- 정답: `DEP_DELAY >= 15`
- 제외: 결항, 회항, 필수값 누락, 숫자 파싱 실패

미국 연방정부 작성 자료에 대한 DOT 데이터 정책은 미국 내 저작권
보호 대상이 아니라고 명시한다. 이 작업은 출처를 BTS로 표시한다.

- DOT 데이터 관리 정책: <https://www.transportation.gov/sites/dot.gov/files/docs/mission/128511/policy-data-management-s10-160926-001-d5-071317.pdf>

## 재현

```bash
PYTHONPATH=src uv run --no-editable python -m lecture_helper.flight_data
```

스크립트는 ZIP을 `data/raw/flights/us_bts/{year}`에 그대로 보존한다.
CRC를 확인한 뒤 CSV를 스트리밍하고, 각 월의 유효한 항공편 중 SHA-256
우선순위가 가장 낮은 25,000건을 선택한다. 파일 순서가 바뀌어도
같은 표본이 나온다. 다운로드 URL, 원본·가공본 SHA-256, 행수, 기간,
지연 비율은 `data/manifests/us_bts_quarterly_2019_2023.json`에 남는다.
중단한 후 같은 명령을 다시 실행하면 기존 ZIP을 CRC 검증하고
누락된 월만 받는다. 네트워크·CRC 실패는 기본 2회 재시도하며
부분 파일은 `.part`로 분리한다.

원본·가공본·manifest는 Git에 추가하지 않는다.

## 표본 계약

이 배치는 2019~2023 전체 월을 포함한 전수 데이터가 아니다. 계절성과
연도 변화를 담을 수 있게 분기 대표월을 고정했다. 학습은 2019~2022
최대 400,000건, 시간 홀드아웃은 2023년 최대 100,000건을 사용한다. 실제 배포
확률의 해석 범위도 이 표본 계약으로 한정한다.

확률 보정을 보존하기 위해 지연·정상 클래스 비율을 인위적으로
맞추지 않는다. 클래스 불균형 처리와 보정 평가는 학습 단계에서 수행한다.
