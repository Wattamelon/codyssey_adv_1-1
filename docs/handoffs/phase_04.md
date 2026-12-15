# Phase 04 인수인계

## 상태

완료

## 구현한 작업과 변경 파일

- `src/pipeline.py`: Fashion-MNIST IDX 이미지 로드, 이미지 통계 벡터화 계산, 상품 피처 표, 텍스트·날짜 피처, 안전한 거래 조인을 구현했다.
- `scripts/run_analysis.py`: Phase 04 실행과 피처 표·요약·전체 피처 데이터 저장을 추가했다.
- `config/analysis.json`: 이미지 표준편차 `ddof=0`과 계산 축 `(1, 2)`를 명시했다.
- `tests/test_pipeline.py`: 이미지 배열 통계, RGB 축 처리, 키 정렬 독립성, 텍스트·날짜 정책, 조인 무결성, 오류 입력 검증을 추가했다.
- 관련 README, 데이터 사전, 인터페이스, 결정 문서와 상태표에 Phase 04 계약과 실제 결과를 반영했다.

## 입력 데이터와 출력 산출물

- 입력 거래: 정제된 1,033,036행, 상품 5,304개.
- 입력 이미지: Fashion-MNIST 학습 이미지 60,000장, `(60000, 28, 28)`, `uint8`.
- `data/processed/transactions_enriched.csv.gz`: 텍스트·날짜·이미지 피처가 추가된 전체 거래.
- `outputs/tables/image_features.csv`: 상품 5,304개의 `image_index`, `image_mean`, `image_std`.
- `outputs/tables/multimodal_feature_describe.csv`, `multimodal_feature_head.csv`: 피처 기술 통계와 예시.
- `outputs/tables/multimodal_feature_summary.json`, `multimodal_feature_summary.csv`: 피처 범위·결측·메모리·커버리지 요약.
- `outputs/tables/feature_report_phase04.json`: 조인 및 계산 검증 보고서.

## 실행·검증

프로젝트 루트에서 다음을 실행했다.

```bash
.venv/bin/python -m scripts.run_analysis
.venv/bin/python -m unittest discover -s tests -v
```

- 전체 거래 로드 1,067,371행, 중복 제거 후 1,033,036행을 처리했다.
- 상품 이미지 피처 5,304행을 생성했고 모든 거래 상품이 연결되어 누락이 0개다.
- 피처 조인 전후 행 수 1,033,036과 전체 상세 금액 18,855,533.698 GBP가 보존됐다.
- 텍스트·날짜·이미지 파생 변수의 결측은 실제 실행 결과 모두 0건이다.
- 단위 테스트 19개가 모두 통과했다.

## 결정 및 제약

- 이미지 평균·표준편차는 상품별로 선택된 실제 배열에 NumPy 축 연산을 적용하며 `ddof=0`을 사용한다.
- 이미지 원본 47,040,000바이트, 상품 선택 배열 4,158,336바이트이며 통계용 `float64` 버퍼는 약 31.73 MiB다.
- Fashion-MNIST는 UCI 상품 사진이 아니므로 이미지 피처는 배열 처리 기술 검증에만 사용하고 비즈니스 특성으로 해석하지 않는다.
- 거래 조인에는 상품 키 유일성과 `many_to_one` 관계를 강제한다.
- `amount`는 변경하지 않았으며 Phase 03의 `amount_eda`도 별도 상태로 유지한다.

## 미해결 항목

- 없음. RFM 계산과 고객 세분화는 계획대로 Phase 05에서 구현한다.

## 다음 Phase에서 사용할 인터페이스와 주의사항

- `DataAnalyzer.df`는 현재 `featured_df`를 반환한다. 정제 원본은 `cleaned_df`, 이상치 비교본은 `eda_df`에 별도로 있다.
- RFM은 `is_valid_purchase`가 참인 거래만 사용하고 원래 `amount`로 집계해야 한다. 이미지 피처나 `amount_eda`는 RFM 금액에 사용하지 않는다.
- `calculate_rfm()`은 아직 `NotImplementedError`이며 Phase 05 대상이다.
