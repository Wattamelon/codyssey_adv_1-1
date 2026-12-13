# Phase별 구현 가이드

이 디렉토리는 `../1-1.pdf`의 이커머스 데이터 분석 미션을 실제로 구현하기 위한 작업 지시서다. 개념 설명은 `../미션_개념정리.md`를 참고한다. 현재 생성된 것은 구현 계획이며, 데이터 확보나 프로그램 구현이 완료되었다는 뜻은 아니다.

## 사용 방법

아래 문장을 Codex에 전달한다. 경로는 저장소 루트인 `Codyssey` 기준이다.

```text
advanced/1-1/phases/phase_01_data_contract.md를 읽고 해당 Phase를 수행해줘.
```

Phase 01을 완료한 뒤 파일 번호 순서대로 요청한다. 각 파일은 먼저 이 README와 이전 단계의 인수인계 기록을 읽도록 되어 있다. 이후 대화에서도 동일한 방식으로 이어서 진행할 수 있다.

```text
advanced/1-1/phases/phase_02_project_and_loader.md를 읽고 해당 Phase를 수행해줘.
```

구현 루트는 `advanced/1-1/`이다. 이 문서에서 `src/pipeline.py`라고 하면 `advanced/1-1/src/pipeline.py`를 뜻한다. 셸 실행 시 작업 디렉토리를 먼저 확인한다. 상위 `Codyssey`의 다른 프로젝트는 작업 범위가 아니다.

## 진행 순서와 산출물

| 단계 | 작업 파일 | 핵심 산출물 | 선행 단계 |
|---|---|---|---|
| 01 | [데이터 선정과 분석 기준](phase_01_data_contract.md) | 데이터 출처·사전·분석 기준 확정 | 없음 |
| 02 | [환경과 로더](phase_02_project_and_loader.md) | 프로젝트 구조, `DataAnalyzer.load_data()` | 01 |
| 03 | [결측치와 이상치](phase_03_data_quality.md) | 그룹 대치, 직접 구현한 IQR, 처리 이력 | 02 |
| 04 | [멀티모달 피처](phase_04_multimodal_features.md) | 이미지 평균·표준편차, 텍스트·날짜 피처 | 03 |
| 05 | [RFM과 세분화](phase_05_rfm_segmentation.md) | 고객별 RFM·점수·세그먼트·요약 | 04 |
| 06 | [통계와 시각화](phase_06_statistics_visualization.md) | 기술통계, 상관분석, 필수 차트 6종 | 05 |
| 07 | [리포트와 인사이트](phase_07_report_and_readme.md) | 실행 가능한 노트북, README | 06 |
| 08 | [통합 검증과 제출 준비](phase_08_final_validation.md) | 재실행 검증, 요구사항 대응표 | 07 |
| 09 | [선택 보너스](phase_09_optional_bonus.md) | 고급 이미지 피처·코호트·Plotly 중 선택 | 08 |

## 모든 Phase에 적용하는 실행 규칙

1. 이 README, 지정된 Phase 문서, `STATUS.md`, 해당하는 이전 단계의 `docs/handoffs/phase_XX.md`를 읽는다. 현재 파일과 구현 상태를 점검하고, 이미 완료된 작업을 덮어쓰거나 중복 구현하지 않는다.
2. 선행 단계가 미완료라면 기존 코드로 충족 가능한지 확인한다. 필수 데이터나 결정이 없어서 작업할 수 없으면 막힌 항목을 구체적으로 기록하고 필요한 입력을 요청한다. 완료하지 않은 선행 단계를 완료로 간주하지 않는다.
3. 지정된 Phase 범위 안에서 구현·검증한다. 연결을 위한 작은 수정은 가능하지만 다음 단계 전체를 자동으로 수행하지 않는다. 중요한 설계 변경은 `docs/analysis_decisions.md`에 이유와 영향을 남긴다.
4. 원본 데이터는 보존한다. 처리 전·후 데이터의 관계를 추적하고 식별자 기준으로 연결한다. 원본 행 순서만 믿고 이미지나 피처를 붙이지 않는다.
5. 실제 데이터에서 계산하지 않은 수치나 예시 값을 분석 결과로 쓰지 않는다. 합성 데이터는 테스트용임을 명시하고 실제 결과와 분리한다. 데이터 확보 실패를 임의 생성한 거래·이미지로 숨기지 않는다.
6. 검증은 위험에 맞게 수행한다. 산술·집계·배열 정렬처럼 틀리기 쉬운 로직은 작은 정답 예제로 검증하고, 실제 데이터로도 실행한다. 외부 계정, 유료 데이터, 인증이 필요한 작업은 사용자 입력 없이 해결했다고 기록하지 않는다.
7. 작업 후 `docs/handoffs/phase_XX.md`를 작성하고 `phases/STATUS.md`를 갱신한다. 인수인계에는 변경 파일, 실행 명령·결과, 주요 결정, 실제 산출물 경로, 미해결 항목, 다음 단계 주의사항을 담는다.
8. 완료 기준과 검증을 충족했을 때만 상태를 `완료`로 바꾼다. 실행하지 못한 검증은 이유와 함께 `미검증`으로 남긴다. 마지막 응답에는 완료 내용, 검증 결과, 남은 문제를 간단히 보고한다.

## 공통 미션 제약

- Python 3.8 이상. 실제 지원할 Python 버전과 호환되는 패키지 버전을 확인하고 기록한다.
- 분석·처리는 NumPy, Pandas, Matplotlib, Seaborn 및 Python 표준 라이브러리를 사용한다.
- OpenCV, Pillow의 직접 처리 API, Scikit-learn, NLTK, 자동 EDA 라이브러리는 사용하지 않는다. 이미지 입력은 미션이 허용한 `imread()` 범위로 제한하고 계산은 NumPy로 직접 구현한다. 이미지 로더의 내부 의존성과 직접 처리 API 사용은 구분해 환경에 기록한다.
- Plotly는 선택 보너스인 인터랙티브 시각화에만 사용한다.
- Jupyter/IPython, nbformat, nbconvert 등은 노트북 작성·실행을 위한 개발 도구로 구분한다. 이들로 분석 계산을 대체하지 않는다.
- 최종 데이터는 최소 1,000행·8컬럼과 지정된 최소 3종 자료형 조건을 충족해야 한다. 별도의 필수 작업인 상품명 피처와 실제 이미지 배열 피처도 빠짐없이 수행한다.
- `DataAnalyzer`에 `load_data()`, `handle_missing_values()`, `detect_outliers()`, `calculate_rfm()`가 있어야 한다. 임계값·컬럼명·전략은 필요한 인자로 받는다.
- 모든 주요 해석에는 실제 수치 근거 1개 이상과 시사점 1문장 이상을 쓴다.
- 최종 제출물은 `src/pipeline.py`, `notebooks/analysis_report.ipynb`, `README.md`를 포함한 GitHub 저장소 URL이다. 원격 저장소 생성·push·공개 전환은 이 문서만으로 실행하지 않는다.

## 권장 파일 구조

```text
advanced/1-1/
├─ 1-1.pdf
├─ 미션_개념정리.md
├─ phases/                     # 작업 지시서와 진행 현황
├─ docs/
│  ├─ data_sources.md
│  ├─ data_dictionary.md
│  ├─ analysis_decisions.md
│  ├─ validation_report.md
│  └─ handoffs/
├─ config/analysis.json        # 경로, 컬럼 대응, 분석 정책
├─ data/
│  ├─ raw/
│  └─ processed/
├─ src/
│  ├─ __init__.py
│  ├─ pipeline.py
│  └─ visualization.py
├─ scripts/run_analysis.py
├─ tests/
├─ outputs/
│  ├─ tables/
│  └─ figures/
├─ notebooks/analysis_report.ipynb
├─ requirements.txt
├─ requirements-dev.txt
├─ .gitignore
└─ README.md
```

각 Phase에서 필요한 파일만 만든다. 데이터가 이미 여러 테이블로 나뉘어 있으면 그 구조를 존중한다. 다만 표준 분석 단위와 조인 키는 명확히 정의한다.

## 단계 간 공통 데이터 계약

- 거래 표준 키: `customer_id`, `order_date`, `amount`. 가능하면 `order_id`, `product_id`, `price`, `quantity`, `category`, `product_name`을 유지한다.
- 이미지: `product_id` 등 안정적인 키로 상품과 연결한다. 파일/배열 출처, 크기, 채널 수, 픽셀 범위, 누락 정책을 기록한다.
- 로더 결과: 주문 또는 주문 상세 단위 DataFrame. 중복 컬럼, 조인 후 행 증식과 주문 단위 금액의 반복 합산을 방지한다.
- 원본/정제 거래와 EDA용 이상치 처리 사본을 구분한다. RFM의 Monetary는 합의한 유효 거래 금액을 사용하며 EDA를 위한 금액 치환을 무심코 적용하지 않는다.
- 출력 표는 컬럼 정의와 집계 기준을 함께 남긴다. 노트북·README는 동일한 파이프라인과 설정에서 나온 결과를 사용한다.
- 구체적인 메서드 시그니처와 내부 속성은 Phase 02에서 확정하고 인수인계한다. 후속 단계에서는 기존 인터페이스를 재사용한다.

## 요구사항 담당 단계

| 미션 요구사항 | 구현 단계 | 최종 확인 |
|---|---|---|
| 데이터 크기·유형·출처, 거래 키 | 01, 02 | 08 |
| OOP와 필수 메서드, 파라미터화 | 02, 03, 05 | 08 |
| 그룹별 결측치 대치·직접 IQR | 03 | 08 |
| 이미지 Mean/Std 벡터화·상품명 피처 | 04 | 08 |
| RFM 점수·실제 고객 4개 이상 그룹 | 05 | 08 |
| 기술통계·상관계수 2쌍·차트 6종 | 06 | 08 |
| `head/info/describe`와 단계별 해석 | 02, 07 | 08 |
| 인사이트 3개와 근거·실행·검증 | 07 | 08 |
| 실행 가능한 노트북·실행법 | 07 | 08 |
| 선택 보너스 | 09 | 09 완료 후 08 재검증 |
