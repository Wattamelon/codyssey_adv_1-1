# Phase 06 인수인계

## 상태

완료

## 구현한 작업과 변경 파일

- `src/visualization.py`: 기술통계, 안전한 상관계수, 누락 월 보정 집계와 필수 차트 6종의 재사용 함수를 구현했다.
- `scripts/run_analysis.py`: Phase 06 표·그림·검증 보고서가 전체 실행에서 재생성되도록 확장했다.
- `tests/test_pipeline.py`: 알려진 통계·상관값, 상수 변수, 무거래 월, 월 합계, 6개 파일과 figure 종료를 검증했다.
- `docs/statistical_findings.md`: 실제 수치와 관측·시사점·해석 한계를 기록했다.
- README, 분석 결정과 진행 상태를 Phase 06 기준으로 갱신했다.

## 입력 데이터와 출력 산출물

- 입력 거래: 유효 상세 행 779,425개, 합계 17,374,804.268 GBP.
- 입력 고객: RFM 고객 5,878명.
- 표: `descriptive_statistics.csv`, `correlation_pairs.csv`, `correlation_matrix.csv`, `monthly_sales.csv`, `visualization_report_phase06.json`.
- 그림: `outputs/figures/01_histogram.png`부터 `06_monthly_sales.png`까지 필수 여섯 유형.

## 실행·검증

```bash
.venv/bin/python -m scripts.run_analysis
.venv/bin/python -m unittest discover -s tests -v
```

- 24개 단위 테스트가 모두 통과했다.
- 기술통계 6개 변수와 RFM 상관 3쌍을 실제 데이터로 계산했다.
- 25개월 합계 17,374,804.268 GBP가 유효 거래 합계와 일치하고 중간 누락 월은 없다.
- 박스플롯은 Phase 03과 같은 779,425행, 상한 £42.075, 치환 63,562행을 사용한다.
- 필수 그림 6개를 실제로 열어 제목·축·범례·레이블, 잘림, 빈 차트 여부를 확인했다.
- 모든 저장 함수가 figure를 닫으며 반복 실행 후 열린 figure가 없음을 테스트했다.

## 결정 및 제약

- 기술통계 표준편차는 `ddof=1`이다.
- 상관은 Pearson과 Spearman을 함께 제시하며 인과로 해석하지 않는다.
- 오른쪽 꼬리가 큰 Monetary와 산점도는 변환 또는 로그 축을 명시적으로 표시한다.
- 박스플롯의 개별 이상점은 렌더링하지 않지만 경계와 건수를 차트와 보고서에 남긴다.
- 첫·마지막 월은 부분 월로 표시한다. 영문 차트 레이블과 DejaVu Sans로 환경별 한글 폰트 깨짐을 피한다.

## 미해결 항목

- 없음.

## 다음 Phase에서 사용할 인터페이스와 주의사항

- Phase 07 노트북과 README는 `scripts.run_analysis` 및 `src.visualization` 함수를 재사용하고 계산을 복사하지 않는다.
- 해석 문안은 `docs/statistical_findings.md`의 수치와 한계를 유지한다.
- 월별 차트에서 부분 월 2009-12·2011-12를 완전한 월과 직접 비교하지 않는다.
