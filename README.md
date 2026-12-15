# Online Retail II 고객 분석

UCI Online Retail II의 2년 거래를 정제하고 멀티모달 피처, RFM 고객 세분화, 통계 분석과 여섯 종류의 차트를 재현하는 프로젝트다. 모든 주요 계산은 `DataAnalyzer`와 재사용 가능한 시각화 함수에 구현되어 있으며 CLI와 노트북이 같은 코드를 사용한다.

필수 로컬 구현은 Phase 08 통합 검증을 완료했다. 원본 CLI, 새 커널 노트북과 24개 테스트가 성공했으며 상세 근거는 [통합 검증 보고서](docs/validation_report.md)에 있다. GitHub 원격 저장소 제출은 아직 수행하지 않았다.

## 핵심 결과

| 항목 | 실제 결과 |
|---|---:|
| 원본 거래 | 1,067,371행 × 8개 원본 컬럼 |
| 실제 기간 | 2009-12-01 07:45~2011-12-09 12:50 |
| 중복 제거 후 거래 | 1,033,036행 |
| 유효 구매 | 779,425행, 36,969주문 |
| RFM 고객 | 5,878명 |
| 유효 구매 금액 | £17,374,804.268 |
| 세그먼트 | VIP, Loyal, New, At Risk, Promising, Others |
| 보조 이미지 연결 | 표준 상품 코드 5,304개, 누락 0개 |

고객 Monetary는 중앙값 £867.74, 평균 £2,955.90로 오른쪽 꼬리가 크다. VIP 626명은 고객의 10.65%지만 유효 구매 금액의 53.34%를 차지한다. Frequency–Monetary 상관은 Pearson 0.628, Spearman 0.858이지만 집계 구조가 포함된 상관이며 인과관계는 아니다.

## 데이터 출처와 라이선스

| 데이터 | 용도 | 규모 | 라이선스·출처 |
|---|---|---:|---|
| UCI Online Retail II | 실제 거래·고객 분석 | 1,067,371 × 8 | [UCI 공식 페이지](https://archive.ics.uci.edu/dataset/502/online+retail+ii), CC BY 4.0 |
| Fashion-MNIST 학습 이미지 | NumPy 배열 피처 시연 | 60,000 × 28 × 28 | [Zalando Research](https://github.com/zalandoresearch/fashion-mnist), MIT |

UCI 원본 컬럼은 `Invoice`, `StockCode`, `Description`, `Quantity`, `InvoiceDate`, `Price`, `Customer ID`, `Country`다. 표준 컬럼과 자료형·파생 변수는 [데이터 사전](docs/data_dictionary.md), 체크섬과 정확한 다운로드 주소는 [데이터 출처 문서](docs/data_sources.md)에 있다.

Fashion-MNIST는 UCI 상품의 실제 사진이 아니다. 고정 시드로 상품 코드에 이미지를 하나씩 연결해 픽셀 평균·표준편차 계산만 검증한다. 이미지 피처를 상품의 외형이나 매출 성과로 해석하지 않으며 Fashion-MNIST 라벨도 상품 카테고리로 사용하지 않는다.

## 분석 정책

### 전처리

- 상품명 결측 4,382건은 같은 상품 코드의 최빈값으로 대치하고, 그룹 전체가 결측이면 `UNKNOWN PRODUCT`를 사용한다.
- 8개 원본 사업 컬럼 기준 완전 중복 34,335행은 분석 사본에서 첫 행만 유지한다. 원본 파일은 변경하지 않는다.
- 고객 ID 결측 거래는 거래 EDA에는 유지하지만 고객 RFM에서는 제외한다.
- 유효 구매는 고객·날짜가 있고 취소 주문이 아니며 수량과 단가가 모두 양수인 행이다.
- 유효 상세 금액의 1.5×IQR 상한은 £42.075이고 63,562행이 이를 초과한다. `amount_eda`만 경계 치환하며 RFM과 월별 집계는 원래 `amount`를 사용한다.

### 멀티모달 피처

- 실제 Fashion-MNIST `uint8` 배열에서 상품별 픽셀 평균과 모집단 표준편차(`ddof=0`)를 NumPy 축 연산으로 계산한다.
- 상품명 앞뒤 공백 제거 후 길이·단어 수를 만들고 주문 월·요일·연월을 파생한다.
- 상품 피처는 키 유일성과 `many_to_one`을 검증해 조인하며 전후 행 수와 금액 합계를 대사한다.

### RFM 정의와 세그먼트

- 기준일: 2011-12-10 00:00:00
- Recency: 기준일과 마지막 유효 구매일 사이 달력 일수
- Frequency: 고객별 유효 `order_id` 고유 개수
- Monetary: 고객별 유효 상세 행의 원래 `amount` 합계

동점을 고객 ID 순서로 나누지 않고 `qcut(..., duplicates="drop")`으로 중복 분위 경계를 축소한다. Frequency는 동점 때문에 3개 유효 구간과 점수 1·2·4를 사용한다.

| 우선순위 | 세그먼트 | 규칙 | 고객 수 |
|---:|---|---|---:|
| 1 | VIP | R=4, F=4, M=4 | 626 |
| 2 | Loyal | R≥3, F=4 | 482 |
| 3 | New | Frequency=1, R≥3, 첫 구매=마지막 구매 | 371 |
| 4 | At Risk | R≤2이고 F=4 또는 M≥3 | 925 |
| 5 | Promising | R≥3이고 F≥2 또는 M≥3 | 1,032 |
| 6 | Others | 위 규칙에 해당하지 않음 | 2,442 |

## 주요 차트

- [고객 Monetary 히스토그램](outputs/figures/01_histogram.png)
- [IQR 처리 전후 박스플롯](outputs/figures/02_boxplot_before_after.png)
- [RFM 세그먼트 고객 수](outputs/figures/03_segment_bar.png)
- [RFM 상관 히트맵](outputs/figures/04_correlation_heatmap.png)
- [Frequency–Monetary 산점도](outputs/figures/05_scatter.png)
- [월별 유효 구매 금액](outputs/figures/06_monthly_sales.png)

![RFM 세그먼트 고객 수](outputs/figures/03_segment_bar.png)

![월별 유효 구매 금액](outputs/figures/06_monthly_sales.png)

상세한 수치와 관측·해석 구분은 [통계 분석 문서](docs/statistical_findings.md)에서 확인할 수 있다.

## 비즈니스 인사이트와 검증 계획

### 1. VIP 유지 실험

- 근거: VIP 626명은 고객의 10.65%지만 유효 구매 금액 £9,266,993.154, 전체의 53.34%를 차지한다.
- 대상: VIP 세그먼트.
- 실행: 가격 할인보다 조기 상품 안내, 전용 서비스나 우선 응대를 무작위 대조군과 비교한다.
- 기대 효과: VIP 재구매 유지와 이탈 감소라는 가설이며 현재 분석에서 효과가 측정된 것은 아니다.
- 검증: 60·90일 재구매율, 주문 빈도, 주문당 공헌이익, 혜택 비용을 처리군·대조군으로 측정한다.
- 추가 데이터·반증: 원가·마진·캠페인 노출·혜택 비용이 필요하다. 재구매율이나 순이익의 유의한 순증이 없으면 가설을 기각한다.

### 2. At Risk 재활성화 실험

- 근거: At Risk는 925명(15.74%)이며 중앙 Recency 264일, Monetary 중앙값 £1,586.54다.
- 대상: At Risk 세그먼트.
- 실행: 휴면 기간과 과거 구매 수준에 따라 리마인드, 비가격 메시지, 제한적 혜택을 단계화하고 무접촉 대조군을 둔다.
- 기대 효과: 30일 안의 재활성화 증가라는 가설이며 할인 효과나 이익 증가는 아직 확인되지 않았다.
- 검증: 30일 재구매율, 순증 금액, 할인 후 공헌이익, 수신 거부율을 측정한다.
- 추가 데이터·반증: 연락 동의·탈퇴·메시지 노출·원가 데이터가 필요하다. 대조군 대비 순증 또는 이익 개선이 없으면 캠페인을 중단한다.

### 3. 연말 수요 대응 가설

- 근거: 완전한 월 중 2010-11은 £1,166,460.022, 2011-11은 £1,156,205.610이며 두 해 모두 9~11월에 상승했다.
- 대상: 전체 고객과 주문 운영. 첫 달 2009-12와 마지막 달 2011-12는 부분 월이라 비교에서 제외한다.
- 실행: 9월 이전 재고·인력 준비와 시즌 캠페인 홀드아웃을 설계한다.
- 기대 효과: 품절과 처리 지연 감소, 순증 주문 증가라는 가설이다. 두 해의 관측만으로 계절성을 확정하지 않는다.
- 검증: 품절률, 주문 처리시간, 취소율, 홀드아웃 대비 순증 주문과 공헌이익을 측정한다.
- 추가 데이터·반증: 재고, 프로모션, 가격 변경, 원가와 더 긴 연도 데이터가 필요하다. 반복 패턴이나 홀드아웃 효과가 없으면 계절 수요 가설을 수정한다.

## 환경 설치

Python 3.8 이상을 지원하며 현재 검증 환경은 Python 3.12다.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

노트북 실행 도구까지 설치하려면 다음을 사용한다.

```bash
python -m pip install -r requirements-dev.txt
```

## 데이터 준비

프로젝트 루트에서 실행한다.

```bash
mkdir -p data/raw/uci_online_retail_ii data/raw/fashion_mnist

curl -L --fail --retry 3 \
  -o data/raw/uci_online_retail_ii/online_retail_ii.zip \
  "https://archive.ics.uci.edu/static/public/502/online%2Bretail%2Bii.zip"

unzip -n data/raw/uci_online_retail_ii/online_retail_ii.zip \
  -d data/raw/uci_online_retail_ii

curl -L --fail --retry 3 \
  -o data/raw/fashion_mnist/train-images-idx3-ubyte.gz \
  "https://raw.githubusercontent.com/zalandoresearch/fashion-mnist/master/data/fashion/train-images-idx3-ubyte.gz"

curl -L --fail --retry 3 \
  -o data/raw/fashion_mnist/train-labels-idx1-ubyte.gz \
  "https://raw.githubusercontent.com/zalandoresearch/fashion-mnist/master/data/fashion/train-labels-idx1-ubyte.gz"
```

다운로드 후 [기록된 SHA-256](docs/data_sources.md)과 비교한다. 원본과 생성된 대용량 데이터는 Git에 포함하지 않는다.

## 실행 방법

전체 파이프라인과 산출물을 재생성한다.

```bash
python -m scripts.run_analysis
```

현재 디렉터리와 무관하게 실행할 때는 프로젝트 루트를 명시한다.

```bash
/absolute/path/to/project/.venv/bin/python \
  /absolute/path/to/project/scripts/run_analysis.py \
  --project-root /absolute/path/to/project
```

실행된 출력이 저장된 분석 노트북을 열거나 새로 실행한다.

```bash
jupyter notebook notebooks/analysis_report.ipynb

# CLI로 새 커널 전체 실행
jupyter nbconvert --to notebook --execute \
  notebooks/analysis_report.ipynb --inplace \
  --ExecutePreprocessor.timeout=600
```

노트북은 프로젝트 루트와 `notebooks/` 양쪽에서 경로를 자동으로 찾는다.

## 주요 산출물

| 경로 | 내용 |
|---|---|
| [`notebooks/analysis_report.ipynb`](notebooks/analysis_report.ipynb) | 처음부터 끝까지 실행된 분석 보고서 |
| [`outputs/tables/rfm_customers.csv`](outputs/tables/rfm_customers.csv) | 고객별 RFM·점수·세그먼트 |
| [`outputs/tables/segment_summary.csv`](outputs/tables/segment_summary.csv) | 세그먼트별 고객·금액 요약 |
| [`outputs/tables/descriptive_statistics.csv`](outputs/tables/descriptive_statistics.csv) | 거래·RFM 기술통계 |
| [`outputs/tables/correlation_pairs.csv`](outputs/tables/correlation_pairs.csv) | Pearson·Spearman 상관 |
| [`outputs/tables/monthly_sales.csv`](outputs/tables/monthly_sales.csv) | 무거래 월을 0으로 보정한 월별 유효 구매 금액 |
| [`outputs/figures/`](outputs/figures) | 필수 차트 6종 |
| [`docs/analysis_decisions.md`](docs/analysis_decisions.md) | 분석 정책과 단계별 실제 결과 |
| [`docs/validation_report.md`](docs/validation_report.md) | 필수 요구사항 대응과 전체 재실행 근거 |

## 테스트

```bash
python -m unittest discover -s tests -v
```

테스트는 손계산 RFM, 결측·중복·IQR 경계, 이미지 벡터화, 안전한 조인, 통계·상관, 누락 월 보정과 차트 파일·figure 종료를 검증한다.

## 한계

- 거래 관측 데이터이므로 상관관계만으로 원인이나 캠페인 효과를 주장하지 않는다.
- 고객 ID가 없는 양수 구매 228,488행, £3,101,456.18은 고객별 RFM에서 제외된다.
- 원가, 마진, 배송비, 할인, 재고, 캠페인 노출과 고객 연락 동의 데이터가 없어 수익성과 인과 효과를 직접 평가할 수 없다.
- Fashion-MNIST는 UCI 상품의 실제 이미지가 아니며 이미지 통계는 기술 검증용이다.
- 저장소 원격 URL은 실제 공개·push가 확인되기 전까지 기재하지 않는다.
