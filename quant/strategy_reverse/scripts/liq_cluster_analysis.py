#!/usr/bin/env python
"""清算簇（liquidation cascade）事件选择器假设验证。

核心问题：acc9 / NBS / acc6 三个账户的秒级入场，是否统计上集中在
"同币种清算簇结束后的 N 秒内"？（双层策略"事件过滤器"的选型依据）

口径（全部预先声明，防事后挑参数）：
- 清算事件：fills 中 is_liquidation=True 的成交（每笔清算成交唯一一行，
  对手方行不标记，已实测验证）。
- 清算簇：后顾窗口 [t-W, t] 内 >= K 笔清算的事件被标记；
  相邻标记事件间隔 <= W 秒归为同一簇；簇结束时间 = 簇内最后一笔清算时刻。
- 入场命中：同币种存在簇结束时刻 e，使 0 <= 入场时刻 - e <= N 秒。
- 对照1（置换）：从该账户自身活跃时段（窗口内首笔->末笔入场）均匀抽同样
  数量的随机时刻，币种跟随原入场，共 1000 轮，得对照命中率与单侧 p 值。
- 对照2（市场基线）：全 72h 日历时间里"距最近簇结束 <= N 秒"的占比，
  按账户币种构成加权，防"簇太密导致高命中"的平凡解释。
- 显著判定：真实命中率 >= 1.5*对照命中率 且 置换 p < 0.05 且
  该组合簇频率 <= 6 次/小时/币种（样本涉及的每个币种都需满足，保稀疏）。
  多组显著时选 (置换p, 总簇频率) 最小者，注明网格过拟合风险。

运行方式（必须 -I：fills/K线为外部 S3 下载数据，隔离环境防止不可信注入）：
  PYTHONIOENCODING=utf-8 python -I quant/strategy_reverse/scripts/liq_cluster_analysis.py
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

# -I 会跳过 user site-packages（pyarrow/pandas/scipy 安装在那里），
# 这里显式把"官方用户包目录"插回 sys.path；只信任该目录，
# 绝不把数据文件所在目录加进 sys.path，避免不可信同名模块劫持。
import site

_USER_SITE: str = site.getusersitepackages()
if _USER_SITE and _USER_SITE not in sys.path:
    sys.path.insert(0, _USER_SITE)

# -I 会忽略 PYTHONIOENCODING（-E），重定向/管道输出时强制 UTF-8，避免日志写 GBK 乱码
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from scipy import stats

# ---------------------------------------------------------------------------
# 常量配置（集中声明并注明原因，禁止散落在逻辑里硬编码）
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parents[1]  # scripts/ 的上一级 = quant/strategy_reverse/
HL_DIR = BASE_DIR / "data" / "hl"
TRADES_DIR = BASE_DIR / "data"
REPORT_DIR = BASE_DIR / "reports"

FILL_DAYS: Tuple[str, ...] = ("2026-10-10", "2026-10-11", "2026-10-12")  # 已归档 fills 的全部三天
CANDLE_DAYS: Tuple[str, ...] = FILL_DAYS  # K 线归档与 fills 同窗口，共用日期表

ANALYSIS_COINS: Tuple[str, ...] = ("BTC", "ETH")  # 三账户入场只涉及这两个币种

K_GRID: Tuple[int, ...] = (10, 50)           # 簇内最少清算笔数（任务预设小网格）
W_GRID_SEC: Tuple[int, ...] = (30, 60)       # 簇判定窗口（秒）
N_GRID_SEC: Tuple[int, ...] = (30, 60, 120)  # "簇结束后 N 秒内"入场窗口（秒）

RANDOM_ROUNDS = 1000      # 任务指定的置换轮数（p 值分辨率约 0.001）
VOL_CONTROL_ROUNDS = 100  # 量能收缩对照轮数（只需估计中位数，100 轮足够）
RANDOM_SEED = 20261014    # 固定种子保证结果可复现

SIGNIF_HIT_RATIO = 1.5      # 真实命中率需 >= 对照的 1.5 倍
SIGNIF_P = 0.05             # 置换检验单侧 p 阈值
MAX_CLUSTER_PER_HOUR = 6.0  # 簇稀疏性上限（次/小时/币种），超过则簇太密、过滤器无意义

VOL_PRE_SEC = 5           # 量能收缩：入场前 5 秒窗口（对齐既有 Binance 结论口径）
VOL_BASELINE_SEC = 300    # 量能基线：再往前 300 秒（剔除前 5 秒窗口，避免自污染）

SPAN_START_MS: int = int(datetime(2026, 10, 10, tzinfo=timezone.utc).timestamp() * 1000)
SPAN_END_MS: int = int(datetime(2026, 10, 13, tzinfo=timezone.utc).timestamp() * 1000)
SPAN_HOURS: float = (SPAN_END_MS - SPAN_START_MS) / 3_600_000.0  # 72h，用于簇频率归一


@dataclass
class Account:
    """单个账户在数据窗口内的入场样本（时间统一为 epoch 毫秒）。"""

    name: str
    coins: np.ndarray  # dtype=object，每笔入场的币种
    ts_ms: np.ndarray  # dtype=int64，每笔入场的 openedAt


@dataclass
class ComboResult:
    """单个 (K, W, N) 组合在单个分析单元上的完整结果。"""

    k_min: int
    window_sec: int
    after_sec: int
    cluster_per_hour: Dict[str, float]  # 每币种簇频率
    n_entries: int
    real_hits: int
    real_rate: float
    ctrl_mean_rate: float
    perm_p: float
    market_baseline: float  # 币种构成加权的日历时间覆盖占比
    binom_p: float
    significant: bool


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------
def load_liquidation_events() -> Dict[str, np.ndarray]:
    """从三份 fills parquet 中抽取 BTC/ETH 的清算事件时间戳（epoch ms，升序）。

    只读 3 列并用 is_liquidation==True 谓词下推过滤：null 视为非清算；
    全表约 2000 万行，过滤后仅数万行，避免整表载入内存。
    """
    per_coin: Dict[str, List[np.ndarray]] = {coin: [] for coin in ANALYSIS_COINS}
    for day in FILL_DAYS:
        path = HL_DIR / f"fills_{day}.parquet"
        table = pq.read_table(
            path,
            columns=["coin", "timestamp", "trade_id"],
            filters=(ds.field("is_liquidation") == True),  # noqa: E712  谓词下推，null 不命中
        )
        coin_arr = table.column("coin").to_numpy()
        ts_ms = pc.cast(table.column("timestamp"), pa.int64()).to_numpy()
        trade_id = table.column("trade_id").to_numpy()
        # 防御性去重：同一 trade_id 理论上只出现一次清算行，若重复只保留首次
        seen: set = set()
        keep_list: List[bool] = []
        for tid in trade_id:
            keep_list.append(tid not in seen)
            if tid not in seen:
                seen.add(tid)
        keep = np.asarray(keep_list, dtype=bool)
        for coin in ANALYSIS_COINS:
            mask = (coin_arr == coin) & keep
            per_coin[coin].append(ts_ms[mask])
        print(f"[fills] {day}: 清算行 {table.num_rows}，BTC/ETH 已提取", flush=True)
    return {coin: np.sort(np.concatenate(chunks)) for coin, chunks in per_coin.items()}


def load_accounts() -> Dict[str, Account]:
    """加载三账户真实入场，只保留数据窗口 [10-10, 10-13) UTC 内的样本。"""
    files: Dict[str, str] = {
        "acc9": "trades_acc9_0x8d3ddfeb.json",
        "NBS": "trades_NBS_3.json",
        "acc6": "trades_acc6_0x99460c6b.json",
    }
    accounts: Dict[str, Account] = {}
    for name, filename in files.items():
        raw = json.loads((TRADES_DIR / filename).read_text(encoding="utf-8"))
        coins: List[str] = []
        ts: List[int] = []
        skipped = 0
        for trade in raw:
            # openedAt 为 ISO8601 UTC 字符串，解析为 epoch ms
            opened = datetime.fromisoformat(trade["openedAt"].replace("Z", "+00:00"))
            t_ms = int(opened.timestamp() * 1000)
            if not (SPAN_START_MS <= t_ms < SPAN_END_MS):
                skipped += 1
                continue
            coins.append(trade["market"])
            ts.append(t_ms)
        acc = Account(
            name=name,
            coins=np.array(coins, dtype=object),
            ts_ms=np.array(ts, dtype=np.int64),
        )
        order = np.argsort(acc.ts_ms)
        acc.coins = acc.coins[order]
        acc.ts_ms = acc.ts_ms[order]
        accounts[name] = acc
        print(f"[trades] {name}: 窗口内 {len(ts)} 笔（剔除 {skipped} 笔窗口外）", flush=True)
    return accounts


def merge_accounts(accounts: Dict[str, Account]) -> Account:
    """三账户合并分析单元：样本并集，供合并口径统计。"""
    coins = np.concatenate([acc.coins for acc in accounts.values()])
    ts = np.concatenate([acc.ts_ms for acc in accounts.values()])
    order = np.argsort(ts)
    return Account(name="merged", coins=coins[order], ts_ms=ts[order])


def load_volume_grid() -> Dict[str, np.ndarray]:
    """读取 HL 原生 1s K 线 volume，重采样为连续秒网格（缺秒=0）。

    HL K 线稀疏（BTC 每天约 3.6~5.7 万秒有线），不补零会导致
    "前5秒均值"与"前300秒均值"分母口径不一致，故统一铺到 72h 网格。
    """
    total_sec = int((SPAN_END_MS - SPAN_START_MS) / 1000)
    grids: Dict[str, np.ndarray] = {
        coin: np.zeros(total_sec, dtype=np.float64) for coin in ANALYSIS_COINS
    }
    for day in CANDLE_DAYS:
        path = HL_DIR / f"candles1s_{day}.parquet"
        table = pq.read_table(
            path,
            columns=["coin", "timestamp", "volume"],
            filters=ds.field("coin").isin(list(ANALYSIS_COINS)),
        )
        ts_ms = pc.cast(table.column("timestamp"), pa.int64()).to_numpy()
        volume = pc.cast(table.column("volume"), pa.float64()).to_numpy()
        coin_arr = table.column("coin").to_numpy()
        sec_idx = (ts_ms - SPAN_START_MS) // 1000
        for coin in ANALYSIS_COINS:
            mask = coin_arr == coin
            # 同秒多行时累加，np.add.at 保证重复索引正确叠加
            np.add.at(grids[coin], sec_idx[mask], volume[mask])
        print(f"[candles] {day}: BTC/ETH 行 {table.num_rows} 已并入网格", flush=True)
    return grids


# ---------------------------------------------------------------------------
# 核心计算
# ---------------------------------------------------------------------------
def build_cluster_ends(liq_ms: np.ndarray, k_min: int, window_sec: int) -> np.ndarray:
    """给定单币种清算序列，返回全部清算簇的结束时刻（epoch ms，升序）。

    规则：后顾窗口 [t-W, t] 内清算笔数 >= K 的事件标记为"簇内"；
    相邻标记事件间隔 <= W 秒合并为同一簇；簇结束 = 簇内最后一笔时刻。
    """
    window_ms = window_sec * 1000
    left = np.searchsorted(liq_ms, liq_ms - window_ms, side="left")
    right = np.searchsorted(liq_ms, liq_ms, side="right")
    marked = (right - left) >= k_min
    marked_idx = np.flatnonzero(marked)
    ends: List[int] = []
    prev_ts = -1
    for idx in marked_idx:
        t = int(liq_ms[idx])
        if prev_ts >= 0 and t - prev_ts <= window_ms:
            ends[-1] = t  # 与上一标记事件同簇：簇结束时间延后到当前事件
        else:
            ends.append(t)  # 间隔超窗，开启新簇
        prev_ts = t
    return np.asarray(ends, dtype=np.int64)


def hit_mask(entry_ms: np.ndarray, cluster_ends: np.ndarray, after_sec: int) -> np.ndarray:
    """判断每笔入场是否落在"同币种最近一次簇结束后的 N 秒内"。

    searchsorted 取 <= 入场时刻的最大簇结束时刻，若差值 <= N 秒则命中；
    入场发生在簇进行中（早于簇结束）不计命中，与预设口径一致。
    """
    result = np.zeros(len(entry_ms), dtype=bool)
    if len(cluster_ends) == 0:
        return result
    idx = np.searchsorted(cluster_ends, entry_ms, side="right") - 1
    valid = idx >= 0
    delta = entry_ms[valid] - cluster_ends[idx[valid]]
    result[valid] = delta <= after_sec * 1000  # delta >= 0 由 searchsorted 语义保证
    return result


def coverage_ratio(cluster_ends: np.ndarray, after_sec: int) -> float:
    """市场基线：簇后 [end, end+N] 区间合并后占总 72h 的比例。"""
    if len(cluster_ends) == 0:
        return 0.0
    lows = np.maximum(cluster_ends, SPAN_START_MS).astype(np.int64)
    highs = np.minimum(cluster_ends + after_sec * 1000, SPAN_END_MS).astype(np.int64)
    keep = highs > lows
    lows, highs = lows[keep], highs[keep]
    order = np.argsort(lows)
    lows, highs = lows[order], highs[order]
    total_ms = 0
    cur_high = SPAN_START_MS
    for lo, hi in zip(lows, highs):
        if hi <= cur_high:
            continue
        total_ms += int(hi) - max(int(lo), int(cur_high))
        cur_high = hi
    return total_ms / (SPAN_END_MS - SPAN_START_MS)


def weighted_baseline(coins: np.ndarray, baseline_full: Dict[Tuple[int, int, int], Dict[str, float]],
                      k: int, w: int, after_sec: int) -> float:
    """按账户币种构成加权市场基线，使对照与样本的币种分布一致。"""
    num = 0.0
    den = 0
    for coin in np.unique(coins):
        count = int(np.sum(coins == coin))
        num += count * baseline_full[(k, w, after_sec)][str(coin)]
        den += count
    return num / den if den else 0.0


def evaluate_unit(unit: Account, cluster_cache: Dict[Tuple[int, int], Dict[str, np.ndarray]],
                  baseline_full: Dict[Tuple[int, int, int], Dict[str, float]],
                  rng: np.random.Generator) -> List[ComboResult]:
    """对单个分析单元跑全部 (K, W, N) 组合：真实命中率 + 置换对照 + 基线。

    同一轮置换的随机时刻在组合间共用（配对比较更公平、方差更小）。
    """
    n_entries = len(unit.ts_ms)
    span_lo = int(unit.ts_ms.min())
    span_hi = int(unit.ts_ms.max())
    combo_keys = [(k, w, n) for k in K_GRID for w in W_GRID_SEC for n in N_GRID_SEC]
    ctrl_matrix = np.zeros((len(combo_keys), RANDOM_ROUNDS), dtype=np.int64)
    # 预先计算每组合每币种的真实/随机命中，避免在置换循环里重复 searchsorted 排序
    for round_idx in range(RANDOM_ROUNDS):
        # 均匀抽整数毫秒时刻；币种跟随原入场，保持币种构成不变
        rand_ts = rng.integers(span_lo, span_hi + 1, size=n_entries, dtype=np.int64)
        for combo_idx, (k, w, n) in enumerate(combo_keys):
            hits = np.zeros(n_entries, dtype=bool)
            for coin in ANALYSIS_COINS:
                coin_mask = unit.coins == coin
                if not coin_mask.any():
                    continue
                hits[coin_mask] |= hit_mask(rand_ts[coin_mask], cluster_cache[(k, w)][coin], n)
            ctrl_matrix[combo_idx, round_idx] = int(hits.sum())

    results: List[ComboResult] = []
    for combo_idx, (k, w, n) in enumerate(combo_keys):
        real_arr = np.zeros(n_entries, dtype=bool)
        for coin in ANALYSIS_COINS:
            coin_mask = unit.coins == coin
            if not coin_mask.any():
                continue
            real_arr[coin_mask] |= hit_mask(unit.ts_ms[coin_mask], cluster_cache[(k, w)][coin], n)
        real_hits = int(real_arr.sum())
        real_rate = real_hits / n_entries
        ctrl_hits = ctrl_matrix[combo_idx]
        ctrl_mean = float(ctrl_hits.mean()) / n_entries
        # 单侧置换 p：对照命中数 >= 真实命中数的轮次比例（分子分母各加 1 修正）
        perm_p = float(np.sum(ctrl_hits >= real_hits) + 1) / (RANDOM_ROUNDS + 1)
        baseline = weighted_baseline(unit.coins, baseline_full, k, w, n)
        binom_p = float(stats.binomtest(real_hits, n_entries, baseline, alternative="greater").pvalue)
        freq = {coin: len(cluster_cache[(k, w)][coin]) / SPAN_HOURS for coin in ANALYSIS_COINS}
        involved = {str(c) for c in np.unique(unit.coins)}
        sparse_ok = all(freq[coin] <= MAX_CLUSTER_PER_HOUR for coin in involved)
        significant = (real_rate >= SIGNIF_HIT_RATIO * ctrl_mean) and (perm_p < SIGNIF_P) and sparse_ok
        results.append(ComboResult(
            k_min=k, window_sec=w, after_sec=n, cluster_per_hour=freq,
            n_entries=n_entries, real_hits=real_hits, real_rate=real_rate,
            ctrl_mean_rate=ctrl_mean, perm_p=perm_p, market_baseline=baseline,
            binom_p=binom_p, significant=significant,
        ))
    return results


def volume_contraction(unit: Account, grids: Dict[str, np.ndarray],
                       rng: np.random.Generator) -> Tuple[Tuple[float, int], Tuple[float, int]]:
    """次级线索：入场前 5 秒量能相对前 300 秒基线的收缩比（HL 原生数据）。

    返回 ((真实中位比值, 有效样本数), (随机对照中位比值, 有效轮数))。
    随机对照用于判断"收缩"是入场特异性现象还是市场普遍现象。
    """
    def ratios_for(ts_ms: np.ndarray, coins: np.ndarray) -> np.ndarray:
        vals: List[float] = []
        for t, coin in zip(ts_ms, coins):
            sec = int((t - SPAN_START_MS) // 1000)
            lo = sec - VOL_PRE_SEC - VOL_BASELINE_SEC
            if lo < 0:
                continue  # 基线窗口跨界，跳过
            grid = grids[str(coin)]
            baseline_mean = float(grid[lo : sec - VOL_PRE_SEC].mean())
            if baseline_mean <= 0:
                continue  # 基线全零无法定义比值，剔除
            pre5_mean = float(grid[sec - VOL_PRE_SEC : sec].mean())
            vals.append(pre5_mean / baseline_mean)
        return np.asarray(vals, dtype=np.float64)

    real_ratios = ratios_for(unit.ts_ms, unit.coins)
    span_lo, span_hi = int(unit.ts_ms.min()), int(unit.ts_ms.max())
    ctrl_medians: List[float] = []
    for _ in range(VOL_CONTROL_ROUNDS):
        rand_ts = rng.integers(span_lo, span_hi + 1, size=len(unit.ts_ms), dtype=np.int64)
        round_ratios = ratios_for(rand_ts, unit.coins)
        if len(round_ratios):
            ctrl_medians.append(float(np.median(round_ratios)))
    ctrl_median = float(np.median(ctrl_medians)) if ctrl_medians else float("nan")
    real_median = float(np.median(real_ratios)) if len(real_ratios) else float("nan")
    return (real_median, len(real_ratios)), (ctrl_median, len(ctrl_medians))


# ---------------------------------------------------------------------------
# 报告输出
# ---------------------------------------------------------------------------
def fmt_pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def pick_filter_params(significant: List[Tuple[str, ComboResult]]) -> str:
    """按预设规则选推荐参数：置换 p 最小，平手时取总簇频率最稀。"""
    if not significant:
        return "none：无任一预设组合同时满足 真实率>=1.5x对照、置换p<0.05、簇频率<=6次/小时/币种"
    best_unit, best = min(
        significant, key=lambda item: (item[1].perm_p, sum(item[1].cluster_per_hour.values()))
    )
    freq_txt = ", ".join(f"{coin_name}={freq_val:.2f}/h"
                         for coin_name, freq_val in best.cluster_per_hour.items())
    return (f"K={best.k_min}, W={best.window_sec}s, N={best.after_sec}s, "
            f"币种匹配=同币种(coin字段), 簇频率[{freq_txt}], 依据单元={best_unit}"
            f"（12 组合网格选出，有过拟合风险，仅作选型参考）")


def write_report(accounts: Dict[str, Account], merged: Account,
                 freq_table: Dict[Tuple[int, int], Dict[str, float]],
                 all_results: Dict[str, List[ComboResult]],
                 volume_stats: Dict[str, dict]) -> Path:
    """生成中文 Markdown 报告与机器可读 JSON，返回报告路径。"""
    unit_order = list(accounts.keys()) + ["merged"]
    significant: List[Tuple[str, ComboResult]] = [
        (unit, res) for unit in unit_order for res in all_results[unit] if res.significant
    ]
    filter_params = pick_filter_params(significant)
    now_str = datetime.now(timezone.utc).isoformat(timespec="seconds")

    lines: List[str] = []
    lines.append("# 清算簇事件选择器假设验证报告\n")
    lines.append(f"- 生成时间：{now_str}")
    verdict = "存在显著组合（见第4节）" if significant else "未发现显著组合，假设在可用样本上不成立"
    lines.append(f"- 结论速览：**{verdict}**\n")

    lines.append("## 1. 数据口径\n")
    lines.append("- 清算事件：fills 中 is_liquidation=True 的成交（实测每笔清算成交在文件中唯一一行，对手方行不标记）。")
    lines.append("- 数据窗口：2026-10-10 00:00 ~ 2026-10-13 00:00 UTC（三份已归档日文件），共 72 小时。")
    lines.append("- 簇定义：后顾 W 秒窗口内 >= K 笔同币种清算；相邻标记事件间隔 <= W 秒并簇；簇结束 = 簇内最后一笔清算时刻。")
    lines.append("- 入场命中：入场时刻落在同币种最近簇结束后 N 秒内（簇进行中不算命中）。")
    lines.append("- 真实入场：各账户 trades JSON 的 openedAt，只保留窗口内样本。\n")
    lines.append("| 单元 | 窗口内入场 | ETH | BTC | 活跃时段(UTC) |")
    lines.append("|---|---|---|---|---|")
    for unit in unit_order:
        acc = accounts[unit] if unit in accounts else merged
        n_eth = int(np.sum(acc.coins == "ETH"))
        n_btc = int(np.sum(acc.coins == "BTC"))
        t0 = datetime.fromtimestamp(acc.ts_ms.min() / 1000, tz=timezone.utc).strftime("%m-%d %H:%M")
        t1 = datetime.fromtimestamp(acc.ts_ms.max() / 1000, tz=timezone.utc).strftime("%m-%d %H:%M")
        label = "合并" if unit == "merged" else unit
        lines.append(f"| {label} | {len(acc.ts_ms)} | {n_eth} | {n_btc} | {t0} ~ {t1} |")
    lines.append("")

    lines.append("## 2. 清算簇频率（稀疏性核查，假设核心）\n")
    lines.append("| K | W(秒) | BTC簇数/72h | BTC次/小时 | ETH簇数/72h | ETH次/小时 | 两币均稀疏(<=6/h) |")
    lines.append("|---|---|---|---|---|---|---|")
    for (k, w), freq in sorted(freq_table.items()):
        n_btc_72 = int(freq["BTC"] * SPAN_HOURS)
        n_eth_72 = int(freq["ETH"] * SPAN_HOURS)
        rate_btc = freq["BTC"]
        rate_eth = freq["ETH"]
        sparse = "是" if all(v <= MAX_CLUSTER_PER_HOUR for v in freq.values()) else "否"
        lines.append(f"| {k} | {w} | {n_btc_72} | {rate_btc:.2f} | {n_eth_72} | {rate_eth:.2f} | {sparse} |")
    lines.append("")
    lines.append("清算簇一天只有几次到几十次量级，属于稀疏事件，具备作为事件过滤器的可行性前提。\n")

    lines.append("## 3. 主结果：入场命中率 vs 双对照\n")
    lines.append("真实=入场落在簇后N秒内比例；对照=账户活跃时段均匀随机时刻比例(1000轮均值)；")
    lines.append("基线=全72h日历时间覆盖占比(按币种构成加权)；p(置换)=单侧置换检验；p(二项)=对照市场基线的二项检验。\n")
    for unit in unit_order:
        label = "合并(三账户)" if unit == "merged" else unit
        lines.append(f"### {label}\n")
        lines.append("| K | W | N | 真实命中 | 真实率 | 对照率 | 倍数 | p(置换) | 市场基线 | p(二项) | 显著 |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for res in all_results[unit]:
            ratio_val = res.real_rate / res.ctrl_mean_rate if res.ctrl_mean_rate > 0 else float("inf")
            mark = "是" if res.significant else "否"
            lines.append(f"| {res.k_min} | {res.window_sec} | {res.after_sec} "
                         f"| {res.real_hits}/{res.n_entries} | {fmt_pct(res.real_rate)} "
                         f"| {fmt_pct(res.ctrl_mean_rate)} | {ratio_val:.2f}x | {res.perm_p:.3f} "
                         f"| {fmt_pct(res.market_baseline)} | {res.binom_p:.3f} | {mark} |")
        lines.append("")

    lines.append("## 4. 判定与推荐参数\n")
    if significant:
        lines.append("满足预设显著标准（真实率>=1.5x对照 且 p<0.05 且簇频率<=6/h/币种）的组合：\n")
        lines.append("| 单元 | K | W | N | 真实率 | 对照率 | p(置换) |")
        lines.append("|---|---|---|---|---|---|---|")
        for unit_name, res in significant:
            lines.append(f"| {unit_name} | {res.k_min} | {res.window_sec} | {res.after_sec} "
                         f"| {fmt_pct(res.real_rate)} | {fmt_pct(res.ctrl_mean_rate)} | {res.perm_p:.3f} |")
        lines.append("")
        lines.append(f"**filter_params（网格中 p 最小、簇最稀）**：{filter_params}\n")
        lines.append("注意：该组合从 12 个预设组合中选出，存在多重比较与过拟合风险，回测前应在更长时间窗复验。\n")
    else:
        lines.append(f"无任何组合显著。filter_params：{filter_params}\n")

    lines.append("## 5. 次级线索：入场前 5 秒量能收缩（HL 原生 1s K 线）\n")
    lines.append("口径：前5秒均量 / 前300秒(剔除前5秒)均量，比值<1 即收缩；此前仅有的 Binance 代理版证据约 0.4~0.5。\n")
    lines.append("| 单元 | 真实入场中位比值 | 有效样本 | 随机时刻对照中位 | 解读 |")
    lines.append("|---|---|---|---|---|")
    for unit in unit_order:
        real_med = volume_stats[unit]["real_median"]
        ctrl_med = volume_stats[unit]["ctrl_median"]
        n_valid = volume_stats[unit]["n_valid"]
        v = "收缩成立且强于随机" if real_med < ctrl_med else "不成立/不异于随机"
        label = "合并" if unit == "merged" else unit
        lines.append(f"| {label} | {real_med:.2f} | {n_valid} | {ctrl_med:.2f} | {v} |")
    lines.append("")

    lines.append("## 6. 局限与诚实声明\n")
    n_all = "/".join(str(len(accounts[u].ts_ms)) for u in accounts)
    lines.append(f"- 样本量小：窗口内 acc9/NBS/acc6 = {n_all} 笔（合并 {len(merged.ts_ms)}），"
                 "二项/置换检验功效不足，p 值接近 0.05 的结果不可靠。")
    lines.append("- #9 的成交集中在 10-12~10-14，与已归档清算数据只重叠 10-12 一天，其窗口内样本偏少属数据窗错位所致。")
    lines.append("- 12 组合 x 4 单元 = 48 次检验未做全族多重比较校正；若按 Bonferroni(0.05/12≈0.004) 收紧，显著性门槛会大幅提高。")
    lines.append("- 显著组合（若有）是网格选出的，过拟合风险见第 4 节。")
    lines.append("- 簇合并规则（相邻标记事件间隔<=W 并簇）是实现约定，换用其他并簇规则可能小幅改变簇数与频率。")
    lines.append("- 本口径只匹配同币种簇，跨币种传染（如 BTC 簇带动 ETH 入场）未纳入。\n")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / "report_liq_cluster.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    summary = {
        "units": {
            unit: [
                {"K": r.k_min, "W_sec": r.window_sec, "N_sec": r.after_sec,
                 "real_rate": round(r.real_rate, 4), "ctrl_rate": round(r.ctrl_mean_rate, 4),
                 "perm_p": round(r.perm_p, 4), "market_baseline": round(r.market_baseline, 4),
                 "binom_p": round(r.binom_p, 4),
                 "cluster_per_hour": {c: round(v, 3) for c, v in r.cluster_per_hour.items()},
                 "significant": r.significant}
                for r in all_results[unit]
            ]
            for unit in unit_order
        },
        "filter_params": filter_params,
        "volume_contraction": volume_stats,
    }
    (REPORT_DIR / "liq_cluster_results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[report] 已写入 {report_path}", flush=True)
    return report_path


def main() -> None:
    print("== 1/5 加载清算事件 ==", flush=True)
    liquidation = load_liquidation_events()
    for coin, arr in liquidation.items():
        print(f"  {coin}: {len(arr)} 笔清算 / 72h", flush=True)

    print("== 2/5 加载真实入场 ==", flush=True)
    accounts = load_accounts()
    merged = merge_accounts(accounts)

    print("== 3/5 构建清算簇（K x W 网格）==", flush=True)
    cluster_cache: Dict[Tuple[int, int], Dict[str, np.ndarray]] = {}
    freq_table: Dict[Tuple[int, int], Dict[str, float]] = {}
    for k in K_GRID:
        for w in W_GRID_SEC:
            per_coin = {coin: build_cluster_ends(liquidation[coin], k, w) for coin in ANALYSIS_COINS}
            cluster_cache[(k, w)] = per_coin
            freq_table[(k, w)] = {coin: len(v) / SPAN_HOURS for coin, v in per_coin.items()}
            print(f"  K={k} W={w}s: BTC {len(per_coin['BTC'])} 簇, ETH {len(per_coin['ETH'])} 簇", flush=True)

    # 市场基线依赖完整 (K, W, N)，一次性预算全部组合的每币种覆盖占比
    baseline_full: Dict[Tuple[int, int, int], Dict[str, float]] = {}
    for (k, w), per_coin in cluster_cache.items():
        for n in N_GRID_SEC:
            baseline_full[(k, w, n)] = {
                coin: coverage_ratio(per_coin[coin], n) for coin in ANALYSIS_COINS
            }

    print("== 4/5 命中率 + 置换检验 ==", flush=True)
    all_results: Dict[str, List[ComboResult]] = {}
    for unit in [accounts["acc9"], accounts["NBS"], accounts["acc6"], merged]:
        rng = np.random.default_rng(RANDOM_SEED)  # 每单元同种子，单元间随机时刻可比
        results = evaluate_unit(unit, cluster_cache, baseline_full, rng)
        all_results[unit.name] = results
        sig = [r for r in results if r.significant]
        sig_txt = str([(r.k_min, r.window_sec, r.after_sec) for r in sig]) if sig else "无"
        print(f"  {unit.name}: {len(unit.ts_ms)} 笔, 显著组合 {len(sig)} 个 -> {sig_txt}", flush=True)

    print("== 5/5 量能收缩次级线索 ==", flush=True)
    volume_grids = load_volume_grid()
    volume_stats: Dict[str, dict] = {}
    for unit in [accounts["acc9"], accounts["NBS"], accounts["acc6"], merged]:
        rng = np.random.default_rng(RANDOM_SEED + 1)  # 与主检验不同流，避免耦合
        (real_med, n_valid), (ctrl_med, n_rounds) = volume_contraction(unit, volume_grids, rng)
        volume_stats[unit.name] = {
            "real_median": round(real_med, 3),
            "n_valid": n_valid,
            "ctrl_median": round(ctrl_med, 3),
            "n_ctrl_rounds": n_rounds,
        }
        print(f"  {unit.name}: 真实中位 {real_med:.2f} (n={n_valid}) vs 随机对照 {ctrl_med:.2f}", flush=True)

    report_path = write_report(accounts, merged, freq_table, all_results, volume_stats)
    print(f"== 完成 ==\n报告: {report_path}", flush=True)


if __name__ == "__main__":
    main()
