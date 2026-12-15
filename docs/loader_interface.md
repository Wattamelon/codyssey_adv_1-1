# DataAnalyzer 로더 인터페이스

## 생성자

```python
DataAnalyzer(
    data_path=None,
    config_path="config/analysis.json",
    project_root=None,
)
```

- 상대 경로는 현재 셸 위치가 아니라 `project_root`를 기준으로 해석한다.
- `project_root`를 생략하면 `src/`의 상위 디렉터리를 사용한다.
- `data_path`를 생략하면 설정의 UCI 워크북 경로를 사용한다.

## 상태 구분

| 속성 | 역할 | Phase 02 상태 |
|---|---|---|
| `raw_df` | 표준화·검증·이미지 키 조인까지 끝난 로더 스냅샷 | `load_data()` 후 DataFrame |
| `cleaned_df` | 결측·중복 등 합의된 품질 처리를 적용한 별도 상태 | `handle_missing_values()`가 생성 |
| `eda_df` | 이상치 처리 전후 비교에 사용하는 별도 상태 | `treat_outliers()`가 생성 |
| `featured_df` | 정제 거래에 텍스트·날짜·이미지 피처를 추가한 별도 상태 | `engineer_features()`가 생성 |
| `df` | `featured_df`, `cleaned_df`, `raw_df` 순으로 최신 상태를 반환하는 읽기 속성 | 사용 가능 |
| `image_map_df` | 상품당 한 행의 Fashion-MNIST 보조 매핑 | `load_data()` 후 DataFrame |
| `image_features_df` | 상품당 한 행의 이미지 인덱스·평균·표준편차 | `engineer_features()` 후 DataFrame |
| `rfm_df` | 유효 구매 고객당 한 행의 RFM·점수·세그먼트 | `calculate_rfm()` 후 DataFrame |
| `segment_summary_df` | 세그먼트별 고객·RFM·매출 요약 | `calculate_rfm()` 후 DataFrame |
| `quality_report` | 행·날짜·키·결측·취소·유효 구매 로드 요약 | `load_data()` 후 dict |

원본 파일은 어떤 단계에서도 수정하지 않는다. Phase 03은 `raw_df`를 직접 덮어쓰지 않고 `cleaned_df`를 만든다.

## 구현된 메서드

### `load_data(validate_expected_shape=True) -> pd.DataFrame`

- Excel 두 시트 또는 명시적인 CSV 입력을 읽는다.
- 필수 컬럼과 설정된 시트를 검사한다.
- 표준 컬럼으로 이름을 바꾸고 식별자를 문자열로 보존한다.
- 변환 불가능한 날짜·수치, 무한대, 빈 입력에 명시적으로 실패한다.
- `amount`, 취소·반품·유효 구매 플래그를 추가한다.
- 고유 상품 이미지 매핑을 생성 또는 검증한다.
- `many_to_one` 검증 후 `image_index`를 조인하고 행 수와 금액 합계 보존을 확인한다.

### `build_product_image_map(product_ids) -> pd.DataFrame`

- Fashion-MNIST IDX 헤더와 라벨 수를 확인한다.
- 정렬된 상품 ID와 `seed=42` 순열을 중복 없이 연결한다.
- 기존 매핑이 있으면 키·인덱스·시드·상품 집합을 재검증한다.

### `merge_many_to_one(left, right, on, amount_column=None, lookup_name="lookup")`

- 오른쪽 키의 결측·중복을 거부한다.
- Pandas의 `validate="many_to_one"`을 사용한다.
- 조인 전후 행 수와 선택적 금액 합계가 같은지 확인한다.

## 품질 처리 메서드

```python
handle_missing_values(
    strategy="group_mode",
    group_col="product_id",
    target_col="product_name",
    fallback_strategy="constant",
    fallback_value="UNKNOWN PRODUCT",
    drop_duplicates=True,
) -> pd.DataFrame
```

`raw_df`에서 매번 새로 시작해 `cleaned_df`를 생성한다. `group_mode`, `group_mean`, `group_median`을 지원하며 그룹 전체 결측은 constant/global/leave/error 정책으로 처리한다. 설정의 8개 사업 컬럼 기준 완전 중복도 이 단계에서 제거한다.

```python
detect_outliers(
    column,
    threshold=1.5,
    data=None,
    subset_mask=None,
) -> pd.DataFrame
```

Q1, Q3, IQR과 경계를 직접 계산해 경계 밖 행을 반환하고 `outlier_reports`, `outlier_masks`에 근거를 보존한다. 경계와 같은 값은 이상치가 아니다. 결측은 사분위 계산에서 제외하되 개수를 기록하며, 빈 데이터와 전체 결측은 오류다. IQR이 0이면 Q1과 다른 값만 경계 밖으로 판정된다.

```python
treat_outliers(
    column="amount",
    threshold=1.5,
    method="clip",
    output_col="amount_eda",
    valid_only=True,
) -> pd.DataFrame
```

유효 구매만 대상으로 EDA 전용 컬럼을 경계 치환한다. 원본 `amount`, `raw_df`, `cleaned_df`는 변경하지 않는다.

## 멀티모달 피처 메서드

```python
load_fashion_images() -> np.ndarray
calculate_image_statistics(images, ddof=0, pixel_min=0, pixel_max=255)
build_image_feature_table(mapping, images, ddof=0, pixel_min=0, pixel_max=255)
create_text_date_features(frame, text_col="product_name", date_col="order_date")
engineer_features(...) -> pd.DataFrame
```

- gzip IDX 헤더와 본문 길이를 검사한 뒤 실제 `(60000, 28, 28)` `uint8` 배열을 읽는다.
- 전체 이미지에 축 연산을 적용해 상품별 평균과 모집단 표준편차를 벡터화 계산한다. 개별 이미지 반복문은 사용하지 않는다.
- 텍스트는 공백 제거 후 길이·단어 수를, 날짜는 월·월요일 기준 요일·연월을 만든다.
- 상품 이미지 표의 키와 인덱스 유일성을 검사하고 거래에 `many_to_one`으로 조인한다.
- 조인 전후 행 수와 `amount` 합계를 확인하며 `cleaned_df`와 원본 금액은 바꾸지 않는다.

## RFM 메서드

```python
calculate_rfm(
    customer_col="customer_id",
    date_col="order_date",
    amount_col="amount",
    order_col="order_id",
    reference_date=None,
    start_date=None,
    end_date=None,
    quantiles=4,
) -> pd.DataFrame
```

- `cleaned_df`의 `is_valid_purchase=True` 행만 사용하고 기준일 이후 거래를 제외한다.
- Recency는 달력 일수, Frequency는 고유 주문 수, Monetary는 원래 `amount` 합계다.
- `qcut(..., duplicates="drop")`으로 동점을 보존한다. 축소된 구간은 1~4점 척도에 재배치한다.
- 고객별 `rfm_df`, 세그먼트별 `segment_summary_df`, 기준과 검증값을 담은 `rfm_report`를 생성한다.
- 모든 고객은 VIP, Loyal, New, At Risk, Promising, Others 중 정확히 하나에 속한다.
