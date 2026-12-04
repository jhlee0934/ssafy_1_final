# 군집·업종 분산 비교 실험(S4-2, JMC-49) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 종목 수가 같은 포트폴리오를 무작위·업종 분산·군집 분산으로 만들어 이후 한 달의 위험을 비교하고, 그 표로 시장마다 서비스 묶음 기준(지금 군집 / 바꾼 군집 / 업종)을 정한다.

**Architecture:** `model/cluster_eval/export.py`(Spark)가 silver에서 시장별 종가·거래대금·지수·업종 패널을 한 번 뽑아 `out/`에 둔다. `analyze.py`(numpy·scipy, Spark 없음)가 매월 첫 지수 날짜마다 설정별로 군집을 다시 만들고(`pipelines/spark/cluster.py`의 `partial_corr`·`cluster_labels`·`cohesion`·`adjusted_rand`를 그대로 쓴다), 같은 후보 풀에서 세 방식 포트폴리오를 뽑아 다음 달 실현 변동성·최대 낙폭·급락일 수익률을 잰다. 결론은 `model/cluster_eval/RESULT.md`와 명세서 3.5에 남기고, 군집 설정을 바꾸기로 하면 `cluster.py`에 옮긴다.

**Tech Stack:** PySpark 3.5.4(패널 추출만), numpy, scipy, pandas, pytest

**Spec:** `docs/spec.md` 3.5(군집 1~5·7·8번), `docs/superpowers/plans/2026-12-04-stage4-cards.md`(S4-2, 약속 1), 노션 JMC-49 '대략 계획'과 세션 로그 "미국 대형주가 군집 밖: 대상 축소와 동일가중 회귀"

## Global Constraints

- 군집 규칙은 명세서 3.5의 1~5번을 따른다: 창 252거래일(수익률 252개), 대상은 보통주(`is_etf = false`) 중 수익률 200개 이상, 유의수준 5%·자유도 `n − 3`, `d = √(2(1 − ρ))`, Ward, 국내 25·미국 30개, 응집도 0.1 미만 군집은 버리고 그 종목은 업종 대체 묶음.
- 지수: 국내 `macro_daily`의 `kospi`, 미국 `price_daily`의 `SPY`(거래량 > 0인 날). 창과 보유 기간은 지수 날짜로 센다.
- 수익률은 바로 앞 지수 날짜와 그날 둘 다 거래(`volume > 0`, `close > 0`)가 있을 때만 둔다(3.5의 1번).
- 업종은 `silver/instrument`의 지금 `sector`(두 시장 15개, 미국 보통주 409종목은 비어 있음)다. 과거 시점에도 같은 업종을 쓴다.
- 유니버스는 현재 상장 종목뿐이다(생존 편향, `CLAUDE.md`). 결과 해석에 적는다.
- 실험 코드는 `model/cluster_eval/`, 중간 산출물은 `model/cluster_eval/out/`(커밋 안 함, `.gitignore`의 `model/*/out/`). 커밋하는 것은 스크립트, 테스트, `RESULT.md`.
- 서비스 문구가 아니어도 매수·매도 판정 표현을 쓰지 않는다. 결과는 위험 수치만 비교한다.
- `dc` = `docker compose -f infra/docker-compose.yml --env-file .env`, Git Bash에서는 앞에 `MSYS_NO_PATHCONV=1`.

## 내가 정한 것 (명세서 3.5의 7번이 정하지 않은 자리)

1. **시점**: 2018-01부터 매월 첫 지수 날짜 `t`에 군집을 만든다(서비스가 매월 다시 나누므로). 창은 `t`까지, 보유는 `t` 다음 날부터 다음 시점 `t'`까지(약 21거래일). 창 504 실험이 들어가도록 모든 설정을 2018-01부터 시작해 같은 달끼리 비교한다. 마지막 시점은 보유 기간이 끝나는 달까지(2026-11 → 12-01).
2. **후보 풀**(세 방식 공통): 시점마다 창 252 대상(3.5의 1번) 중 창 평균 거래대금 상위 50%이면서 업종이 있는 종목. 50%는 큐레이션 후보 조건(거래대금 백분위 50 이상)과 맞춘 것이고, 사용자가 실제로 담는 종목에 가깝다. 업종 없는 종목을 빼야 (b)와 같은 풀이 된다.
3. **포트폴리오**: 동일가중 `N = 10`(보조로 5), 방식마다 300개, 시점마다 시드 고정(`seed = 시점 순번 × 1000 + N`). (a) 풀에서 무작위 N개. (b) 업종 N개를 고르고 업종마다 1종목. (c) **서비스 묶음**(남은 군집이면 군집, 아니면 업종 대체 묶음) N개를 고르고 묶음마다 1종목. (a)·(b)는 설정과 무관해 시점마다 한 번만 만든다.
4. **보유 수익률**: 종가를 앞 값으로 채운 뒤 단순수익률(거래정지 동안 0, 재개일에 몰아서 반영). 매일 동일가중으로 맞춘다고 본다.
5. **지표**: 실현 변동성 = 보유 기간 일별 수익률 표준편차(ddof=1) × √252. 최대 낙폭 = 보유 기간 누적 가치의 고점 대비 최대 하락(양수). 급락일 수익률 = 지수 일별 로그수익률이 2018-01 이후 그 시장 5% 분위 이하인 날의 포트폴리오 수익률 평균(그런 날이 없는 달은 비움).
6. **위기 구간**: 보유 기간 지수 수익률이 그 시장 전체 보유 기간 중 하위 10%인 달. 2020-03 보유 기간은 따로 한 줄 더 낸다.
7. **판정**(시장마다): 달마다 방식별 평균을 내고 `d_t = (c) − (b)`. 설정이 '업종보다 낫다' = 변동성 `d_t` 평균이 음수이고 한쪽 t 검정 p < 0.05, **그리고** 위기 구간의 변동성·최대 낙폭 `d_t` 평균이 0 이하. 낫다고 나온 설정이 여럿이면 변동성 감소가 가장 큰 것, 차이가 0.1%p 안이면 `index_all`(지금 서비스)을 남긴다. 낫다고 나온 설정이 없으면 그 시장은 업종 묶음(`sector@1`)으로 바꾸고 별도 카드로 넘긴다.
8. **설정**(군집만 바뀐다):
   - `index_all`: 지금 서비스(지수 회귀, 대상 전체).
   - `ew_top1000`: 대상 중 창 평균 거래대금 상위 1,000종목, 대상의 날짜별 평균 수익률(동일가중 시장)에 회귀(JMC-48 실험 D).
   - `ew_top50`: 상위 50%, 동일가중 시장(경계 비교).
   - 보조: 주 실행에서 가장 나은 설정에 창 504(최소 수익률 400), 군집 수 1.6배(국내 40·미국 48)를 하나씩 바꾼 것.
9. **안정성**: 설정마다 이웃한 시점의 ARI(3.5의 8번과 같은 계산, 남은 군집 종목 중 공통 종목)를 평균 낸다. 판정에는 쓰지 않고 표에만 둔다.

## Review Focus

1. **군집 수보다 업종이 적은 풀 / 묶음이 N개보다 적은 시점**(초기 2018년, 업종 15개): 뽑기가 조용히 같은 묶음을 두 번 쓰지 않고 그 시점을 건너뛰며 건너뛴 수를 남긴다 → Task 2 `test_sample_distinct_raises_when_too_few_groups`, Task 4 `test_run_month_skips_short_groups`.
2. **보유 기간 중 거래정지된 종목**: NaN이 포트폴리오 수익률을 NaN으로 만들지 않는다 → Task 2 `test_holding_metrics_suspended_stock_is_flat`.
3. **창 안에 수익률이 빈 날이 있는 종목**: 잔차 회귀가 빈 날을 0으로 두고 계수는 있는 날로만 맞춘다(3.5의 2번) → Task 2 `test_residualize_matches_ols_on_present_days`.
4. **급락일이 없는 달**: 급락일 수익률이 0이 아니라 비어서 평균에서 빠진다 → Task 2 `test_holding_metrics_no_crash_day_is_nan`.
5. **응집도로 모든 군집이 버려진 설정·시점**: 실험이 실패하지 않고 그 달 (c)가 전부 업종 대체 묶음이 된다(서비스는 실패시키지만 실험은 비교를 이어 간다) → Task 3 `test_service_groups_all_fallback`.

---

### Task 1: 패널 추출 `export.py`

**Files:**
- Create: `model/cluster_eval/export.py`

**Interfaces:**
- Consumes: `cluster.index_close(macro, prices, market)`, `common.SILVER`, `common.get_spark`
- Produces: `out/panel_{market}.npz` — `dates`(지수 날짜 `datetime64[D]`, 오름차순), `symbols`(보통주, `str`), `close`·`value`(`float32`, 지수 날짜 × 종목, 거래 없는 날 NaN), `index_close`(`float64`), 그리고 `out/meta_{market}.csv`(`symbol, name, sector`). Task 2~4가 이 파일만 읽는다.

- [ ] **Step 1: `export.py` 작성**

`main()`: `--market`(없으면 두 시장). silver `price_daily`에서 `volume > 0 & close > 0`인 보통주 행만, 지수 날짜(`index_close`의 `date`)와 내부 조인해 `(date, symbol, close, value)`를 `toPandas()` → `pivot`. 지수 날짜에 없는 일봉 날짜는 버린다(국내는 지수가 하루 늦은 날). 실행 예는 모듈 docstring에 `model/branch_corr/analyze.py`처럼 적는다. 드라이버 메모리 부족을 피하려고 `spark-submit --conf spark.driver.memory=4g`로 부른다.

- [ ] **Step 2: 돌려서 확인**

Run: `dc --profile batch exec -w /opt/project/model/cluster_eval airflow-scheduler spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g export.py`
Expected: 시장마다 `export market=kr dates=… symbols=… first=2016-… last=2026-12-0…` 한 줄. 국내 종목 약 2,500, 미국 약 5,500, `dates`는 2,600개 안팎.

- [ ] **Step 3: 커밋** — `feat(model): 군집 비교 실험용 시장 패널 추출 추가`

---

### Task 2: 창·잔차·포트폴리오·지표 (순수 함수)

**Files:**
- Create: `model/cluster_eval/analyze.py`
- Test: `model/cluster_eval/test_analyze.py`

**Interfaces:**
- Produces (모두 `analyze.py`):
  - `formation_points(dates: np.ndarray, start: str, window: int) -> list[int]` — `start` 이후 매월 첫 지수 날짜의 위치. 앞에 `window`개 수익률이 없는 위치는 뺀다.
  - `log_returns(close: np.ndarray) -> np.ndarray` — `log(close[t]/close[t-1])`, 둘 중 하나라도 NaN이면 NaN. 첫 행은 NaN.
  - `window_mask(lr: np.ndarray, t: int, window: int, min_ret: int) -> np.ndarray[bool]` — `lr[t-window+1 : t+1]`에서 수익률이 `min_ret`개 이상인 종목.
  - `residualize(R: np.ndarray, m: np.ndarray) -> np.ndarray` — `R`은 종목 × 날짜(NaN 있음), `m`은 날짜. 종목마다 있는 날로 `R = α + βm` OLS, 잔차, 빈 날은 0.
  - `sample(groups: np.ndarray, n: int, draws: int, rng, distinct: bool) -> np.ndarray` — 풀 안 위치 `(draws, n)`. `distinct`면 서로 다른 묶음 `n`개를 고르고 묶음마다 1종목, 묶음이 `n`개보다 적으면 `ValueError`.
  - `holding_metrics(close_hold: np.ndarray, ports: np.ndarray, crash: np.ndarray) -> dict[str, np.ndarray]` — `close_hold`는 시점 `t`부터 `t'`까지(행 `H+1`) × 풀 종목. 반환 키 `vol`, `mdd`, `crash_ret`(각 길이 `draws`).
  - `crash_days(index_lr: np.ndarray, start_pos: int, q: float = 0.05) -> np.ndarray[bool]`

- [ ] **Step 1: 실패하는 테스트**

```python
def test_formation_points_first_index_date_of_month(): ...
    # 날짜 2017-12-28, 12-29, 2018-01-02, 01-03, 02-01 / window=2 → [2, 4]
def test_log_returns_nan_when_either_day_missing(): ...
    # close [[1],[nan],[2]] → 둘째·셋째 행 모두 NaN(사이가 빈 수익률은 두지 않는다)
def test_residualize_matches_ols_on_present_days():
    # 한 종목: 있는 날로 np.polyfit(m, r, 1) 잔차와 같고 NaN 자리는 0
def test_sample_distinct_uses_each_group_once():
    # groups ['a','a','b','c'], n=3, draws=50 → 모든 행의 묶음이 서로 다르다
def test_sample_distinct_raises_when_too_few_groups():
    # groups ['a','b'], n=3 → ValueError
def test_holding_metrics_suspended_stock_is_flat():
    # 종가 [[10,10],[nan,11],[10,12.1]], ports [[0,1]] → 수익률 [ (0+0.1)/2, (0+0.1)/2 ], NaN 없음
def test_holding_metrics_mdd_and_vol():
    # 한 종목 [100, 110, 99] → mdd 0.1, vol = std([0.1, -0.1], ddof=1)·√252
def test_holding_metrics_no_crash_day_is_nan(): ...
```

- [ ] **Step 2: 실패 확인** — Run: `dc exec -w /opt/project/model/cluster_eval airflow-scheduler pytest -q test_analyze.py` → `ModuleNotFoundError`/`AttributeError`

- [ ] **Step 3: 구현** — `analyze.py` 맨 위에서 `model/branch_corr/analyze.py`처럼 `pipelines/spark`를 `sys.path`에 넣는다(Task 3이 `cluster`를 쓴다). 위 시그니처대로, 내가 정한 것 4·5번 정의를 따른다. 보유 수익률은 `close_hold`를 앞 값으로 채운 뒤(`pandas.DataFrame.ffill`) `[1:]/[:-1] − 1`, 남은 NaN(보유 첫날 전부터 값이 없는 경우)은 0.

- [ ] **Step 4: 통과 확인** — 같은 명령 → `8 passed`

- [ ] **Step 5: 커밋** — `feat(model): 군집 비교 실험의 창·잔차·포트폴리오 지표 함수 추가`

---

### Task 3: 설정별 서비스 묶음

**Files:**
- Modify: `pipelines/spark/cluster.py:122-133` (`cluster_labels`에 `n` 인자)
- Modify: `pipelines/spark/tests/test_cluster.py`
- Modify: `model/cluster_eval/analyze.py`, `model/cluster_eval/test_analyze.py`

**Interfaces:**
- Consumes: Task 2의 `log_returns`, `window_mask`, `residualize`; `cluster.partial_corr`, `cluster.cohesion`, `cluster.MIN_COHESION`, `cluster.N_CLUSTERS`
- Produces:
  - `cluster.cluster_labels(resid, k, n=WINDOW)` — `partial_corr(resid, n)`로 넘긴다. 기본값이 그대로라 서비스 동작은 바뀌지 않는다.
  - `CONFIGS: dict[str, dict]` — 키 `index_all`, `ew_top1000`, `ew_top50`. 값 `{"market": "index"|"ew", "top": None|int|float, "window": 252, "k_scale": 1.0}`. `top`이 1보다 작으면 비율.
  - `variant(name: str, window: int | None, k_scale: float | None) -> tuple[str, dict]` — 보조 실행 이름 `"{name}-w{window}-k{k_scale}"`.
  - `cluster_groups(lr, value, index_lr, t, cfg, market) -> dict[int, int]` — 종목 위치 → 남은 군집 라벨. 대상은 `window_mask(…, cfg.window, round(200 * cfg.window / 252))`, `top`이면 창 평균 거래대금 상위로 줄인다. `market == "ew"`면 시장 수익률은 대상 `R`의 날짜별 `nanmean`. 군집 수 `round(N_CLUSTERS[market] × k_scale)`.
  - `service_groups(pool: np.ndarray, kept: dict[int, int], sector: np.ndarray) -> np.ndarray[str]` — 풀 종목마다 `"c{라벨}"` 또는 `"s:{업종}"`.

- [ ] **Step 1: 실패하는 테스트**

```python
# pipelines/spark/tests/test_cluster.py
def test_cluster_labels_passes_n_to_partial_corr(monkeypatch):
    # partial_corr를 감싼 스파이로 바꿔 cluster_labels(r, 2, n=30)이 n=30을 넘기는지, n을 빼면 252인지 본다
# model/cluster_eval/test_analyze.py
def test_service_groups_cluster_else_sector():
    # pool [0,1,2], kept {0: 3}, sector ['반도체','금융','금융'] → ['c3', 's:금융', 's:금융']
def test_service_groups_all_fallback():
    # kept {} → 전부 's:…'
def test_cluster_groups_top_limits_targets():
    # 종목 6개(상관 0.6인 한 블록) 중 top=3, k=1 → 결과 키가 거래대금 상위 3종목 위치와 같다
```

- [ ] **Step 2: 실패 확인** — Spark 테스트는 `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest -q tests/test_cluster.py`, 실험 테스트는 Task 2와 같은 명령

- [ ] **Step 3: 구현** — 위 시그니처대로. `cluster_groups`는 `cluster.cluster_labels(E, k, n=cfg["window"])`와 `cluster.cohesion(E, labels)`를 쓰고 `MIN_COHESION` 이상인 라벨만 남긴다. 남는 군집이 없어도 빈 dict를 돌려준다(서비스의 `assign`과 달리 실패하지 않는다. 비교를 이어 가려고).

- [ ] **Step 4: 통과 확인** — Spark 테스트 전체 `169 passed`, 실험 테스트 `11 passed`

- [ ] **Step 5: 한 시점 시간 재기** — `python -c`로 2026-12-01 시점 `cluster_groups`를 `index_all`로 두 시장 돌려 걸린 시간과 남은 군집 수를 본다. Expected: 국내 24, 미국 28(서비스 실행과 같은 수, Task 1 패널이 서비스 입력과 같다는 확인). 미국 한 번이 30초를 넘으면 Task 4의 실행을 시장·설정별로 나눠 백그라운드로 돌린다.

- [ ] **Step 6: 커밋** — `feat(model): 군집 비교 실험의 설정별 서비스 묶음 추가` (`cluster_labels`의 `n` 인자 포함)

---

### Task 4: 실행 루프와 요약

**Files:**
- Modify: `model/cluster_eval/analyze.py`, `model/cluster_eval/test_analyze.py`

**Interfaces:**
- Consumes: Task 2·3 전부, `cluster.adjusted_rand`
- Produces:
  - `run_month(panel, i, t, t_next, groups_by_cfg, n, draws) -> list[dict]` — 행마다 `month, method("random"|"sector"|설정 이름), n, vol, mdd, crash_ret, n_groups`(포트폴리오 300개 평균). 묶음이 `n`개보다 적은 방식은 행 대신 `skipped=True` 한 행.
  - `summarize(months: pd.DataFrame, crisis: set[str]) -> pd.DataFrame` — 설정마다 `vol_diff, p_value, share_better, crisis_vol_diff, crisis_mdd_diff, crash_diff, covid_vol_diff, ari_mean, coverage, adopt`. `p_value`는 `scipy.stats.ttest_1samp(d, 0, alternative="less")`.
  - CLI: `python analyze.py --market kr --configs index_all ew_top1000 ew_top50 [--n 10] [--draws 300] [--window 504 --k-scale 1.6 --base ew_top1000] [--reuse]`. 군집 결과는 `out/groups_{market}_{설정}.json`(시점 → {종목: 라벨})에 쌓아 `--reuse`면 다시 계산하지 않는다. 출력 `out/months_{market}.csv`(설정을 더하면 행을 덧붙이고 같은 설정은 덮는다), `out/summary_{market}.csv`, 마지막 시점의 대형주 묶음 `out/mega_{market}.json`(국내 `005930, 000660, 005380, 035420, 035720, 207940`, 미국 `NVDA, AAPL, MSFT, AMZN, GOOGL, META, TSLA, AVGO`).

- [ ] **Step 1: 실패하는 테스트**

```python
def test_run_month_skips_short_groups():
    # 업종 2개뿐인 작은 패널, n=3 → sector 행이 skipped=True, random 행은 값이 있다
def test_summarize_adopts_only_significant_and_crisis_safe():
    # 20달 d_t = −0.01(위기 달 2개는 +0.02) → adopt False / 위기 달도 −0.01 → adopt True
def test_random_and_sector_same_across_configs():
    # 같은 시드로 두 설정을 돌리면 random·sector 행 값이 같다
```

- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: 통과 확인** (`14 passed`). 판정은 내가 정한 것 7번 그대로.

- [ ] **Step 5: 주 실행** (백그라운드, 시장마다)

Run: `dc exec -w /opt/project/model/cluster_eval airflow-scheduler python analyze.py --market kr --configs index_all ew_top1000 ew_top50` (미국도 같게)
Expected: `out/summary_{kr,us}.csv`에 세 설정 행, 시점 수는 2018-01~2026-11의 107개 안팎, `skipped`는 0이거나 초기 몇 달. 끝난 뒤 `--n 5 --reuse`로 한 번 더.

- [ ] **Step 6: 보조 실행** — 시장마다 주 실행에서 `vol_diff`가 가장 작은 설정을 `--base`로 `--window 504`, `--k-scale 1.6` 각각 한 번.

- [ ] **Step 7: 커밋** — `feat(model): 군집 비교 실험 실행과 판정 요약 추가`

---

### Task 5: 결과 정리와 명세서 반영

**Files:**
- Create: `model/cluster_eval/RESULT.md`
- Modify: `docs/spec.md` 3.5의 4·7번(결과 수치와 결론), 필요하면 1·2번
- Modify: `docs/superpowers/plans/2026-12-04-stage4-cards.md`(S4-2 행의 브랜치 이름이 이미 `feature/model-cluster-eval`인지 확인만)

- [ ] **Step 1: `RESULT.md`** — `model/branch_corr/RESULT.md` 구성을 따른다: 결론(시장마다 채택 설정 또는 업종 전환), 방법(내가 정한 것 1~9 요약, 생존 편향), 주 표(시장 × 설정: 변동성·최대 낙폭·급락일 수익률 (a)(b)(c), `vol_diff`, p, 위기·2020-03, 군집 안 비율, ARI), 보조 표(창·군집 수), N=5 확인, 대형주 묶음(삼성전자·SK하이닉스가 같은 군집인지, 미국 대형주), 실행 명령.
- [ ] **Step 2: 명세서** — 3.5의 7번 끝에 결과 한두 문장과 `model/cluster_eval/RESULT.md` 경로. 설정을 바꾸면 1·2·4번의 값과 근거를 고친다(Task 6에서 코드와 함께).
- [ ] **Step 3: 커밋** — `docs(model): 군집·업종 비교 실험 결과 정리` (`docs` 타입, 영역 `model`)

---

### Task 6: (조건부) 채택 설정을 `cluster.py`에 옮기기

판정이 `index_all`이면 이 Task는 건너뛰고 진행 메모에 남긴다. 업종(`sector@1`) 전환이면 이 Task 대신 후속 카드를 만든다(`notion-task-new` 백로그). 아래는 `ew_top1000`·`ew_top50`이 채택됐을 때다.

**Files:**
- Modify: `pipelines/spark/cluster.py`, `pipelines/spark/tests/test_cluster.py`, `docs/spec.md` 3.5의 1·2번

**Interfaces:**
- Produces:
  - `TOP = {"kr": …, "us": …}` 상수(채택한 경계, 근거 주석에 `RESULT.md`).
  - `top_targets(returns: DataFrame, value: DataFrame, top) -> DataFrame` — `stock_returns` 결과를 창 평균 거래대금 상위로 줄인다.
  - `market_returns(index, dates)`와 `ew_returns(returns)` — 둘 다 `(date, rm)`. `residuals(returns, rm)`은 `rm` DataFrame을 받도록 바꾼다(지수 종가 대신).
  - `gold/cluster_eval`의 `method`는 `cluster@2`로 올린다(`METHOD` 상수). `batch_cluster.method`도 같이 바뀐다(Django는 `method`를 그대로 보여 주기만 한다 — `backend/risk/groups.py`에서 확인).

- [ ] **Step 1: 실패하는 테스트** — `test_top_targets_keeps_highest_value`, `test_ew_returns_is_daily_mean`, 기존 `residuals` 테스트를 `rm` 입력으로 고친 것
- [ ] **Step 2~4: 실패 확인 → 구현 → Spark 테스트 전체 통과**
- [ ] **Step 5: 실데이터** — `cluster.py` → `cluster_candidates.py` → `load_service_db.py --table cluster`(JMC-48 계획서 Task 7과 같은 명령). Expected: 로그의 군집 수·`members`가 `analyze.py`의 2026-12-01 결과와 같다.
- [ ] **Step 6: 커밋** — `feat(model): 군집 대상을 거래대금 상위로 줄이고 동일가중 시장에 회귀하도록 수정`

---

## 범위 밖

- 업종 묶음(`sector@1`)으로 바꾸는 배치 코드(판정이 그렇게 나오면 후속 카드).
- 종목 단위 응집도(GOOGL·GOOG처럼 버려진 덩어리 안 묶음 살리기), 폐쇄형 펀드·BDC 제외 — JMC-48 후속에 그대로 둔다.
- 연결 방식 비교(average·complete): 2026-12-01에 이미 기각했다(명세서 3.5의 4번).
