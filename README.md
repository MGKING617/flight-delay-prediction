# 항공편 출발 지연 예측

창의적문제해결 텀프로젝트입니다. 출발 공항, 도착 공항, 항공사와 날씨를 바탕으로 출발 지연 확률을 보여줍니다.

[사이트 바로가기](https://changmunhae-flight-delay.programmingyu.chatgpt.site/)

한국·미국 국내선과 한국에서 일본·중국·대만·동남아·유럽 등으로 가는 일부 노선을 조회할 수 있습니다. 국제선은 현재 출발지 날씨만 예측에 반영합니다. 결항, 회항과 도착 지연은 예측하지 않습니다.


## 최종 제출 자료

[보고서·코드·데이터·학습 모델 다운로드](https://github.com/MGKING617/flight-delay-prediction/releases/download/submission-2026-11-29/final-submission.zip)

저장소의 코드와 제출 ZIP의 코드는 같은 버전입니다. 원본·전처리 데이터 967개와 학습된 모델은 위 ZIP에 포함되어 있습니다. 압축을 풀고 `코드 및 데이터` 폴더의 [실행 안내](실행안내.md)에 따라 실행하면 됩니다.

- [학습 과정·결과 노트북](프로젝트_학습과결과.ipynb)
- [보고서 그래프 생성 노트북(Colab)](docs/notebooks/Report_visual_generator.ipynb)

## 구성

- `src/lecture_helper/` : 데이터 처리, 학습 코드, 로컬 API
- `frontend/` : 로컬 API용 화면
- `site/` : 현재 공개 사이트의 화면과 Worker 코드
- `docs/` : 데이터 출처와 실험 기록

공개 사이트와 로컬 API의 구성이 다릅니다. 현재 국제선 모델은 공개 사이트에서만 연결되어 있습니다. 로컬 API의 기본 설정은 일정 정보 모델을 사용합니다.

## 로컬 실행

Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js가 필요합니다.

```bash
uv sync --no-editable
cp -n .env.example .env
cd frontend
npm ci
npm run build
cd ..
uv run --no-editable uvicorn --app-dir src --env-file .env lecture_helper.api:app --host 127.0.0.1 --port 8877
```

브라우저에서 `http://127.0.0.1:8877`을 열면 됩니다.

## 학습과 검증

학습에는 미국 BTS 항공편 자료, 한국 공항정보포털 자료와 Open-Meteo 기상 자료를 사용했습니다. 데이터 기간, 모델 비교와 한계는 아래 기록에 정리했습니다.

- [국제선 실험](docs/international_origin_weather_experiment.md)
- [국제선 추가 학습](docs/international_expansion_2026.md)
- [국내선 모델 비교](docs/probability_model_report.md)
- [한국 항공편 자료](docs/korea_airportal_dataset.md)
- [미국 항공편 자료](docs/us_bts_dataset.md)

모델 학습 환경과 테스트:

```bash
uv sync --no-editable --extra ml
PYTHONPATH=src uv run --no-editable pytest
cd site
npm ci
npm test
```

공항 정보에는 [OpenFlights](https://openflights.org/data) 자료를 사용했습니다. 날씨는 [Open-Meteo](https://open-meteo.com/)에서 가져왔습니다.
