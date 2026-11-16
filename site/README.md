# 공개 사이트 코드

`src/`는 화면, `worker/`는 예측 API 코드입니다. 프로젝트 전체 설명과 로컬 실행 방법은 상위 README를 참고하세요.

```bash
npm ci
npm test
bash scripts/build.sh
node scripts/test-worker.mjs
```

학습 데이터와 모델 파일은 저장소에 없습니다. 국제선 노선 목록도 학습 결과로 생성하므로 별도로 준비해야 합니다. 목록이 없으면 빌드는 가능하지만 국제선은 조회할 수 없습니다. 공개 환경에서는 모델을 `MODEL_KR_*`, `MODEL_US_*`, `MODEL_INTL_*`, `MODEL_INTL2_*` 환경 변수로 설정합니다. 다른 주소에 배포할 때는 `worker/index.js`의 `PUBLIC_ORIGIN`을 해당 주소에 맞게 바꿔야 합니다.
