# Phase 02 인수인계

## 상태

완료

## 구현한 작업과 변경 파일

- `src/__init__.py`, `src/pipeline.py`
  - 프로젝트 루트 기준 경로 해석
  - Excel 두 시트 및 선택적 CSV 로드
  - 필수 컬럼·시트·빈 입력·경로·날짜·수치·무한대 검증
  - 식별자 문자열 및 선행 0 보존
  - 표준 컬럼 변환과 원본 시트·행 번호 계보 추가
  - 상세 금액, 취소·반품·유효 구매 플래그 생성
  - Fashion-MNIST IDX 헤더·라벨 검증과 상품별 고정 이미지 인덱스 매핑
  - 다대일 조인의 키 유일성·행 수·금액 합계 검증
  - `raw_df`, `cleaned_df`, `eda_df` 상태 분리
  - 후속 필수 메서드의 명시적 `NotImplementedError` 인터페이스
- `scripts/run_analysis.py`: 실제 로드 및 초기 프로파일 생성 진입점
- `tests/test_pipeline.py`: 작은 정답 데이터 기반 오류·계약 테스트 6개
- `requirements.txt`, `requirements-dev.txt`: 분석과 노트북 도구 의존성 분리
- `README.md`, `docs/loader_interface.md`: 설치·실행·인터페이스 문서
- `.gitignore`: 가상환경, 캐시, 자격 증명, 편집기 파일 제외
- `outputs/tables/`: 실제 데이터의 `head`, `info`, `describe`, dtype, 결측, 로드 요약
- `notebooks/.gitkeep`, `outputs/figures/.gitkeep`: 후속 단계 디렉터리
- `docs/analysis_decisions.md`: 상태와 조인 정책 추가
- `phases/STATUS.md`: Phase 02 완료로 갱신

## 입력 데이터와 출력 산출물

입력은 Phase 01의 전체 UCI 워크북과 Fashion-MNIST 학습 IDX 파일이다.

### 로더 결과

- 1,067,371행×15열
- 기간: 2009-12-01 07:45:00~2011-12-09 12:50:00
- 표준 상품 키 5,304개, 주문 53,628개, 고객 5,942명
- 이미지 매핑 5,304행, 상품·이미지 인덱스 모두 고유
- 메모리 사용량: `info(memory_usage="deep")` 기준 약 425.1MB
- 전체 상세 금액 합계: 19,287,250.568 GBP. 이는 취소·반품·무효 행을 포함한 로드 보존 검증용 값이며 매출로 해석하지 않는다.

원본 상품 표기는 5,305개였으나 `47503J `의 후행 공백을 제거하면 기존 `47503J`와 같아져 표준 키는 5,304개다. Phase 01 문서의 관련 수치도 원본/표준을 구분하도록 수정했다.

### 추적된 로컬 산출물

- `outputs/tables/data_head.csv`
- `outputs/tables/data_info.txt`
- `outputs/tables/data_describe.csv`
- `outputs/tables/data_dtypes.csv`
- `outputs/tables/missing_values.csv`
- `outputs/tables/product_image_map_head.csv`
- `outputs/tables/load_summary.json`

전체 매핑 `data/interim/product_image_map.csv`는 재현 가능한 생성 데이터이므로 Git 제외 대상이다.

## 실행·검증

검증 환경:

- Python 3.12.0
- NumPy 1.26.4
- Pandas 2.2.3
- openpyxl 3.1.5
- Matplotlib 3.10.0
- Seaborn 0.13.2

Python 3.8에서는 `requirements.txt`의 환경 마커 호환 범위 안에서 설치 가능한 릴리스가 선택되도록 하한과 상한을 기록했다.

실행 명령과 결과:

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m scripts.run_analysis
```

- 단위 테스트 6개 통과
- 필수 컬럼 누락 오류 확인
- 잘못된 날짜가 삭제되지 않고 오류가 되는지 확인
- 중복 조인 키 거부 확인
- 잘못된 입력 경로 오류 확인
- 식별자 선행 0, 행 수, 금액 합계, 상태 분리 확인
- 후속 미구현 메서드가 성공한 척하지 않고 `NotImplementedError`를 발생시키는지 확인
- 실제 1,067,371행 로드와 프로파일 생성 성공

다른 작업 디렉터리 `/private/tmp`에서도 동일한 프로젝트 절대 경로와 검증 Python 절대 경로를 사용해 성공했다. 시스템의 bare `python3`는 위치에 따라 Pandas가 없는 다른 인터프리터를 선택했으므로 README는 가상환경 Python 절대 경로 사용을 안내한다.

## 초기 프로파일 해석

- 고객 ID 결측은 243,007행, 전체의 22.77%다. 거래·상품 EDA에는 남길 수 있지만 고객을 식별할 수 없으므로 RFM에서는 제외해야 한다.
- 상품명 결측은 4,382행, 0.41%다. 상품 코드 그룹의 비결측 최빈값으로 복구할 여지가 있으며 Phase 03에서 실제 대치 가능 범위를 검증한다.
- 유효 구매 후보는 805,549행, 전체의 75.47%다. 나머지를 단순 삭제하지 않고 취소·반품·고객 결측·0 이하 가격 사유별로 추적해야 한다.
- 8개 사업 컬럼 기준 완전 중복은 34,335행, 3.22%다. Phase 03에서 제거 전후 행 수와 금액 차이를 품질 이력에 남긴다.
- 수량 범위는 -80,995~80,995, 단가는 -53,594.36~38,970 GBP, 상세 금액은 -168,469.6~168,469.6 GBP다. 강한 극단값과 음수가 있어 IQR 분석과 취소·반품 분리가 필요하다.

## 결정 및 제약

- `raw_df`는 정제 전 표준화 스냅샷이며 직접 덮어쓰지 않는다.
- 이미지 배열은 아직 메모리에 올리지 않고 `image_index`만 조인한다.
- 기존 이미지 매핑이 있으면 상품 집합·키 유일성·범위·시드를 모두 재검증한다.
- Fashion-MNIST 라벨은 매핑 추적에만 보존하며 거래 테이블이나 상품 카테고리로 조인하지 않는다.
- 현재 출력의 전체 금액과 `describe()`는 품질 확인용이며 유효 매출 결과가 아니다.

## 미해결 항목

- `handle_missing_values()`와 `detect_outliers()`는 Phase 03까지 명시적 미구현이다.
- `calculate_rfm()`은 Phase 05까지 명시적 미구현이다.
- 완전 중복 제거, 상품명 대치, 이상치 처리 전후 사본은 아직 생성하지 않았다.
- 이미지 픽셀 Mean/Std는 Phase 04 범위다.
- 현재 `.venv`는 검증 환경 패키지를 읽는 `--system-site-packages` 방식이다. 독립 배포 환경에서는 일반 가상환경을 만들고 `requirements.txt`를 설치한다.

## 다음 Phase에서 사용할 인터페이스와 주의사항

```python
from src.pipeline import DataAnalyzer

analyzer = DataAnalyzer()
raw = analyzer.load_data()
```

- Phase 03은 `raw_df`를 보존하면서 `cleaned_df`와 필요 시 `eda_df`를 생성한다.
- 상품명 그룹 대치는 그룹 전체 결측의 fallback과 대치 여부 플래그를 남긴다.
- 중복 제거는 8개 표준 사업 컬럼만 사용하고 계보 컬럼을 제거 기준에 넣지 않는다.
- 이상치는 유효 양수 금액과 취소·반품을 섞지 않도록 분석 대상을 명시한다.
- `amount` 원본은 보존하고 RFM Monetary에 EDA용 클리핑 값을 사용하지 않는다.
