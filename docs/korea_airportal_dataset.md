# 한국 항공편 데이터

원본은 국토교통부 항공정보포털의 항공기 출도착 정보 XLSX다.

- 조회·내려받기: <https://airportal.go.kr/airport/aircraftInfo.do>
- 항공통계 매뉴얼: <https://www.airportal.go.kr/file/htmlOpen/upload/stats/%ED%95%AD%EA%B3%B5%ED%86%B5%EA%B3%84%EB%A7%A4%EB%89%B4%EC%96%BC.pdf>
- 로컬 배치: 2023-01-01~2025-12-31, ICN·GMP·CJU·PUS·TAE·CJJ
- 원본: `data/raw/flights/korea_airportal/{year}/{month}`
- 가공본: `data/processed/flights/korea_airportal_2023_2025.csv`

원본 XLSX는 변경하지 않는다. `source_manifest.json`에 요청 기간,
출발 공항, 파일별 SHA-256, 크기, 요청 URL을 남긴다. 가공본 report에는
입력·출력 행수, 제외 사유, 출력 SHA-256, 기간을 남긴다.

변환 대상은 목록에 있는 한국 공항 사이의 여객 출발편이다. 국제선,
화물·기타, 스키마가 불완전한 행은 제외한다. 취소·회항은 깃발을
보존하고 학습 로더에서 제외한다.

## 정답 계약

FOIS 통계의 출발 지연은 예정 시각보다 게이트 출발이 **15분 초과**한
경우다. Airportal XLSX에는 이 게이트 실제 시각이 없다. `출발시간`은 포털에
표시된 운항 시각이며, `출발시간-계획시간`을 FOIS 정답으로 쓰지 않는다.

변환 CSV의 `DEP_DELAY`는 숫자 지연 시간이 아니라 공식 상태의 라벨
인코딩이다.

| Airportal `상태` | `DEP_DELAY` | 학습 정답 |
| --- | ---: | ---: |
| `지연` | 16 | 1 |
| `출발` | 0 | 0 |
| `취소`, `회항` | 빈 값 | 학습 제외 |

공통 로더가 `DEP_DELAY >= 15`를 쓰므로, `지연`을 16으로 인코딩해
양성으로 보존한다. 원천이 15분 정확한 경계를 제공하지 않으므로,
한국 정답은 미국 BTS의 `>= 15`와 숫자적으로 완전히 같다고 보고하지 않는다.

`SOURCE_DEPARTURE_OFFSET_MINUTES`는 표시 출발시각과 계획시각의 차이다.
자정 롤오버를 보정한 진단용 값이며 피처·정답에 쓰지 않는다.

## 재현

```bash
PYTHONPATH=src uv run --no-editable python -m lecture_helper.korean_flight_data \
  download \
  --start 2023-01-01 \
  --end 2025-12-31 \
  --origins ICN,GMP,CJU,PUS,TAE,CJJ \
  --raw-dir data/raw/flights/korea_airportal

PYTHONPATH=src uv run --no-editable python -m lecture_helper.korean_flight_data \
  convert \
  --raw-dir data/raw/flights/korea_airportal \
  --output data/processed/flights/korea_airportal_2023_2025.csv \
  --report data/processed/flights/korea_airportal_2023_2025_report.json
```

같은 download 명령을 다시 실행하면 기존 XLSX의 스키마·ZIP 무결성을
검증하고 누락된 파일만 받는다. 다른 공항을 포함하면 `--origins`를
바꾸고 manifest의 `requested_origins`·파일 수를 확인한다.
