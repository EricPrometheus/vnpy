# HL 原生 1s K线的入场微观分析（原生定价源，零基差）。
# papertrade 成交价 = HL BBO 中间价，HL 主网 BTC/ETH 的 1s K线即其定价路径。
# 修正第一版三个缺陷：条件化对照用真实分位数动态切档、放量用 HL 原生量、无基差问题。
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HL_DIR = DATA_DIR / "hl"
ACCOUNTS: dict[str, str] = {
    "NBS(#3)": "trades_NBS_3.json",
    "acc6": "trades_acc6_0x99460c6b.json",
    "acc7": "trades_acc7_0x169d0806.json",
    "acc9": "trades_acc9_0x8d3ddfeb.json",
}
DAYS = ["2026-10-10", "2026-10-11", "2026-10-12"]
PRE_WINDOWS = [5, 15, 60]
POST_WINDOWS = [5, 15, 30]
MICRO_LOOKBACK = 60
RNG_SEED = 42


def load_hl_1s(coin: str) -> pd.DataFrame:
    """合并三天的 HL 原生 1s K线（BTC/ETH），index=秒 epoch。"""
    frames = []
    for day in DAYS:
        tbl = pq.read_table(
            HL_DIR / f"candles1s_{day}.parquet",
            columns=["coin", "timestamp", "high", "low", "close", "volume"],
            filters=[("coin", "=", coin)],
        )
        df = tbl.to_pandas()
        # dtype 是 datetime64[ms, UTC]：astype(int64) 直接给毫秒数，除 1000 得秒
        df["sec"] = (df["timestamp"].astype("int64") // 1000).astype(np.int64)
        frames.append(df.set_index("sec"))
    out = pd.concat(frames).sort_index()
    out = out[~out.index.duplicated(keep="first")]
    for col in ["high", "low", "close", "volume"]:
        out[col] = out[col].astype(float)
    return out


def entry_row(bars: pd.DataFrame, epoch: int) -> int | None:
    """定位入场秒的 bar 序号（无该秒数据时取更早最近一根）。"""
    pos = int(np.searchsorted(bars.index.to_numpy(), epoch, side="right")) - 1
    return pos if pos >= MICRO_LOOKBACK else None


def micro_features(bars: pd.DataFrame, pos: int, entry_equiv: float, side: int) -> dict:
    """HL 原生微观特征（入场价已是同一市场，无需基差校正）。"""
    close = bars["close"].to_numpy()
    high = bars["high"].to_numpy()
    low = bars["low"].to_numpy()
    feats: dict[str, float] = {}
    for w in PRE_WINDOWS:
        feats[f"pre{w}s_bps"] = (close[pos] / close[pos - w] - 1) * side * 10000
    lo = low[pos - MICRO_LOOKBACK + 1 : pos + 1].min()
    hi = high[pos - MICRO_LOOKBACK + 1 : pos + 1].max()
    span = hi - lo
    if span < entry_equiv * 1e-4:
        feats["dir_micro_pos"] = float("nan")
    else:
        raw_pos = (entry_equiv - lo) / span
        feats["dir_micro_pos"] = raw_pos if side > 0 else 1 - raw_pos
    for w in POST_WINDOWS:
        if pos + w < len(close):
            feats[f"post{w}s_bps"] = (close[pos + w] / entry_equiv - 1) * side * 10000
    vol = bars["volume"].to_numpy()
    base = vol[pos - VOL_BASE - 5 : pos - 5].mean() if pos >= VOL_BASE + 5 else float("nan")
    feats["vol_spike"] = float(np.mean(vol[pos - 5 : pos]) / base) if base and base > 0 else float("nan")
    # 条件分层用的振幅（bps）
    feats["amp60_bps"] = span / entry_equiv * 10000
    return feats


VOL_BASE = 60


def stratified_baseline(
    bars: pd.DataFrame, real_positions: list[int], real_amps: list[float], rng: np.random.Generator,
) -> list[dict]:
    """条件化对照：按真实入场的振幅四分位分层，在同层秒里随机取点（避开真实±300秒）。

    第一版教训：档位必须用数据自己的分位数，不能拍脑袋设数量级。
    """
    index = bars.index.to_numpy()
    amps_array = np.array(real_amps, dtype=float)
    edges = np.nanpercentile(amps_array, [25, 50, 75])
    real_set = set(int(i) for i in real_positions)
    stride = max(len(index) // 40000, 1)
    candidates: list[tuple[int, float]] = []
    for i in range(MICRO_LOOKBACK, len(index) - 30, stride):
        if int(index[i]) in real_set or any(abs(int(index[i]) - int(index[r])) < 300 for r in real_positions):
            continue
        feats = micro_features(bars, i, float(bars["close"].iloc[i]), 1)
        if not np.isnan(feats.get("amp60_bps", float("nan"))):
            candidates.append((i, feats["amp60_bps"], feats))
    # 按真实点的振幅档位配额抽取
    picks: list[dict] = []
    bucket_ids = np.digitize(amps_array, edges)
    cand_amps = np.array([c[1] for c in candidates])
    for b in range(len(edges) + 1):
        quota = int(np.sum(bucket_ids == b)) * 5
        layer = [c[2] for c, cb in zip(candidates, np.digitize(cand_amps, edges)) if cb == b]
        if layer:
            idx = rng.choice(len(layer), size=min(quota, len(layer)), replace=False)
            picks.extend(layer[j] for j in idx)
    return picks


def main() -> None:
    rng = np.random.default_rng(RNG_SEED)
    bars_map = {c: load_hl_1s(c) for c in ["BTC", "ETH"]}
    lines = ["# HL 原生 1s 定价源 · 秒级入场微观分析（最终版）", "",
             "- 价格路径 = Hyperliquid 主网原生 1s K线（papertrade 的定价源，无基差）",
             "- 对照 = 按真实入场振幅四分位分层的条件化随机时点", ""]
    for alias, filename in ACCOUNTS.items():
        trades = json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))
        real_rows: list[dict] = []
        real_meta: list[tuple[pd.DataFrame, int]] = []
        for trade in trades:
            coin = trade["market"]
            epoch = int(pd.Timestamp(trade["openedAt"]).timestamp())
            pos = entry_row(bars_map[coin], epoch)
            if pos is None:
                continue
            side = 1 if trade["side"] == "long" else -1
            feats = micro_features(bars_map[coin], pos, float(trade["entryPrice"]), side)
            feats["coin"] = coin
            real_rows.append(feats)
            real_meta.append((bars_map[coin], pos))
        real_df = pd.DataFrame(real_rows)
        # 条件化对照（分币种）
        ctrl_rows: list[dict] = []
        coins = sorted(set(real_df["coin"]))
        for coin in coins:
            idxs = [m[1] for m, c in zip(real_meta, real_df["coin"]) if c == coin]
            amps = [a for a, c in zip(real_df["amp60_bps"], real_df["coin"]) if c == coin]
            ctrl_rows.extend(stratified_baseline(bars_map[coin], idxs, amps, rng))
        ctrl_df = pd.DataFrame(ctrl_rows)

        lines.append(f"## {alias}（{len(real_df)} 笔可分析）")
        lines.append("")
        lines.append("| 指标 | 真实 | 条件化对照 | 含义 |")
        lines.append("|---|---|---|---|")
        desc = {
            "dir_micro_pos": "微观位置（1=追高 0=抄底）",
            "pre5s_bps": "入场前5秒方向动量",
            "pre15s_bps": "入场前15秒方向动量",
            "pre60s_bps": "入场前60秒方向动量",
            "post5s_bps": "入场后5秒走向",
            "post15s_bps": "入场后15秒走向",
            "post30s_bps": "入场后30秒走向",
            "vol_spike": "前5秒放量倍数",
        }
        for col, label in desc.items():
            r = real_df[col].median()
            c = ctrl_df[col].median()
            lines.append(f"| {label} | {r:.3f} | {c:.3f} | {label.split('（')[0]} |")
        lines.append("")
    out = Path(__file__).resolve().parent.parent / "reports" / "report_hl_native.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
