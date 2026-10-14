# 双层回测引擎基础版：分钟层出意图、秒层执行入场、止损藏到噪音区外。
# 与单层秒级回测（backtest_1s.py）的本质区别：秒层只等待贴边触发，不发信号；
# 方向由分钟级 60 分钟动量意图给出；意图等不到贴边触发即过期作废。
# 事件过滤器（清算簇）本轮不接入，接口在 IntentHook 预留。
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

# 为什么必须用 python -I 运行本脚本：数据目录（data/hl）是从 S3 下载的外部数据，
# -I 隔离模式禁止解释器从脚本目录 / cwd / PYTHONPATH 导入代码，防止数据目录被投放恶意 .py。
# 代价是 -I 同时清掉了合法依赖路径，这里显式恢复三条已知路径（全部运行时推导，不写死本机绝对路径）。
import site as _site

_SITE_PACKAGES = Path(_site.getusersitepackages())     # 用户 site-packages（-I 下仍返回真实路径）
_SCRIPT_DIR = Path(__file__).resolve().parent          # papertrade_engine / backtest_1s 所在
# 2026-10-14 目录重组后脚本位于 quant/strategy_reverse/scripts/，比项目根深两层；
# 硬编码绝对路径（含用户名）违反隐私规则且不可迁移，一律改为推导 + 校验
_PROJECT_ROOT = _SCRIPT_DIR.parents[2]                 # vnpy 包所在（papertrade_engine 依赖）
if not (_PROJECT_ROOT / "vnpy" / "__init__.py").exists():
    raise RuntimeError(f"项目根推导失败：{_PROJECT_ROOT} 下没有 vnpy 包，请检查目录层级")
for _path in (_SITE_PACKAGES, _SCRIPT_DIR, _PROJECT_ROOT):
    if str(_path) not in sys.path:
        sys.path.append(str(_path))

import numpy as np
import pandas as pd

# DRY：数据加载/口径常量复用 backtest_1s.py，费率/清算/仓位引擎复用 papertrade_engine.py（均不修改）
from backtest_1s import COINS, INITIAL_CAPITAL, SeriesBar, load_hl_1s
from papertrade_engine import ExitReason, PapertradeBacktester, Side

REPORT_PATH = Path(__file__).resolve().parent.parent / "reports" / "report_dual_layer.md"
HOURS_IN_WINDOW = 72.0    # 数据窗 = 10-10 ~ 10-12 三天（HL 1s K线已归档范围），频率口径

# ---- 意图层参数（分钟级；一轮预设，出处见注释，跑后不做第二轮调参） ----
MOMENTUM_BARS = 60           # 60 分钟动量窗口（NBS 口径，run_backtest.py MOMENTUM_BARS）
MOMENTUM_THRESHOLD = 0.002   # ±0.2% 才出意图（NBS 口径，run_backtest.py MOMENTUM_THRESHOLD）
INTENT_TTL_SEC = 600         # 意图有效期 10 分钟（任务规定）
INTENT_RATE_REDLINE = 12.0   # 意图频率红线（个/小时/币种，任务规定）；TTL 600s + 同向去重
                             # 使上限天然为 6 个/小时/币种，此红线作防御性检查

# ---- 执行层参数（秒级） ----
LOOKBACK_SEC = 60            # 60 秒微观区间（acc9 微结构口径，与 backtest_1s.py 一致）
EDGE_TOLERANCE_FRAC = 0.10   # 贴边容差 = 区间宽度的 10%。依据：acc9 多单入场微观位置中位 0.171
                             # （report_hl_native.md），取 10% 保证成交价比历史真实入场更贴边；
                             # 用区间宽度比例而非固定 bps，避免大振幅时过松、死寂时过紧
MIN_SPAN_FRAC = 1e-4         # 死区间下限（价格 * 0.01%），backtest_1s.py 同款判断
AMP_FLOOR_BPS = 1.5          # 60 秒振幅下限，保稀疏性（acc9 放量证据，backtest_1s.py 同款常量）

# ---- 风控参数 ----
STOP_BUFFER_BPS = 1.0        # 初始止损放 60 秒区间极值外侧 1bps。依据：#9 真实砍单 1-3bps 量级
                             # （report_backtest.md），破位 1bps 即区间失效，且远在 200x 清算线
                             # （50bps）内侧，不会先于止损被清算
TAKE_PROFIT_BPS = 7.5        # 止盈 7.5bps（#9 忠实参数，价格口径；ROI 阈值按杠杆换算）
MAX_HOLD_BARS = 180          # 持仓上限 180 秒（#9 忠实参数）
COOLDOWN_SEC = 60            # 同币平仓后冷却 60 秒（backtest_1s.py MIN_ENTRY_GAP_SEC 语义）

# ---- 运行配置 ----
LEVERAGE_BASE = 200.0             # 任务规定 200x 起跑
LEVERAGE_EXTRA = (876.0, 1000.0)  # 附加行：NBS 杠杆中位 876x（report_nbs.md）与 #9 的 1000x
RANDOM_SEED = 42                  # 固定种子，随机对照可复现

# ---- 引用基准行（report_backtest.md 2026-10-14 校正版，只引用不改口径） ----
REF_SINGLE_LEG = {"label": "单层原版 1000x（引用）", "trades": 1390, "per_hour": 19.0,
                  "win_rate": 33.0, "net": -40_000, "liq": 46, "wealth": "280（0.01x）"}
REF_NBS_LEG = {"label": "NBS 分钟腿 200x（引用）", "trades": 145, "per_hour": 1.7,
               "win_rate": 33.1, "net": 9_666, "liq": 1, "wealth": "130,755（3.27x）"}


@dataclass
class RunStats:
    """单次回测的汇总统计（给报告与编排器用）。"""

    mode: str
    leverage: float
    intent_count: int = 0
    intents_per_hour_per_coin: float = 0.0
    expired_intents: int = 0
    trades: int = 0
    fills_per_hour: float = 0.0
    win_rate: float = 0.0
    net_pnl: float = 0.0
    liquidations: int = 0
    final_wealth: float = 0.0
    pocket: float = 0.0
    stop_hits: int = 0


def resample_1m(df_1s: pd.DataFrame) -> pd.Series:
    """1s K线重采样到 1m 收盘价（与 run_backtest.py 的 1m K线收盘口径一致）。"""
    series = df_1s["close"].copy()
    series.index = pd.to_datetime(series.index, unit="s")
    return series.resample("1min").last().dropna()


def build_intents(close_1m: pd.Series) -> list[dict]:
    """意图层：滚动 60 分钟动量超阈值即生成意图 {sec, side, expiry}。

    同币同向活意图存在时不重复生成（active 字典记录各方向意图到期秒）。
    意图生效时刻 = 分钟收盘后一秒（动量用到该分钟收盘价，避免前视）。
    """
    intents: list[dict] = []
    active: dict[Side, int] = {}
    values = close_1m.to_numpy()
    # 显式 cast 到秒精度再取整数：resample 后 index 单位跟随源数据（本机实测为 datetime64[s]），
    # 直接 asi8 会拿到原始单位整数，除以 1e9 反而错到 1970 年（首跑踩过的坑）
    epoch_secs = close_1m.index.astype("datetime64[s]").astype("int64")
    for minute in range(MOMENTUM_BARS, len(values)):
        momentum = values[minute] / values[minute - MOMENTUM_BARS] - 1
        if momentum >= MOMENTUM_THRESHOLD:
            side = Side.LONG
        elif momentum <= -MOMENTUM_THRESHOLD:
            side = Side.SHORT
        else:
            continue
        effective_sec = int(epoch_secs[minute]) + 60  # 分钟收盘（标签=分钟起点）+60s 才可用
        if side in active and effective_sec < active[side]:
            continue
        expiry = effective_sec + INTENT_TTL_SEC
        active[side] = expiry
        intents.append({"sec": effective_sec, "side": side, "expiry": expiry})
    return intents


def make_random_intents(data: dict[str, pd.DataFrame], n_total: int, seed: int) -> dict[str, list[dict]]:
    """对照组意图：数量与双层版一致，时刻与方向随机（固定种子）。

    为什么这样对照：执行层（贴边触发）与风控（区间外止损/止盈/超时）完全一致，
    仅把「分钟层动量方向」换成抛硬币——分离方向选择本身的贡献。
    """
    rng = np.random.default_rng(seed)
    start_sec = max(int(data[c].index[0]) for c in COINS) + MOMENTUM_BARS * 60  # 预热 60 分钟
    end_sec = min(int(data[c].index[-1]) for c in COINS) - INTENT_TTL_SEC       # 尾部留 TTL 余量
    per_coin = n_total // len(COINS)
    random_intents: dict[str, list[dict]] = {}
    for coin in COINS:
        picked = np.sort(rng.choice(np.arange(start_sec, end_sec), size=per_coin, replace=False))
        sides = rng.choice([Side.LONG, Side.SHORT], size=per_coin)
        random_intents[coin] = [
            {"sec": int(sec), "side": sides[k], "expiry": int(sec) + INTENT_TTL_SEC}
            for k, sec in enumerate(picked)
        ]
    return random_intents


def execution_quote(arrays: tuple[np.ndarray, np.ndarray, np.ndarray], i: int, side: Side) -> tuple[float, float] | None:
    """执行层：意图方向上等价格触及 60 秒区间顺向极值，返回 (成交价, 止损价)。

    做多等区间最低点附近（当根 low 触及触发线成交于触发线，限价语义），
    做空对称。等不到返回 None——秒层只等待，不发信号。
    """
    if i < LOOKBACK_SEC - 1:
        return None
    close_arr, high_arr, low_arr = arrays
    close_now = close_arr[i]
    window = slice(i - LOOKBACK_SEC + 1, i + 1)
    lo = float(low_arr[window].min())
    hi = float(high_arr[window].max())
    span = hi - lo
    if span < close_now * MIN_SPAN_FRAC or span / close_now * 1e4 < AMP_FLOOR_BPS:
        return None  # 死区间/振幅不足：不挂单（复用 backtest_1s.py 的稀疏性保护）
    if side == Side.LONG:
        trigger = lo + span * EDGE_TOLERANCE_FRAC
        if low_arr[i] <= trigger:
            return trigger, lo * (1 - STOP_BUFFER_BPS * 1e-4)
    else:
        trigger = hi - span * EDGE_TOLERANCE_FRAC
        if high_arr[i] >= trigger:
            return trigger, hi * (1 + STOP_BUFFER_BPS * 1e-4)
    return None


def build_exit_rules(leverage: float) -> dict[str, float]:
    """出场规则：止盈/超时沿用 #9 忠实参数；引擎自带 ROI 止损禁用（-1e9），
    双层版的止损改用价格位（区间极值外 1bps），由 check_price_stop 先于引擎出场执行。"""
    return {
        "stop_loss_roi": -1e9,
        "quick_take_roi": TAKE_PROFIT_BPS * 1e-4 * leverage,  # 7.5bps 价格口径按杠杆换算成 ROI
        "quick_hold_bars": 10**9,
        "chandelier_trigger": 1e9,
        "chandelier_drawdown": 1e9,
        "max_hold_bars": MAX_HOLD_BARS,
    }


def check_price_stop(
    engine: PapertradeBacktester,
    arrays: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]],
    idxs: dict[str, int],
    stop_map: dict[str, float],
    time: object,
) -> None:
    """价格位止损：用当根 high/low 判断是否触及区间极值外侧的止损价（比 close 判断更保守）。"""
    for pos in list(engine.positions):
        stop_price = stop_map.get(pos.coin)
        if stop_price is None or pos.coin not in idxs:
            continue  # 该秒该币数据缺口：无法判断触发，延后到下一秒（外部归档数据偶发缺秒）
        _, high_arr, low_arr = arrays[pos.coin]
        i = idxs[pos.coin]
        hit = low_arr[i] <= stop_price if pos.side == Side.LONG else high_arr[i] >= stop_price
        if hit:
            engine.close_position(pos, stop_price, ExitReason.STOP_LOSS, time)


def prune_stop_map(engine: PapertradeBacktester, stop_map: dict[str, float]) -> None:
    """平仓后清理止损价缓存（持仓以 engine.positions 为准）。"""
    live_coins = {p.coin for p in engine.positions}
    for coin in list(stop_map):
        if coin not in live_coins:
            del stop_map[coin]


def update_intents(
    coin: str, ts: int, intent_list: list[dict], cursor: dict[str, int],
    live: dict[str, dict], stats: RunStats,
) -> None:
    """意图滚动：过期作废（记数），新意图按生效秒推进（新意图覆盖旧方向）。"""
    current = live.get(coin)
    if current is not None and ts >= current["expiry"]:
        stats.expired_intents += 1
        del live[coin]
    index = cursor[coin]
    while index < len(intent_list) and intent_list[index]["sec"] <= ts:
        live[coin] = intent_list[index]
        index += 1
    cursor[coin] = index


def run(mode: str, leverage: float, n_random_intents: int | None = None) -> RunStats:
    """主循环：逐秒驱动（清算 → 价格位止损 → 止盈/超时 → 提款 → 意图滚动 → 贴边开仓）。"""
    data = {c: load_hl_1s(c) for c in COINS}
    arrays = {c: (data[c]["close"].to_numpy(), data[c]["high"].to_numpy(),
                  data[c]["low"].to_numpy()) for c in COINS}
    if mode == "dual":
        intent_map = {c: build_intents(resample_1m(data[c])) for c in COINS}
    elif mode == "random":
        if n_random_intents is None:
            raise ValueError("random 模式必须传 n_random_intents（与双层版意图总数对齐）")
        intent_map = make_random_intents(data, n_random_intents, RANDOM_SEED)
    else:
        raise ValueError(f"未知 mode: {mode}")

    stats = RunStats(mode=mode, leverage=leverage)
    stats.intent_count = sum(len(v) for v in intent_map.values())
    stats.intents_per_hour_per_coin = stats.intent_count / len(COINS) / HOURS_IN_WINDOW
    if mode == "dual" and stats.intents_per_hour_per_coin > INTENT_RATE_REDLINE:
        # 任务红线：超过 12 个/小时/币种必须调阈值（本轮未触发，TTL 上限 6/小时/币种）
        print(f"[红线告警] 意图频率 {stats.intents_per_hour_per_coin:.1f} 超过 {INTENT_RATE_REDLINE}")

    engine = PapertradeBacktester(INITIAL_CAPITAL, leverage)
    exit_rules = build_exit_rules(leverage)
    timeline = sorted(set().union(*(set(data[c].index) for c in COINS)))
    cursor = {c: 0 for c in COINS}
    live: dict[str, dict] = {}
    stop_map: dict[str, float] = {}
    cooldown_until: dict[str, int] = {c: -1 for c in COINS}

    for global_index, ts in enumerate(timeline):
        time = pd.Timestamp(ts, unit="s", tz="UTC")
        bars, idxs = {}, {}
        for coin in COINS:
            pos_ = data[coin].index.searchsorted(ts, side="right") - 1
            if pos_ >= 0 and data[coin].index[pos_] == ts:
                bars[coin] = SeriesBar(data[coin].iloc[pos_])
                idxs[coin] = pos_
        if not bars:
            continue
        engine.update_prices(bars)
        engine.check_liquidations(global_index, bars, time)
        check_price_stop(engine, arrays, idxs, stop_map, time)
        prune_stop_map(engine, stop_map)
        closed_before = len(engine.closed)
        engine.check_exits(global_index, bars, time, exit_rules)
        if len(engine.closed) > closed_before:
            # 提款口径与 backtest_1s.py 一致：已实现权益（现金+保证金）创新高才提
            engine.sizer.skim_profit(engine.cash + sum(p.margin for p in engine.positions))
            for record in engine.closed[closed_before:]:
                cooldown_until[record["coin"]] = ts + COOLDOWN_SEC
        for coin in COINS:
            update_intents(coin, ts, intent_map[coin], cursor, live, stats)
        if engine.positions:
            continue  # 禁并发（backtest_1s.py 同款）：双层基础版一次只持一仓
        for coin in COINS:
            intent = live.get(coin)
            if intent is None or ts < cooldown_until[coin] or coin not in idxs:
                # coin not in idxs：该秒数据缺口（外部归档数据偶发缺秒），无法判触发，跳过
                continue
            quote = execution_quote(arrays[coin], idxs[coin], intent["side"])
            if quote is None:
                continue
            price, stop_price = quote
            equity = engine.account_equity({c: bars[c].close_price for c in bars})
            margin = engine.sizer.margin_for_trade(equity, 0.0)
            if margin is None:
                continue
            opened = engine.open_position(coin, intent["side"], price, margin, global_index, time)
            if opened:
                stop_map[coin] = stop_price
                del live[coin]  # 意图已兑现，成交一次即作废
                break

    # 收尾强平（与 backtest_1s.py 同款，避免统计遗漏）
    for coin in COINS:
        last_price = float(data[coin]["close"].iloc[-1])
        for pos_ in [p for p in engine.positions if p.coin == coin]:
            engine.close_position(pos_, last_price, ExitReason.TIMEOUT,
                                  pd.Timestamp(timeline[-1], unit="s", tz="UTC"))

    return finalize(stats, engine)


def finalize(stats: RunStats, engine: PapertradeBacktester) -> RunStats:
    """从引擎平仓记录汇总统计（口径与 backtest_1s.py summarize 一致）。"""
    records = engine.closed
    stats.trades = len(records)
    stats.fills_per_hour = stats.trades / HOURS_IN_WINDOW
    stats.wins = sum(1 for r in records if r["pnl"] > 0)
    stats.win_rate = stats.wins / max(stats.trades, 1) * 100
    stats.net_pnl = sum(r["pnl"] for r in records)
    stats.liquidations = sum(1 for r in records if r["reason"] == "清算")
    stats.stop_hits = sum(1 for r in records if r["reason"] == "止损")
    stats.final_wealth = engine.cash + engine.sizer.pocket
    stats.pocket = engine.sizer.pocket
    return stats


def format_row(stats: RunStats, label: str) -> str:
    """对比表的一行：意图/枪频率、净利、清算、期末财富。"""
    return (f"| {label} | {stats.trades} | {stats.fills_per_hour:.1f} | "
            f"{stats.win_rate:.0f}% | {stats.net_pnl:+,.0f} | {stats.liquidations} | "
            f"{stats.final_wealth:,.0f}（{stats.final_wealth / INITIAL_CAPITAL:.2f}x） |")


def build_report(
    stats_dual: RunStats, stats_random: RunStats, extras: list[RunStats],
) -> str:
    """生成 reports/report_dual_layer.md（中文，含诚实口径声明与调参记录）。"""
    lines = [
        "# 双层回测基础版：分钟层意图 + 秒层执行",
        "",
        f"- 数据：BTC/ETH HL 原生 1s K线，10-10 ~ 10-12 三天（{HOURS_IN_WINDOW:.0f} 小时），"
        f"初始资金 ${INITIAL_CAPITAL:,.0f}",
        "- 架构：分钟层滚动 60 分钟动量出意图（阈值 ±0.2%，有效期 10 分钟，同向去重）→ "
        "秒层等价格触及最近 60 秒区间顺向极值（贴边容差 = 区间宽度 10%）才成交 → "
        "止损放区间极值外 1bps，止盈 7.5bps / 超时 180s（#9 忠实参数）",
        "- 事件过滤器（清算簇）本轮未接入，接口预留（IntentHook 概念：意图生成前可插入额外过滤）",
        "",
        "## 意图频率实测",
        "",
        f"- 双层版意图总数 {stats_dual.intent_count} 个 = {stats_dual.intents_per_hour_per_coin:.2f} 个/小时/币种"
        f"（红线 12，未触发；TTL+同向去重的理论上限为 6 个/小时/币种）",
        f"- 到期未成交（作废）{stats_dual.expired_intents} 个，"
        f"兑现率 {stats_dual.trades / max(stats_dual.intent_count, 1) * 100:.0f}%（意图→成交有漏斗损耗）",
        "",
        "## 对比表",
        "",
        "| 配置 | 笔数 | 枪/小时 | 胜率 | 净利 | 清算 | 期末总财富 |",
        "|---|---|---|---|---|---|---|",
        format_row(stats_dual, f"双层基础版 {stats_dual.leverage:.0f}x"),
        format_row(stats_random, f"随机对照 {stats_random.leverage:.0f}x（种子{RANDOM_SEED}）"),
        (f"| {REF_SINGLE_LEG['label']} | {REF_SINGLE_LEG['trades']} | {REF_SINGLE_LEG['per_hour']} | "
         f"{REF_SINGLE_LEG['win_rate']:.0f}% | {REF_SINGLE_LEG['net']:+,} | {REF_SINGLE_LEG['liq']} | "
         f"{REF_SINGLE_LEG['wealth']} |"),
        (f"| {REF_NBS_LEG['label']} | {REF_NBS_LEG['trades']} | ≈{REF_NBS_LEG['per_hour']} | "
         f"{REF_NBS_LEG['win_rate']:.1f}% | {REF_NBS_LEG['net']:+,} | {REF_NBS_LEG['liq']} | "
         f"{REF_NBS_LEG['wealth']} |"),
    ]
    for extra in extras:
        lines.append(format_row(extra, f"双层版附加行 {extra.leverage:.0f}x"))
    lines += [
        "",
        "## 调参记录",
        "",
        "- 本轮参数一轮预设（常量见 backtest_dual.py 注释出处），跑后未做第二轮调参，无调参记录。",
        "- 随机对照的意图数量与双层版对齐（同执行层、同风控），仅方向与时刻随机，固定种子可复现。",
        "",
        "## 口径与诚实声明",
        "",
        "- 样本窗仅 10-10 ~ 10-12 三天，且 #9 真实成交在 10-12 ~ 10-14，重叠仅 10-12 当天约 46 笔；"
        "引用的「19 枪/小时」来自单层版机械规则（backtest_1s.py），与本表双层版的频率口径一致（笔数/72h），"
        "但底层策略不同，只作数量级对照。",
        "- NBS 分钟腿引用行的时间窗为 1m K线（10-10 13:29 → 10-14 02:57），与本表 72h 窗不完全重合。",
        "- 限价成交假设：触及触发线的当秒按触发价成交，未建模队列位置与滑点；1s 粒度下 gap 穿透误差很小但存在。",
        "- 高杠杆附加行的清算机制：止损距离 = 区间宽度×10% + 1bps，区间宽时可能超过清算线"
        "（1000x 约 5bps），此时先被清算——这是「止损藏噪音区外」在超高杠杆下的内生代价，如实呈现。",
        "- 本表数字为机械回测结果，若为负即为负，不代表接入清算簇事件过滤器后的表现。",
        "",
        "## 结论",
        "",
    ]
    if stats_dual.net_pnl > 0:
        lines.append(
            f"- 双层基础版净利 {stats_dual.net_pnl:+,.0f}（{stats_dual.final_wealth / INITIAL_CAPITAL:.2f}x），"
            f"同期单层原版为 -40,000：分钟层动量 + 秒层贴边执行的分层结构在样本窗内优于单层秒级规律。")
    else:
        lines.append(
            f"- 双层基础版仍亏损 {stats_dual.net_pnl:+,.0f}（{stats_dual.final_wealth / INITIAL_CAPITAL:.2f}x），"
            "如实报告：分钟层动量意图 + 秒层贴边执行在本样本窗未能扭亏。")
    lines += [
        f"- 随机对照（种子{RANDOM_SEED}）净利 {stats_random.net_pnl:+,.0f}："
        + ("与双层版差距不大，方向选择的贡献有限；"
           if abs(stats_random.net_pnl - stats_dual.net_pnl) < max(abs(stats_dual.net_pnl), 1) * 0.5
           else "与双层版差距明显，方向选择（60 分钟动量）是主要差异来源。"),
        "- 漏斗事实：意图 → 贴边成交的兑现率约 "
        f"{stats_dual.trades / max(stats_dual.intent_count, 1) * 100:.0f}%，"
        "秒层「只等不发信号」大幅压缩了交易频率（单层原版 19 枪/小时 → "
        f"{stats_dual.fills_per_hour:.1f} 枪/小时），这正是稀疏化的设计目的。",
        "- 引擎与参数：scripts/backtest_dual.py（复用 papertrade_engine.py 费率引擎、backtest_1s.py 数据口径）。",
    ]
    return "\n".join(lines)


def main() -> None:
    stats_dual = run("dual", LEVERAGE_BASE)
    print(f"dual {LEVERAGE_BASE:.0f}x: {stats_dual.trades}笔 净利{stats_dual.net_pnl:+,.0f} "
          f"清算{stats_dual.liquidations} 财富{stats_dual.final_wealth:,.0f}")
    stats_random = run("random", LEVERAGE_BASE, n_random_intents=stats_dual.intent_count)
    print(f"random {LEVERAGE_BASE:.0f}x: {stats_random.trades}笔 净利{stats_random.net_pnl:+,.0f} "
          f"清算{stats_random.liquidations} 财富{stats_random.final_wealth:,.0f}")
    extras = [run("dual", lev) for lev in LEVERAGE_EXTRA]
    for extra in extras:
        print(f"dual {extra.leverage:.0f}x: {extra.trades}笔 净利{extra.net_pnl:+,.0f} "
              f"清算{extra.liquidations} 财富{extra.final_wealth:,.0f}")
    report = build_report(stats_dual, stats_random, extras)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"报告已写入 {REPORT_PATH}")


if __name__ == "__main__":
    main()
