# Phase 08 통합 검증 보고서

검증일: 2026-12-15 (Asia/Seoul)

## 결론

필수 미션은 로컬에서 모두 구현·재실행·검증됐다. 원본 데이터에서 CLI 전체 실행, Phase 8 전용 새 Jupyter 커널의 노트북 전체 실행, 24개 단위 테스트가 성공했다. 필수 범위의 미구현 메서드나 미검증 항목은 없다.

GitHub 원격 저장소 생성·commit·push·공개 URL 제출은 수행하지 않았다. 현재 결과는 **로컬 구현 완료** 상태이며 **원격 제출 완료** 상태는 아니다.

## 검증 환경

| 항목 | 실제 버전·상태 |
|---|---|
| Python | 3.12.0 |
| NumPy | 1.26.4 |
| Pandas | 2.2.3 |
| Matplotlib | 3.10.0 |
| Seaborn | 0.13.2 |
| openpyxl | 3.1.5 |
| IPython / ipykernel | 8.32.0 / 6.29.5 |
| nbconvert 실행기 | 7.16.4 |
| 의존성 검사 | `pip check`: No broken requirements found |

`requirements.txt`는 분석 패키지, `requirements-dev.txt`는 Jupyter·nbformat·nbconvert를 분리해 기록한다. 실제 노트북 실행은 프로젝트 `.venv` Python을 Phase 8 전용 커널로 등록하고 nbconvert 실행기로 구동했다.

## 전체 재실행 명령과 결과

### CLI

```bash
.venv/bin/python -m scripts.run_analysis
```

결과:

- 원본 1,067,371행 × 로더 15컬럼 로드
- 정제 1,033,036행, 상품명 4,382건 대치, 중복 34,335행 제거
- 유효 구매 779,425행 중 IQR 이상치 63,562행
- 이미지 상품 피처 5,304행과 전체 피처 거래 1,033,036행 생성
- RFM 고객 5,878명, 비어 있지 않은 세그먼트 6개
- 차트 6개와 월별 25개월 생성
- 월별 금액 £17,374,804.268 대사 성공

### 새 커널 노트북

```bash
JUPYTER_PATH=/private/tmp/codyssey-phase8-jupyter/share/jupyter \
  jupyter nbconvert --to notebook --execute \
  notebooks/analysis_report.ipynb --inplace \
  --ExecutePreprocessor.kernel_name=codyssey_phase8 \
  --ExecutePreprocessor.timeout=600
```

결과:

- nbformat 스키마 유효
- 코드 셀 8개 실행 번호 1~8
- 오류 출력 0개
- PNG 출력 6개 포함
- 마지막 행·고객·금액·세그먼트·차트 assertion 통과
- 저장된 노트북 크기 약 0.88MB

### 테스트

```bash
.venv/bin/python -m unittest discover -s tests -v
```

24개 테스트가 모두 통과했다. 그룹 대치, 전체 결측 그룹 fallback, 중복·원본 보존, IQR 경계·IQR=0·결측, 이미지 축·범위·키 정렬, 조인 무결성, 손계산 RFM, 기준일 경계, 동점 점수, 세그먼트 포괄성, 통계·상관, 무거래 월 보정, 차트 6종과 figure 종료를 포함한다.

## 요구사항 대응표

| 요구사항 | 충족 위치 | 실행 근거 | 결과 | 남은 문제 |
|---|---|---|---|---|
| 데이터 1,000행·8컬럼 이상과 3종 이상 자료형 | `src/pipeline.py`, `data_dtypes.csv` | 1,067,371행, 원본 8컬럼; string·int64·float64·datetime·boolean 확인 | 충족 | 없음 |
| 데이터 출처·라이선스·기간·키 | `docs/data_sources.md`, `README.md` | UCI CC BY 4.0, Fashion-MNIST MIT, 체크섬 일치 | 충족 | 없음 |
| 원본 무결성·보존 | `config/analysis.json`, `.gitignore` | Excel SHA-256 `bcbe73…e980`, 이미지 `3aede3…8a84`, 라벨 `a04f17…0845`; 원본 경로 ignore | 충족 | 없음 |
| OOP 필수 메서드와 인자화 | `src/pipeline.py` | `load_data`, `handle_missing_values`, `detect_outliers`, `calculate_rfm` 시그니처 검사 | 충족 | 없음 |
| 그룹별 결측 대치 | `handle_missing_values()`, 테스트 | 상품명 4,382건 대치 후 결측 0; 전체 결측 그룹 fallback 테스트 | 충족 | 없음 |
| 직접 계산한 IQR과 원금액 보존 | `detect_outliers()`, `treat_outliers()` | Q1 £4.95, Q3 £19.80, 상한 £42.075, 63,562행; 원래 `amount` 불변 테스트 | 충족 | 없음 |
| 상품명 텍스트 피처 | `create_text_date_features()` | 길이·단어 수, 결측·공백 정책 테스트; 실제 결측 0 | 충족 | 없음 |
| 실제 이미지 배열 Mean/Std 벡터화 | `calculate_image_statistics()` | 실제 `(60000,28,28)` `uint8`, 0~255; `mean/std(axis=...)`; 이미지 단위 for/while 0개 | 충족 | 실제 상품 사진은 아님(승인된 기술 검증 제약) |
| 상품 이미지 안전한 키 연결 | `build_image_feature_table()`, `merge_many_to_one()` | 상품·인덱스 각 5,304개 고유, 커버리지 100%, 행·금액 보존 | 충족 | 없음 |
| RFM 정의·기준일·원금액 | `calculate_rfm()`, `rfm_report_phase05.json` | 기준일 2011-12-10, 고유 주문 36,969건, 고객 5,878명, Monetary £17,374,804.268 | 충족 | 없음 |
| 동점 안전 점수와 실제 4그룹 이상 | `_quantile_scores()`, `_assign_rfm_segments()` | 동점 보존 테스트, 실제 6개 비어 있지 않은 세그먼트 | 충족 | 없음 |
| 주요 기술통계 | `descriptive_statistics.csv` | 거래·RFM 6개 변수, 평균·중앙값·표본 표준편차·사분위·최솟값·최댓값 | 충족 | 없음 |
| 상관계수 두 쌍 이상 | `correlation_pairs.csv` | RFM 3쌍, 각 유효 관측 5,878개, Pearson·Spearman 상태 `ok` | 충족 | 인과관계로 해석하지 않음 |
| 필수 차트 6종 | `src/visualization.py`, `outputs/figures/` | PNG 6개 생성·디코딩, Phase 06 육안 검수, 노트북에 6개 포함 | 충족 | 없음 |
| 월별 금액과 중간 무거래 월 | `calculate_monthly_sales()`, `monthly_sales.csv` | 25개월, 중간 0매출 월 0개, 경계 부분 월 2개, 합계 대사 | 충족 | 없음 |
| 실행형 노트북 | `notebooks/analysis_report.ipynb` | 새 커널 전체 실행, `head/info/describe`, 단계별 해석, 오류 0 | 충족 | 없음 |
| 인사이트 3개와 검증 계획 | `README.md`, 노트북 | 각 3개에 근거·대상·실행·기대 효과·검증·추가 데이터/반증 포함 | 충족 | 없음 |
| 금지 라이브러리 미사용 | Python·노트북 AST import 검사 | cv2·Pillow·scikit-learn·NLTK·Plotly import 0개 | 충족 | Jupyter는 실행 도구로만 사용 |
| 재현 명령·상대 링크 | `README.md`, requirements | 로컬 링크 21개 존재, 개인 절대 경로·placeholder 없음 | 충족 | 외부 URL의 네트워크 재검사는 수행하지 않음 |
| Git 대용량·자격 증명 제외 | `.gitignore`, Git 상태 검사 | `data/raw`, `data/processed`, `.venv` ignore; pem/key/env 파일 없음 | 충족 | 변경사항은 아직 commit/push되지 않음 |

## 집계 대사

| 집계 | 행·고객 | 금액 |
|---|---:|---:|
| 정제 후 유효 구매 상세 행 | 779,425행 | £17,374,804.268 |
| 고객별 RFM Monetary 합계 | 5,878명 | £17,374,804.268 |
| 세그먼트 total_revenue 합계 | 6그룹 | £17,374,804.268 |
| 월별 sales 합계 | 25개월 | £17,374,804.268 |

전체 정제 거래의 `amount` 합계 £18,855,533.698은 취소·반품·무효 구매를 포함한 조인 무결성 확인값이라 위 유효 구매 합계와 의도적으로 다르다. 고객 ID가 없지만 그 외 양수 구매 조건을 만족하는 228,488행, £3,101,456.18도 고객별 RFM에는 귀속하지 않는다.

## 재현성과 저장소 점검

- 재실행 전후 `rfm_customers.csv` SHA-256: `7f14fb…6390`
- 재실행 전후 `segment_summary.csv`: `67daaf…aef`
- 재실행 전후 `monthly_sales.csv`: `4b9faa…8d25`
- 히스토그램·월별 라인차트 PNG 해시도 재실행 전후 동일했다.
- 생성 출력은 명시적으로 덮어쓰는 재생성 방식이며 원본 파일을 수정하거나 삭제하지 않는다.
- 현재 Git 작업 트리에는 구현 파일이 미커밋 상태로 존재한다. 원본·처리 대용량 데이터와 로컬 환경은 ignore 상태다.

검증 중 보조 assertion 명령 두 건이 보고서 JSON 키명(`row_count` 대신 실제 `rows`)과 소스 문자열의 선택 인자 존재를 잘못 가정해 1회씩 실패했다. 실제 스키마에 맞게 검사식을 수정한 뒤 동일 조건이 통과했으며 프로젝트 CLI·노트북·테스트 실패는 아니었다.

## 남은 제출 작업

필수 로컬 구현에는 남은 문제가 없다. GitHub URL 제출이 필요하면 다음은 별도 사용자 승인 범위다.

1. 변경 파일 검토와 commit
2. 원격 저장소 연결 또는 생성
3. push와 공개 범위 확인
4. 실제 GitHub URL을 README와 제출란에 기록
