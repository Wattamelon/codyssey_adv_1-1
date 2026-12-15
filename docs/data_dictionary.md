# 데이터 사전

## UCI 거래 원본

워크북 두 시트는 동일한 스키마를 가진다. 로더는 두 시트를 합치고 원본 추적용 `source_sheet`, `source_row_number`를 추가한다.

| 원본 컬럼 | 표준 컬럼 | 의미·단위 | 원본 자료형 | 결측 허용 | 키와 처리 |
|---|---|---|---|---|---|
| `Invoice` | `order_id` | 송장·주문 번호 | object | 아니요 | 고객별 Frequency의 고유 주문 키. `C`로 시작하면 취소 |
| `StockCode` | `product_id` | 상품 코드 | object | 아니요 | 상품명과 보조 이미지 매핑 키. 문자열로 보존 |
| `Description` | `product_name` | 상품 설명·상품명 | object | 예 | 4,382건 결측. 상품 코드별 최빈값 대치 후보 |
| `Quantity` | `quantity` | 거래 상품 수량, 개 | int64 | 아니요 | 음수는 반품·취소 신호 |
| `InvoiceDate` | `order_date` | 거래 생성 일시 | datetime64[ns] | 아니요 | Recency와 시계열 기준 |
| `Price` | `unit_price` | 상품 단가, GBP | float64 | 아니요 | 0 이하 값은 유효 구매에서 제외 |
| `Customer ID` | `customer_id` | 익명 고객 식별자 | float64 | 예 | 243,007건 결측. nullable 정수 문자열로 표준화하고 RFM에서 결측 제외 |
| `Country` | `country` | 고객 국가 | object | 아니요 | 범주형 변수 |

### 원본 추적·파생 컬럼

| 컬럼 | 의미 | 자료형 | 생성 시점 |
|---|---|---|---|
| `source_sheet` | 원본 워크북 시트명 | string | Phase 02 로드 |
| `source_row_number` | 시트 안의 원본 데이터 행 번호 | int64 | Phase 02 로드 |
| `amount` | `quantity * unit_price`, GBP 단위 상세 행 금액 | float64 | Phase 02 로드 |
| `is_cancellation` | 주문 번호가 대소문자 무관 `C`로 시작하는지 | bool | Phase 02 로드 |
| `is_return` | 수량이 0보다 작은지 | bool | Phase 02 로드 |
| `is_valid_purchase` | 고객·날짜가 있고 취소가 아니며 수량·단가가 모두 양수인지 | bool | Phase 02 로드 |
| `product_name_was_missing` | 원본 상품명이 결측이었는지 나타내는 품질 플래그 | bool | Phase 03 |
| `amount_eda` | 유효 구매 `amount`를 IQR 경계로 치환한 EDA 전용 금액 | float64 | Phase 03 |
| `amount_is_outlier` | 유효 구매 금액이 원래 IQR 경계 밖이었는지 | bool | Phase 03 |
| `product_name_length` | 앞뒤 공백을 제거한 상품명 문자열 길이. 결측은 결측으로 유지하고 빈 문자열은 0 | nullable integer | Phase 04 |
| `product_name_word_count` | 앞뒤 공백 제거 후 공백 기준 단어 수. 결측은 결측으로 유지하고 빈 문자열은 0 | nullable integer | Phase 04 |
| `order_month` | 주문 월, 1~12 | nullable integer | Phase 04 |
| `order_weekday` | 주문 요일, 월요일 0~일요일 6 | nullable integer | Phase 04 |
| `order_year_month` | 주문 연월 문자열 `YYYY-MM` | string | Phase 04 |
| `image_index` | Fashion-MNIST 학습 이미지 인덱스 | int64 | Phase 02 매핑 |
| `image_mean` | 실제 매핑된 28×28 `uint8` 이미지의 축 `(1, 2)` 픽셀 평균 | float64 | Phase 04 |
| `image_std` | 같은 픽셀의 모집단 표준편차(`ddof=0`) | float64 | Phase 04 |

## 키 관계와 행 증식 방지

- `order_id` 하나에는 여러 거래 상세 행이 존재한다.
- `product_id` 하나에는 여러 거래 행과 여러 원본 상품명 표기가 존재할 수 있다.
- `product_image_map`은 `product_id`당 정확히 한 행이어야 한다.
- 이미지 피처 조인은 거래 `N`행 대 상품 이미지 `1`행의 `many_to_one` 관계를 검증한다.
- 주문 전체 금액 컬럼은 없다. `amount`는 상세 행 금액이므로 유효 상세 행을 합산한다.
- 원본에는 8개 사업 컬럼이 모두 같은 완전 중복 행이 34,335건 있다. 원본 행 추적 키로 구별한 뒤 분석 사본에서 첫 행만 유지한다.

## Fashion-MNIST 원본

| 파일 | 내용 | 논리 자료형·형태 | 검증 |
|---|---|---|---|
| `train-images-idx3-ubyte.gz` | 학습 이미지 | `uint8`, `(60000, 28, 28)` | magic 2051, 픽셀 0~255 |
| `train-labels-idx1-ubyte.gz` | 이미지 라벨 | `uint8`, `(60000,)` | magic 2049, 값 0~9 |

라벨은 출처 추적용으로 매핑 표에 보존할 수 있지만 UCI 상품 카테고리나 분석 변수로 사용하지 않는다.

## 고객별 RFM 결과

`outputs/tables/rfm_customers.csv`는 유효 구매가 한 건 이상인 고객당 한 행이다.

| 컬럼 | 의미 |
|---|---|
| `customer_id` | 문자열 고객 식별자 |
| `first_purchase` | 분석 기간 안 첫 유효 구매 시각 |
| `last_purchase` | 분석 기간 안 마지막 유효 구매 시각 |
| `recency` | 기준일 2011-12-10과 마지막 구매일 사이 달력 일수 |
| `frequency` | 유효 `order_id` 고유 개수 |
| `monetary` | 유효 상세 행의 원래 `amount` 합계, GBP |
| `r_score` | Recency가 작을수록 높은 1~4점 |
| `f_score` | Frequency가 클수록 높은 1~4점. 동점 경계 축소로 실제 점수는 1·2·4 |
| `m_score` | Monetary가 클수록 높은 1~4점 |
| `rfm_score` | R·F·M 점수를 순서대로 연결한 문자열 |
| `segment` | 우선순위 규칙으로 배정된 단일 고객 세그먼트 |

## 확인된 실제 규모와 품질

| 항목 | 값 |
|---|---:|
| 거래 행 | 1,067,371 |
| 원본 컬럼 | 8 |
| 고유 주문 번호 | 53,628 |
| 고유 상품 코드 | 원본 표기 5,305 / 공백 제거 후 5,304 |
| 고유 고객 | 5,942 |
| 국가 | 43 |
| 상품명 결측 | 4,382 |
| 고객 ID 결측 | 243,007 |
| 취소 표시 행 | 19,494 |
| 음수 수량 행 | 22,950 |
| 0 이하 가격 행 | 6,207 |
| 완전 중복 행 | 34,335 |
| 유효 구매 후보 행 | 805,549 |
| 유효 구매 고객 | 5,878 |
| 유효 구매 주문 | 36,969 |
