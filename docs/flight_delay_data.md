# 항공편 지연 데이터·실험 계약

이 문서는 초기 일정 전용 모델 기준이다. 현재 공개 사이트의 모델과
국제선 실험은 [확률 모델 보고서](probability_model_report.md)와
[국제선 실험 기록](international_origin_weather_experiment.md)을 확인한다.

## 상태 확인

원본·가공본·학습 산출물은 Git에 추가하지 않는다. 완료 여부와
실제 행수는 각 배치의 manifest·변환 report·학습 metrics에서
확인한다. 디렉터리가 있다는 사실만으로 완료를 판정하지 않는다.

- 미국: BTS 2019~2023년 분기 대표월, 월별 최대 25,000건
- 한국: 국토교통부 항공정보포털 출발 실적, 선택한 국내 공항·기간
- Open-Meteo 과거 예보 스냅샷: 미확보·미검증
- 합성 fixture: 스키마·누수·분할 규칙 검증용이며 성능 근거가 아님

국내 모델의 학습 범위는 ICN·GMP·CJU·PUS·TAE·CJJ 출발편이다. API와
화면은 이 6개 공항만 출발지로 허용한다. 나머지 국내 공항은 도착지로만
선택할 수 있다.

## 예측 계약

예측 시점은 예정 출발 24시간 전이다. 미국 BTS는
`DEP_DELAY >= 15`를 양성 `1`, 그 외를 정상 `0`으로 둔다. 한국 데이터는 공식
`상태`값을 `지연=16`, `출발=0`으로 인코딩한다. 표시 출발시각
차이는 정답이 아니다. `CANCELLED != 0` 또는 `DIVERTED != 0`은
둘 다 학습에서 제외한다.

15분은 정답 라벨을 만드는 기준이다. 예측 확률을 `1`로 바꾸는
의사결정 임계값과는 다르다. 현재 기본 의사결정 임계값은 `0.5`이며,
아티팩트에 `positive_class=1`과 함께 기록한다.

필수 항공편 컬럼:

| 개념 | BTS 컬럼 |
| --- | --- |
| 날짜 | `FL_DATE` |
| 예정 출발 | `CRS_DEP_TIME` |
| 항공사 | `OP_UNIQUE_CARRIER`, `OP_CARRIER` 또는 `Operating_Airline` |
| 출발·도착 공항 | `ORIGIN`, `DEST` |
| 정답 생성 | `DEP_DELAY` |
| 제외 판정 | `CANCELLED`, `DIVERTED` |

입력 피처는 시간·월 주기, 주말 여부, 출발·도착 공항, 항공사로 제한한다.
`DEP_TIME`, `ARR_TIME`, `ARR_DELAY`, `TAXI_OUT`, `WHEELS_OFF`, `AIR_TIME`,
`CARRIER_DELAY`, `WEATHER_DELAY`, `NAS_DELAY`, `SECURITY_DELAY`,
`LATE_AIRCRAFT_DELAY` 등 출발 후에 알려지는 컬럼은 읽어도 피처에 넣지 않는다.

## 기상 실험

기상은 세 실험을 구분한다.

1. `schedule-only`: 2019~2023 전체를 쓰는 기본 실험. 기상을 사용하지 않는다.
2. `forecast`: 예측 시점 이전에 발행된 과거 예보 스냅샷만 사용한다. 스냅샷이
   존재하는 기간으로 실험 범위가 줄어든다.
3. `observed_sensitivity`: 실제 관측·재분석 기상을 결합한 민감도 분석. 24시간 전 예측에서
   알 수 없는 정보이므로 배포 모델 성능으로 보고하지 않는다.

`forecast` 준비 CSV 스키마:

```text
origin,valid_time,forecast_issued_at,temperature_c,precipitation_mm,snowfall_cm,wind_speed_kmh,visibility_km
JFK,2023-01-02T09:00:00,2023-01-01T08:00:00,2.1,0.0,0.0,18.4,10.0
```

- `valid_time`: 항공편 예정 출발 시간에 대응하는 예보 유효 시간
- `forecast_issued_at`: 해당 스냅샷이 실제로 발행된 시간
- 두 시간은 출발 공항 현지 시간의 timezone 없는 ISO 8601 표기로 준비
- 가시거리 단위는 km, 풍속은 km/h
- `forecast_issued_at <= scheduled_departure - prediction_horizon_hours`를 만족하는
  스냅샷 중 가장 최근 건만 결합

일반 Open-Meteo historical/reanalysis 결과에는 `forecast_issued_at`이 없다. 그 파일을
`forecast` 모드에 임의로 넣지 않는다.

현재 배포된 미국·한국 `schedule-only` 아티팩트는 기상을 피처로 쓰지
않는다. 화면의 Open-Meteo 예보는 참고 정보로만 표시하며, 조회하지
않아도 예측할 수 있다.

## 분할·평가 규칙

1. 미국은 2023년, 한국은 2025년을 최종 테스트로 먼저 잠근다.
2. 이전 기간 내부에서 날짜 단위 3-fold expanding temporal CV를 수행한다.
   미래 fold가 과거 fold에 섞이지 않고 `shuffle`은 사용하지 않는다.
3. 각 fold의 인코딩·전처리·모델을 하나의 sklearn `Pipeline`으로 묶는다.
   전처리기는 해당 fold의 학습 부분에서만 `fit`한다.
4. 내부 CV로 후보 모델을 비교한다. JSON 배포 대상은 지원 범위에 맞춰
   Logistic Regression으로 최종 테스트 전에 고정하고, 의사결정 임계값도 함께 고정한다.
5. 고정된 구성을 최종 테스트 이전 전체 데이터로 다시 학습하고, 잠근 테스트는
   마지막에 한 번만 연다.

랜덤 분할은 시간 변화를 무시한 진단용 비교일 뿐 최종 성능이 아니다.

모델 비교:

- Logistic Regression
- Random Forest
- XGBoost

분류 지표는 Accuracy, Precision, Recall, F1, ROC-AUC, Brier score, 10-bin
calibration error를 기록한다. 혼동행렬은 양성 `1`을 지연으로 두고
`[[TN, FP], [FN, TP]]`로 저장·표시한다. Accuracy 하나로 불균형 데이터를
평가하지 않는다.

Logistic Regression은 `class_weight: null`로 학습한다. 기존 실험에서
`balanced`는 0.5 임계값의 Recall을 높였지만 평균 예측 확률을 실제
지연률보다 크게 부풀렸다. 현재 의사결정 임계값은 0.5로 고정한다.
향후 FP·FN 비용을 반영해 바꾸더라도 내부 CV에서만 결정하고 최종
테스트에 맞춰 튜닝하지 않는다.

## 데이터 재현

공식 BTS 월별 ZIP, 선택 규칙, SHA-256, 실제 행수는
[us_bts_dataset.md](us_bts_dataset.md)에 기록한다.
항공정보포털 XLSX와 국내선 변환 규칙은
[korea_airportal_dataset.md](korea_airportal_dataset.md)에 기록한다.

```bash
PYTHONPATH=src uv run --no-editable python -m lecture_helper.flight_data
```

## 학습

```bash
uv sync --no-editable --extra ml
PYTHONPATH=src uv run --no-editable python -m lecture_helper.flight_training \
  --config configs/flight_delay_example.yaml

PYTHONPATH=src uv run --no-editable python -m lecture_helper.flight_training \
  --config configs/flight_delay_korea.yaml
```

실행 전 `data/manifests/us_bts_quarterly_2019_2023.json`의 해시와 행수를
확인한다.

생성물:

- `flight_delay_model.json`: sklearn 없이 API가 읽을 수 있는 Logistic Regression 계수,
  피처 스키마, 분할, 학습 기간, 지표, 라벨 기준, 의사결정 임계값
- `logistic_regression.pkl`: 로컬 재현·검증용. 기본 API는 이 pickle을 로드하지 않는다.

생성물의 `comparison.cross_validation.skipped`는 선택 패키지 미설치를 기록한다.
`require_all: true`면
하나라도 없을 때 실험을 종료하며 다른 모델로 조용히 대체하지 않는다.

## 2026-10-22 배포 아티팩트

| 시장 | 학습 / 테스트 | Accuracy | Precision | Recall | F1 | ROC-AUC | Brier | 10-bin ECE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 미국 BTS | 400,000 / 100,000 | 0.78153 | 0.50000 | 0.00018 | 0.00037 | 0.66545 | 0.16449 | 0.05763 |
| 국내 Airportal | 349,710 / 167,096 | 0.78275 | 0.35648 | 0.01171 | 0.02267 | 0.62646 | 0.16547 | 0.03209 |

| 시장 | TN | FP | FN | TP |
| --- | ---: | ---: | ---: | ---: |
| 미국 BTS | 78,149 | 4 | 21,843 | 4 |
| 국내 Airportal | 130,373 | 760 | 35,542 | 421 |

이 두 아티팩트는 2026-10-22에 만든 기존 2-way 시간 순서 홀드아웃
결과다. 위의 내부 temporal CV 절차는 소스에 구현했지만, 장시간 학습
승인이 없어 현재 배포 아티팩트는 재학습하지 않았다. 따라서 위 수치를
새 CV 절차의 성능으로 보고하지 않는다. 0.5에서 Recall과 F1이 낮으므로
Accuracy만으로 실용성을 주장하지 않는다.
