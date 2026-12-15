# Phase 03 인수인계

## 상태

완료

## 구현한 작업과 변경 파일

- `src/pipeline.py`
  - `handle_missing_values()`에 `group_mode`, `group_mean`, `group_median` 구현
  - constant/global/leave/error 그룹 전체 결측 fallback 구현
  - 원결측 플래그와 매 호출 원본 재구성으로 멱등성 보장
  - 설정된 8개 사업 컬럼 기준 완전 중복 제거
  - 고객 결측·취소·반품·가격 오류·유효 구매의 행 수와 금액 영향 기록
  - `detect_outliers()`에 Q1·Q3·IQR·경계 직접 계산 구현
  - 경계값, NaN, IQR=0, 빈 데이터, 전체 결측, 잘못된 임계값 정책 구현
  - `treat_outliers()`에 EDA 전용 clip/remove 처리와 원금액 보존 구현
- `scripts/run_analysis.py`
  - 로드 후 상품명 대치, 중복 제거, 유효 구매 금액 IQR 처리까지 확장
  - 결측·그룹 결측·중복·제외 사유·IQR·전후 기술통계 저장
  - Phase 06용 전후 금액 비교 파일 생성
- `tests/test_pipeline.py`
  - 그룹별 최빈값·평균 대치, 전체 결측 fallback
  - 반복 실행 멱등성과 raw 보존
  - 손계산 경계, 경계값 포함, IQR=0, NaN, 빈/전체 결측, 임계값 검증
  - EDA clip과 원본/RFM 금액 분리 검증
- `config/analysis.json`: 대치·IQR·처리 대상·산출물 정책 추가
- `README.md`, `docs/loader_interface.md`, `docs/analysis_decisions.md`: Phase 03 API와 실제 결과 갱신
- `phases/STATUS.md`: Phase 03 완료

## 입력 데이터와 출력 산출물

### 정제 상태

- `raw_df`: 1,067,371행, 변경 없음
- `cleaned_df`: 1,033,036행
- `eda_df`: 1,033,036행, 유효 구매에만 `amount_eda` 값 존재
- Phase 06 전후 비교: `data/processed/amount_iqr_comparison.csv.gz`, 779,425행×8열, 약 7MB

`cleaned_df`와 `eda_df`는 실행 시 원본에서 재구성한다. 대용량 전체 DataFrame을 Git에 저장하지 않는다.

### 추적되는 품질 산출물

- `outputs/tables/missing_before_after.csv`
- `outputs/tables/group_missing_product_name.csv`
- `outputs/tables/duplicate_summary.csv`
- `outputs/tables/quality_exclusions.csv`
- `outputs/tables/iqr_amount_report.csv`
- `outputs/tables/amount_iqr_describe.csv`
- `outputs/tables/quality_report_phase03.json`

## 실행·검증

실행 명령:

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m scripts.run_analysis
```

검증 결과:

- 단위 테스트 13개 통과
- 서로 다른 그룹과 전체 결측 그룹의 최빈값·평균 대치 정답 확인
- 같은 정제 호출을 반복해도 raw 4행, cleaned 3행으로 누적 삭제가 없음을 확인
- `[0,1,2,3,4]`, threshold 0.5의 손계산 경계 `[0,4]`와 같은 값이 이상치가 아님을 확인
- `[5,5,5,5,6,NaN]`에서 IQR=0, 6만 이상치, NaN 1건 별도 집계를 확인
- 빈 데이터·전체 결측·0/음수/NaN/비수치/bool 임계값 오류 확인
- `[1,2,3,4,100]`에서 상한 7, `amount_eda`만 100→7로 치환되고 raw/clean amount는 유지됨을 확인
- 실제 전체 데이터 실행 성공
- 동일 전체 실행 2회의 품질 JSON과 gzip 비교 파일 SHA-256이 각각 동일해 재실행 재현성을 확인

재현성 확인 해시:

- `quality_report_phase03.json`: `69f7ccd14fc59b5071f7d4e8de47cadb169f3b8482eee161709b021cf83f0963`
- `amount_iqr_comparison.csv.gz`: `7d1f70c9acdf9a2c16708400ba1414cd151aa6a19b96b0721b6908958957c833`

### 실제 처리 결과

- 상품명 결측: 4,382→0
- 그룹 통계로 해결: 4,019행
- 전체 결측 상품 그룹: 355개 그룹, 363행 → `UNKNOWN PRODUCT`
- 완전 중복: 34,335행 제거, 1,067,371→1,033,036행
- 중복 행 금액 영향: 431,716.87 GBP
- 중복 제거 후 고객 ID 결측: 235,151행
- 고객 ID만 없어 RFM에서 제외되는 양수 구매 후보: 228,488행, 3,101,456.18 GBP
- 중복 제거 후 유효 구매: 779,425행, 17,374,804.268 GBP
- IQR: Q1 4.95, Q3 19.80, IQR 14.85, 경계 -17.325~42.075 GBP
- 이상치: 63,562행, 유효 구매의 8.15%
- EDA clip 전후 평균: 22.292→14.556 GBP
- EDA clip 전후 표준편차: 227.427→11.942 GBP
- 중앙값: 12.48 GBP로 동일
- 최대값: 168,469.60→42.075 GBP

처리 후 합계 11,344,990.588 GBP는 EDA 치환 합계이며 매출이나 RFM Monetary로 사용하지 않는다.

## 결정 및 제약

- 실제 결측 컬럼이 텍스트이므로 상품 코드별 최빈값을 적용했다. 수치형 그룹 평균/중앙값 경로는 작은 정답 데이터로 검증했다.
- 그룹 전체 결측은 식별 가능한 placeholder `UNKNOWN PRODUCT`를 사용하고 `product_name_was_missing` 플래그를 남긴다.
- 고객 ID는 대치하지 않는다.
- 취소·반품·0 이하 가격 행은 삭제하지 않고 상태 플래그와 제외 영향으로 추적한다.
- 중복 제거는 정제 사본에만 적용하며 원본 계보는 `raw_df`에 남는다.
- `amount`는 항상 원값이다. `amount_eda`만 유효 구매 범위에서 clip한다.
- 취소와 음수 수량은 겹칠 수 있으므로 `quality_exclusions.csv`의 해당 사유는 비배타적이다.
- IQR은 분포 기반 EDA 규칙이므로 정상 대량 주문을 이상치로 분류할 가능성이 있다. 그래서 RFM에서는 원금액을 유지한다.

## 미해결 항목

- 상품명 `UNKNOWN PRODUCT` 363건은 외부 상품 마스터 없이는 복원할 수 없다.
- 중복 34,335행 일부가 실제 반복 상품 줄일 가능성은 원본에 상세 행 ID가 없어 완전히 판별할 수 없다.
- `amount_eda`에 대한 시각적 전후 비교는 Phase 06에서 수행한다.
- `calculate_rfm()`은 Phase 05까지 미구현이다.

## 다음 Phase에서 사용할 인터페이스와 주의사항

```python
analyzer = DataAnalyzer()
analyzer.load_data()
cleaned = analyzer.handle_missing_values(
    strategy="group_mode",
    group_col="product_id",
    target_col="product_name",
    fallback_strategy="constant",
    fallback_value="UNKNOWN PRODUCT",
)
eda = analyzer.treat_outliers(
    column="amount",
    threshold=1.5,
    method="clip",
    output_col="amount_eda",
    valid_only=True,
)
```

- Phase 04는 `cleaned_df`의 `product_id`, `product_name`, `image_index`를 사용한다.
- 이미지 피처는 상품 단위로 한 번 계산해 다대일 조인한다.
- Phase 04와 Phase 05는 `amount_eda`를 거래 금액으로 사용하지 않는다.
- `product_name_was_missing`은 텍스트 피처 해석 시 보조 품질 플래그로 유지한다.
