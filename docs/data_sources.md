# 데이터 출처

확인일: 2026-12-14

## 선정 결과

거래 데이터는 UCI Machine Learning Repository의 **Online Retail II** 전체 2년 데이터를 사용한다. 이미지 배열 연산은 Zalando Research의 **Fashion-MNIST 학습 세트**를 사용한다.

두 데이터셋은 원래 서로 관계가 없다. Fashion-MNIST 이미지는 UCI 상품의 실제 사진이 아니며, NumPy 이미지 배열 처리 요구사항을 검증하기 위한 보조 입력이다. 이 예외는 데이터 선정 과정에서 사용자가 승인했다. 연결은 `stock_code`와 고정된 `image_index` 사이의 재현 가능한 매핑으로만 구성하며, 이미지 피처를 실제 상품의 시각 특성이나 비즈니스 성과로 해석하지 않는다.

## UCI Online Retail II

| 항목 | 내용 |
|---|---|
| 공식 페이지 | <https://archive.ics.uci.edu/dataset/502/online+retail+ii> |
| 직접 다운로드 | <https://archive.ics.uci.edu/static/public/502/online%2Bretail%2Bii.zip> |
| 제작자 | Daqing Chen |
| 인용 | Chen, D. (2012). Online Retail II. UCI Machine Learning Repository. DOI: 10.24432/C5CG6D |
| 라이선스 | CC BY 4.0 |
| 관측 대상 | 영국 비점포 소매업체의 실제 거래 |
| 공식 설명 기간 | 2009-12-01~2011-12-09 |
| 실제 보유 여부 | 보유 |

### 보유 파일과 무결성

| 프로젝트 상대 경로 | 바이트 | SHA-256 |
|---|---:|---|
| `data/raw/uci_online_retail_ii/online_retail_ii.zip` | 45,622,418 | `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb` |
| `data/raw/uci_online_retail_ii/online_retail_II.xlsx` | 45,622,278 | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` |

압축 파일에는 `online_retail_II.xlsx` 한 개가 있다. 워크북은 다음 두 시트로 구성된다.

| 시트 | 행 | 열 |
|---|---:|---:|
| `Year 2009-2010` | 525,461 | 8 |
| `Year 2010-2011` | 541,910 | 8 |
| 합계 | 1,067,371 | 8 |

두 시트의 컬럼은 동일하다. 전체 실제 범위는 2009-12-01 07:45:00부터 2011-12-09 12:50:00까지다.

## Fashion-MNIST

| 항목 | 내용 |
|---|---|
| 공식 저장소 | <https://github.com/zalandoresearch/fashion-mnist> |
| 원 데이터 안내 | <https://github.com/zalandoresearch/fashion-mnist#get-the-data> |
| 라이선스 | MIT |
| 사용 범위 | 학습 이미지 60,000장과 대응 라벨 |
| 실제 보유 여부 | 보유 |

공식 S3 응답 지연으로 동일한 공식 GitHub 저장소의 `data/fashion/` 파일을 내려받았다.

| 프로젝트 상대 경로 | 바이트 | SHA-256 | 공식 MD5 |
|---|---:|---|---|
| `data/raw/fashion_mnist/train-images-idx3-ubyte.gz` | 26,421,880 | `3aede38d61863908ad78613f6a32ed271626dd12800ba2636569512369268a84` | `8d4fb7e6c68d591d4c3dfef9ec88bf0d` |
| `data/raw/fashion_mnist/train-labels-idx1-ubyte.gz` | 29,515 | `a04f17134ac03560a47e3764e11b92fc97de4d1bfaf8ba1a3aa29af54cc90845` | `25c81989df183df01b3e8a0aad5dffbe` |

IDX 헤더와 본문을 실제로 검사했다.

- 이미지 magic number: 2051
- 이미지 배열: `(60000, 28, 28)`
- 자료형: `uint8`
- 픽셀 범위: 0~255
- 라벨 magic number: 2049
- 라벨 수와 범위: 60,000개, 0~9

## 다운로드 재현 절차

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

다운로드 후 `shasum -a 256`과 Fashion-MNIST 공식 MD5를 위 표와 비교한다. 원본과 이후 생성 데이터는 `.gitignore`로 제외하며 Git에 재배포하지 않는다.

## 관계와 용량 정책

- 거래와 상품명: 같은 UCI 행의 `StockCode`와 `Description`을 사용한다.
- 주문과 고객: `Invoice`와 `Customer ID`를 사용한다.
- 보조 이미지: 공백을 제거해 표준화한 고유 `stock_code` 5,304개에 Fashion-MNIST 학습 이미지 인덱스를 `seed=42`로 섞어 중복 없이 하나씩 배정한다. 원본 고유 표기는 5,305개지만 `47503J `의 후행 공백을 제거하면 기존 `47503J`와 같은 키가 된다.
- 매핑은 `data/interim/product_image_map.csv`에 저장하고 이후 실행에서 재사용한다.
- 이미지 배열을 거래 1,067,371행마다 복제하지 않는다. 상품 단위 Mean/Std를 계산한 뒤 `stock_code`로 다대일 조인한다.
- 확인된 원본 총 보관량은 압축 파일, 워크북, Fashion-MNIST 파일을 합쳐 약 112MB다.

## 알려진 제한

Fashion-MNIST는 의류 이미지지만 UCI 판매점은 주로 선물용 생활상품을 판매한다. 따라서 이미지와 상품 간 의미적 관계가 없으며 이미지 Mean/Std와 매출·고객 행동의 상관관계를 비즈니스 인사이트로 사용하지 않는다. Fashion-MNIST 라벨도 UCI 상품 카테고리로 사용하지 않는다.
