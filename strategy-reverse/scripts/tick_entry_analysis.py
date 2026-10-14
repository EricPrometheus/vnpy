# 秒级入场微观位置分析：把四个账户的入场时点对齐到 Binance 1s K线，
# 量化「他们的入场位置 vs 随机时点」的优劣——验证反推报告的核心论断：
# 四人的保命 alpha 在于秒级微观入场位置。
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
PRE_WINDOWS_SEC: list[int] = [5, 15, 60]      # 入场前动量窗口
POST_WINDOWS_SEC: list[int] = [5, 15, 30]     # 入场后即时走向窗口
MICRO_LOOKBACK_SEC = 60                        # 微观位置回看区间
N_RANDOM_DRAWS = 50                            # 随机对照抽样轮数
RNG_SEED = 42                                  # 固定种子保证可复现


def load_bars(coin: str) -> pd.DataFrame:
    """读入 1s K线，index=秒级 epoch。"""
    df = pd.read_csv(
        DATA_DIR / f"binance_1s_{coin}.csv",
        usecols=["open_time_ms", "open", "high", "low", "close"],
    )
    df = df.rename(columns={"open_time_ms": "t"})
    df = df.set_index("t")
    df.index = (df.index // 1000).astype(np.int64)  # ms -> s
    return df


def load_hl_minute_close(coin: str) -> pd.Series:
    """读入 Hyperliquid 1m close（index=分钟 epoch），用于两所基差校准。

    为什么校准：两所间基差可达 ~5bps，比秒级价格区间宽 3-5 倍，
    直接用绝对价格算微观位置会完全失真。
    """
    raw = json.loads((DATA_DIR / f"klines_{coin}_1m.json").read_text(encoding="utf-8"))
    minute_epoch = np.array([int(row["t"]) // 60_000 for row in raw], dtype=np.int64)
    closes = np.array([float(row["c"]) for row in raw])
    return pd.Series(closes, index=minute_epoch)


def basis_shift(hl_close: pd.Series, bars: pd.DataFrame, epoch_sec: int) -> float:
    """入场所在分钟的两所纯基差（双双对齐分钟末：HL close − Binance 最后一秒 close）。

    不能用分钟均价：分钟内漂移会混进"基差"里，幅度可达纯基差的 2 倍。
    """
    minute = epoch_sec // 60
    if minute not in hl_close.index:
        return 0.0
    bin_slice = bars.loc[(minute * 60): (minute * 60 + 59), "close"]
    if bin_slice.empty:
        return 0.0
    return float(hl_close.loc[minute] - bin_slice.iloc[-1])


def find_bar_index(index: np.ndarray, epoch_sec: int) -> int:
    """二分找入场秒所在 bar（离场数据空洞时取最近的更早 bar）。"""
    pos = int(np.searchsorted(index, epoch_sec, side="right")) - 1
    return max(pos, 0)


def entry_features(
    bars: pd.DataFrame, entry_epoch: int, entry_price: float, side: int,
    hl_close: pd.Series,
    need_shift: bool = True,
) -> dict:
    """计算单笔入场的微观特征（side: +1 多 / -1 空）。

    need_shift：入场价是否为 Hyperliquid 计价。真实入场=True（做基差校正）；
    随机对照的入场价取自 Binance 自身=False（校正反而引入假偏移）。
    """
    index = bars.index.to_numpy()
    i = find_bar_index(index, entry_epoch)
    if i < MICRO_LOOKBACK_SEC:
        return {}
    entry_equiv = entry_price - (basis_shift(hl_close, bars, entry_epoch) if need_shift else 0.0)
    close = bars["close"].to_numpy()
    high = bars["high"].to_numpy()
    low = bars["low"].to_numpy()
    feats: dict[str, float] = {}
    # 入场前动量：正 = 与方向一致的追价，负 = 逆向
    for w in PRE_WINDOWS_SEC:
        pre_move = (close[i] / close[i - w] - 1) * side
        feats[f"pre{w}s_move_bps"] = pre_move * 10000
    # 微观位置：校正后 entry 在近 60s 高低区间里的分位（0=最低 1=最高）
    lo60, hi60 = low[i - MICRO_LOOKBACK_SEC + 1 : i + 1].min(), high[i - MICRO_LOOKBACK_SEC + 1 : i + 1].max()
    span = hi60 - lo60
    if span < entry_equiv * 1e-4:
        # 区间宽不足 1bps（横盘）：位置无定义，置 NaN 避免污染均值（除法爆表）
        feats["micro_pos_60s"] = float("nan")
        feats["dir_micro_pos"] = float("nan")
    else:
        feats["micro_pos_60s"] = (entry_equiv - lo60) / span
        # 方向化微观位置：多单 1=追高 0=抄底；空单反转（1=杀低 0=摸顶）
        feats["dir_micro_pos"] = feats["micro_pos_60s"] if side > 0 else 1 - feats["micro_pos_60s"]
    # 入场后即时走向：用校正后入场价算，剔除基差一次性误差
    for w in POST_WINDOWS_SEC:
        if i + w < len(close):
            post = (close[i + w] / entry_equiv - 1) * side
            feats[f"post{w}s_move_bps"] = post * 10000
    return feats


def load_entries(
    alias: str, filename: str, bars_map: dict[str, pd.DataFrame],
    hl_map: dict[str, pd.Series],
) -> pd.DataFrame:
    """读取账户成交并计算每笔入场特征。"""
    trades = json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))
    rows: list[dict] = []
    for trade in trades:
        epoch = int(pd.Timestamp(trade["openedAt"]).timestamp())
        coin = trade["market"]
        if coin not in bars_map:
            continue
        side = 1 if trade["side"] == "long" else -1
        feats = entry_features(
            bars_map[coin], epoch, float(trade["entryPrice"]), side, hl_map[coin])
        rows.append({"coin": coin, "epoch": epoch, **feats})
    return pd.DataFrame(rows)


def random_baseline(
    bars: pd.DataFrame, hl_close: pd.Series,
    n: int, entry_epochs: np.ndarray, rng: np.random.Generator,
) -> pd.DataFrame:
    """随机时点对照：与真实入场同时段分布、避开真实入场前后 5 分钟。"""
    index = bars.index.to_numpy()
    lo, hi = int(entry_epochs.min()), int(entry_epochs.max())
    picks: list[int] = []
    real_spans = [(e - 300, e + 300) for e in entry_epochs]
    while len(picks) < n:
        candidate = int(rng.integers(lo, hi))
        if any(lo_i <= candidate <= hi_i for lo_i, hi_i in real_spans):
            continue
        picks.append(candidate)
    rows = []
    for epoch in picks:
        feats = entry_features(
            bars, epoch, float(bars["close"].iloc[find_bar_index(index, epoch)]),
            1, hl_close, need_shift=False)
        if feats:
            rows.append(feats)
    return pd.DataFrame(rows)


def percentile_of_real(real_values: pd.Series, baseline: pd.Series) -> float:
    """真实值在随机对照分布里的百分位（50 = 与随机无异）。"""
    merged = pd.concat([baseline, real_values.dropna()]).to_numpy()
    real_np = real_values.dropna().to_numpy()
    if len(real_np) == 0:
        return float("nan")
    ranks = np.searchsorted(np.sort(merged), real_np, side="left")
    return float(np.mean(ranks / len(merged)) * 100)


def main() -> None:
    bars_map = {"BTC": load_bars("BTC"), "ETH": load_bars("ETH")}
    hl_map = {c: load_hl_minute_close(c) for c in bars_map}
    rng = np.random.default_rng(RNG_SEED)
    report_lines = ["# 秒级入场微观位置分析（Binance 1s 代理 + Hyperliquid 基差校准）", ""]
    for alias, filename in ACCOUNTS.items():
        real = load_entries(alias, filename, bars_map, hl_map)
        if real.empty:
            report_lines.append(f"## {alias}: 无有效数据")
            continue
        # 随机对照：只抽该账户实际交易过的币种
        parts = []
        for coin, group in real.groupby("coin"):
            base = random_baseline(
                bars_map[coin], hl_map[coin], len(group) * 3,
                group["epoch"].to_numpy(), rng)
            base["coin"] = coin
            parts.append(base)
        baseline = pd.concat(parts)

        lines = [
            f"## {alias}（{len(real)} 笔）",
            "",
            f"| 指标 | 真实入场均值 | 随机对照均值 | 真实值百分位 |",
            f"|---|---|---|---|",
        ]
        for col in ["dir_micro_pos", "pre5s_move_bps", "pre15s_move_bps", "pre60s_move_bps",
                    "post5s_move_bps", "post15s_move_bps", "post30s_move_bps"]:
            if col not in real.columns:
                continue
            real_mean = real[col].mean()
            base_mean = baseline[col].mean()
            pct = percentile_of_real(real[col], baseline[col])
            lines.append(f"| {col} | {real_mean:.3f} | {base_mean:.3f} | {pct:.0f}% |")
        report_lines.extend(lines)
        report_lines.append("")

    out = Path(__file__).resolve().parent.parent / "reports" / "report_tick_entry.md"
    out.write_text("\n".join(report_lines), encoding="utf-8")
    print("\n".join(report_lines))


if __name__ == "__main__":
    main()
