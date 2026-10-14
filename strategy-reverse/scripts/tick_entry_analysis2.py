# 秒级规律补充检验：修正第一版的三个预设缺陷。
# 注：条件化对照功能已被更严谨的 hl_native_analysis.py（分位数分层）覆盖，
# 本文件的对照列输出 nan 是已知问题，放量/节奏检验仍有效。
# 1) 条件化对照：对照组只在「与真实入场同振幅档位」的秒里抽，测选点而非测时段
# 2) 成交量脉冲：入场前秒级放量倍数（放量后反向假说，acc9 报告的 41%@振幅p75）
# 3) 节奏规律：开枪时刻的秒位分布、相邻入场间隔分布（程序化指纹）
# 4) 两所联动度：HL 1m 收益 vs Binance 1m 收益相关性（诚实性检查，代理可用性）
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ACCOUNTS: dict[str, str] = {
    "NBS(#3)": "trades_NBS_3.json",
    "acc6": "trades_acc6_0x99460c6b.json",
    "acc7": "trades_acc7_0x169d0806.json",
    "acc9": "trades_acc9_0x8d3ddfeb.json",
}
AMP_BUCKETS: list[tuple[float, float]] = [(0.0, 0.5), (0.5, 1.5), (1.5, 4.0), (4.0, 1e9)]  # 60s振幅档位(bps)，按真实分布P10/P50/P90切
VOL_BASELINE_SEC = 60
RNG_SEED = 42


def load_bars(coin: str) -> pd.DataFrame:
    df = pd.read_csv(DATA_DIR / f"binance_1s_{coin}.csv", usecols=["open_time_ms", "high", "low", "close", "volume"])
    df = df.rename(columns={"open_time_ms": "t"}).set_index("t")
    df.index = (df.index // 1000).astype(np.int64)
    return df


def amp_60s_bps(bars: pd.DataFrame, i: int) -> float:
    """第 i 秒往前 60 秒的振幅（bps），供条件分层。"""
    close = bars["close"].to_numpy()
    if i < 60:
        return float("nan")
    seg = close[i - 59 : i + 1]
    return float((seg.max() - seg.min()) / seg.mean() * 10000)


def vol_spike(bars: pd.DataFrame, i: int) -> float:
    """入场前 5 秒成交量 / 前 60 秒均量（放量倍数）。"""
    vol = bars["volume"].to_numpy()
    if i < VOL_BASELINE_SEC + 5:
        return float("nan")
    base = vol[i - VOL_BASELINE_SEC - 5 : i - 5].mean()
    recent = vol[i - 5 : i].sum() / 5
    return float(recent / base) if base > 0 else float("nan")


def conditional_random_picks(
    bars: pd.DataFrame, real_indices: np.ndarray, n_total: int, rng: np.random.Generator,
) -> list[int]:
    """条件化对照：按真实入场的振幅档位分层，在同档秒里均匀随机（避开真实±120秒）。"""
    index = bars.index.to_numpy()
    bucket_of = {b: [] for b in AMP_BUCKETS}
    real_buckets: list[int] = []
    for i in real_indices:
        a = amp_60s_bps(bars, int(i))
        for lo, hi in AMP_BUCKETS:
            if lo <= a < hi:
                bucket_of[(lo, hi)].append(int(i))
                real_buckets.append(AMP_BUCKETS.index((lo, hi)))
                break
    per_bucket_target: dict[int, int] = {}
    for b in real_buckets:
        per_bucket_target[b] = per_bucket_target.get(b, 0) + 1
    picks: list[int] = []
    for b, count in per_bucket_target.items():
        lo, hi = AMP_BUCKETS[b]
        pool = bucket_of[(lo, hi)]
        # 候选：全历史同振幅档位的秒（步长5秒降采样控制数量），剔除真实入场±120秒
        candidates = index[::5]
        cands = []
        for c in candidates:
            a = amp_60s_bps(bars, int(np.searchsorted(index, c)))
            if not (lo <= a < hi):
                continue
            if any(abs(int(c) - int(r)) <= 120 for r in real_indices):
                continue
            cands.append(int(c))
            if len(cands) >= 3000:
                break
        if not cands:
            continue
        picks.extend(rng.choice(cands, size=min(count * 5, len(cands)), replace=False).tolist())
    return picks


def second_of_minute(epochs: np.ndarray) -> np.ndarray:
    """开枪时刻在分钟内的秒位（0-59），检验固定节奏。"""
    return epochs % 60


def corr_hl_binance_1m(coin: str) -> float:
    """HL 1m 收益与 Binance 1m 收益相关性（代理可用性检查）。"""
    raw = json.loads((DATA_DIR / f"klines_{coin}_1m.json").read_text(encoding="utf-8"))
    hl = pd.Series([float(r["c"]) for r in raw], index=[int(r["t"]) // 60000 for r in raw])
    df = load_bars(coin)
    bin_1m = df["close"].groupby(df.index // 60).last()
    joined = pd.DataFrame({"hl": hl, "bin": bin_1m}).dropna()
    return float(joined["hl"].pct_change().corr(joined["bin"].pct_change()))


def main() -> None:
    rng = np.random.default_rng(RNG_SEED)
    bars_map = {"BTC": load_bars("BTC"), "ETH": load_bars("ETH")}
    lines = ["# 秒级规律补充检验（条件化对照 + 放量 + 节奏）", ""]

    for coin, corr in [("BTC", corr_hl_binance_1m("BTC")), ("ETH", corr_hl_binance_1m("ETH"))]:
        lines.append(f"- 两所联动度 {coin}: HL 1m 收益 vs Binance 1m 收益相关系数 = {corr:.3f}")
    lines.append("")

    for alias, filename in ACCOUNTS.items():
        trades = json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))
        entries: dict[str, list[int]] = {}
        spikes_real: list[float] = []
        spikes_ctrl: list[float] = []
        for trade in trades:
            coin = trade["market"]
            bars = bars_map[coin]
            index = bars.index.to_numpy()
            epoch = int(pd.Timestamp(trade["openedAt"]).timestamp())
            i = int(np.searchsorted(index, epoch, side="right")) - 1
            entries.setdefault(coin, []).append(i)
            s = vol_spike(bars, i)
            if not np.isnan(s):
                spikes_real.append(s)
        # 条件化对照的放量倍数
        for coin, indices in entries.items():
            picks = conditional_random_picks(bars_map[coin], np.array(indices), len(indices), rng)
            for p in picks:
                s = vol_spike(bars_map[coin], p)
                if not np.isnan(s):
                    spikes_ctrl.append(s)

        lines.append(f"## {alias}（{len(trades)} 笔）")
        lines.append("")
        real_arr = np.array(spikes_real)
        ctrl_arr = np.array(spikes_ctrl)
        lines.append(f"- 放量倍数（前5秒量/前60秒均量）：真实中位 {np.median(real_arr):.2f}x，"
                     f"条件化对照中位 {np.median(ctrl_arr):.2f}x，真实>对照比例 {(real_arr > np.median(ctrl_arr)).mean()*100:.0f}%")
        for coin, indices in entries.items():
            arr = np.array(indices)
            sec_dist = np.bincount(second_of_minute(arr), minlength=60)
            top3 = np.argsort(sec_dist)[::-1][:3]
            lines.append(f"- {coin} 开枪秒位 Top3：第 {top3[0]}/{top3[1]}/{top3[2]} 秒 "
                         f"（占比 {sec_dist[top3[0]]*100//max(len(arr),1)}%/{sec_dist[top3[1]]*100//max(len(arr),1)}%/{sec_dist[top3[2]]*100//max(len(arr),1)}%，均匀基线 1.7%）")
            gaps = np.diff(np.sort(arr))
            med_gap = np.median(gaps)
            lines.append(f"- {coin} 相邻开仓间隔：中位 {med_gap:.0f} 秒，P25 {np.percentile(gaps,25):.0f}s / P75 {np.percentile(gaps,75):.0f}s")
        lines.append("")

    out = Path(__file__).resolve().parent.parent / "reports" / "report_tick_entry2.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
