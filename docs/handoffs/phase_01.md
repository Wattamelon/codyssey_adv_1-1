# Phase 01 인수인계

## 상태

완료

## 구현한 작업과 변경 파일

- 공식 UCI Online Retail II 전체 2년 워크북 다운로드 및 압축 해제
- 공식 Fashion-MNIST 학습 이미지·라벨 다운로드
- SHA-256, Fashion-MNIST 공식 MD5, IDX 헤더·배열 크기 검증
- UCI 두 시트의 행·컬럼·자료형·기간·결측·키·취소·반품·중복 조사
- 사용자 승인에 따라 Fashion-MNIST를 UCI 상품 코드에 고정 시드로 연결하는 보조 이미지 정책 확정
- `.gitignore`: 사용자의 기존 `*.tsv` 변경을 보존하고 데이터 디렉터리 제외 규칙 추가
- `docs/data_sources.md`: 출처·라이선스·다운로드·보유 파일·체크섬
- `docs/data_dictionary.md`: 원본/표준 컬럼, 자료형, 결측, 키 관계
- `docs/analysis_decisions.md`: 거래·금액·취소·중복·RFM·이미지 정책
- `config/analysis.json`: 후속 Phase가 읽을 경로·컬럼 매핑·정책
- `phases/STATUS.md`: Phase 01 완료로 갱신

## 입력 데이터와 출력 산출물

### 실제 입력

- `data/raw/uci_online_retail_ii/online_retail_ii.zip`: 45,622,418바이트
- `data/raw/uci_online_retail_ii/online_retail_II.xlsx`: 45,622,278바이트
- `data/raw/fashion_mnist/train-images-idx3-ubyte.gz`: 26,421,880바이트
- `data/raw/fashion_mnist/train-labels-idx1-ubyte.gz`: 29,515바이트

원본 데이터는 `.gitignore` 대상이며 로컬에는 실제로 존재한다.

### 확인한 UCI 스키마와 규모

- 시트: `Year 2009-2010` 525,461행, `Year 2010-2011` 541,910행
- 합계: 1,067,371행×8열
- 기간: 2009-12-01 07:45:00~2011-12-09 12:50:00
- 고유 주문 53,628, 원본 상품 표기 5,305, 고객 5,942, 국가 43
- 컬럼: `Invoice`, `StockCode`, `Description`, `Quantity`, `InvoiceDate`, `Price`, `Customer ID`, `Country`
- 자료형: object, int64, float64, datetime64
- 결측: 상품명 4,382, 고객 ID 243,007
- 취소 표시 19,494행, 음수 수량 22,950행, 0 이하 가격 6,207행
- 완전 중복 34,335행
- 유효 구매 후보 805,549행, 고객 5,878명, 주문 36,969건

### 확인한 Fashion-MNIST

- 이미지 `(60000, 28, 28)`, `uint8`, 0~255, IDX magic 2051
- 라벨 `(60000,)`, 값 0~9, IDX magic 2049
- 원본 상품 표기는 5,305개다. Phase 02 문자열 로더에서 `47503J `의 후행 공백을 제거하면 표준 상품 키는 5,304개이며 전체에 중복 없는 보조 이미지 배정이 가능하다.

## 실행·검증

실행 위치: 프로젝트 루트

검증 결과:

- UCI 압축 내부 파일 목록 및 압축 해제 성공
- UCI SHA-256 기록 성공
- Fashion-MNIST SHA-256 기록 성공
- Fashion-MNIST 공식 MD5 두 파일 모두 일치
- Pandas와 openpyxl로 워크북 두 시트 전체 로드 성공
- gzip/struct/NumPy로 IDX 헤더와 본문 길이 검증 성공
- 최소 1,000행·8컬럼 조건 충족
- 수치·범주/텍스트·날짜·이미지 배열 유형 확보
- 고객·날짜·금액·주문 ID·상품명 확보
- `config/analysis.json` 파싱 및 실제 파일 SHA-256 대조 성공
- `git diff --check`와 원본 데이터 Git 제외 규칙 확인 성공

## 결정 및 제약

- 거래 전체 기간을 사용하고 거래 행 무작위 표본은 만들지 않는다.
- 한 행은 주문 상세 한 줄이며 `amount = quantity * unit_price`다.
- Frequency는 유효 고유 주문 수, Monetary는 IQR 처리하지 않은 유효 양수 상세 금액 합계다.
- 기준일은 마지막 유효 구매일 다음 날인 2011-12-10이다.
- 원본 계보를 보존한 뒤 분석 사본에서 완전 중복 첫 행만 유지한다.
- 고객 ID 결측은 채우지 않고 RFM에서 제외한다.
- Fashion-MNIST 연결은 실제 상품 이미지 관계가 아니라 사용자 승인 보조 매핑이다.
- 보조 이미지와 매출·고객 행동의 관계를 비즈니스 인사이트로 해석하지 않는다.

## 미해결 항목

- 실제 UCI 상품 사진과의 의미적 연결은 없다. 이는 숨기지 않고 설정의 `semantic_product_image_link_available=false`로 기록했다.
- 할인, 세금, 배송비 포함 여부는 원본 컬럼만으로 확인할 수 없다.
- 완전 중복 행 일부가 실제 반복 거래일 가능성은 Phase 03 품질 보고서의 한계로 남긴다.

## 다음 Phase에서 사용할 인터페이스와 주의사항

- Phase 02는 `config/analysis.json`을 읽어 두 Excel 시트를 합치는 로더를 구현한다.
- 식별자 세 컬럼은 문자열로 보존하고 `source_sheet`, `source_row_number`를 추가한다.
- Fashion-MNIST IDX는 표준 라이브러리 `gzip`, `struct`와 NumPy로 읽는다.
- 상품-이미지 매핑은 `seed=42`로 한 번 생성해 `data/interim/product_image_map.csv`에 저장한다.
- 이미지 배열을 거래 행마다 복제하지 말고 상품 단위 피처를 캐시한다.
- Excel 입력 엔진 `openpyxl`은 분석 계산이 아니라 Pandas 파일 I/O 의존성으로 환경 문서에 구분한다.
