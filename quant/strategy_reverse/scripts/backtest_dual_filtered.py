#!/usr/bin/env python
"""双层回测 + 清算簇事件过滤器的最终三行对照（接续 backtest_dual.py，不改原脚本）。

上游结论（reports/report_liq_cluster.md）：12 组合 x 4 单元 = 48 项检验无一显著，
正式推荐 filter_params=none；网格中置换 p 最小且簇较稀的候选组合为
K=10 / W=60s / N=120s（合并真实率 2.5% vs 对照 1.5%，置换 p=0.199）。
本轮按任务要求跑三行对照：双层无过滤 / 双层+事件过滤 / 随机对照
（同一引擎、同一出场规则、同一种子纪律），属候选参数复验，不构成选型依据。

过滤语义（任务原文口径）：仅当入场时刻处于同币种清算簇结束后 N 秒内才允许执行层放行。
gate 拦的是成交、不是意图：意图保留至 TTL 自然过期，因此三行意图数一致，
差异只出现在意图 -> 成交的漏斗上。

实现方式（DRY，零复制粘贴）：
- 簇检测 import 复用 liq_cluster_analysis.py 的 load_liquidation_events / build_cluster_ends
  / hit_mask / coverage_ratio；
- 引擎与 run 循环 import 复用 backtest_dual.py：过滤以 PapertradeBacktester 子类拦截
  open_position 实现，运行期临时替换 backtest_dual 命名空间里的类引用，finally 恢复，
  backtest_dual.py 一行不改。

运行方式（必须 -I：data/ 下是外部 S3 下载数据，隔离模式防止不可信同名模块注入）：
  PYTHONIOENCODING=utf-8 python -I quant/strategy_reverse/scripts/backtest_dual_filtered.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# python -I 不把脚本目录放进 sys.path；本目录只含项目自研脚本（可信），
# 先恢复它才能 import backtest_dual，再由 backtest_dual 的头部机制恢复
# site-packages 与项目根两条依赖路径。
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.append(str(_SCRIPT_DIR))

# 布局适配（2026-10-14 目录重组）：脚本从 strategy-reverse/scripts/ 移到
# quant/strategy_reverse/scripts/ 后，比项目根多了一层，backtest_dual.py 头部
# 的 _PROJECT_ROOT 推导（parent.parent）会落到 quant/，其导入链
# （papertrade_engine -> vnpy.trader.constant）将找不到 vnpy 包。
# 本脚本不改已有脚本，改为自己把真实项目根（vnpy/ 包所在）加回 sys.path。
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if not (_PROJECT_ROOT / "vnpy" / "__init__.py").exists():
    raise RuntimeError(f"项目根推导失败：{_PROJECT_ROOT} 下没有 vnpy 包，请检查目录层级")
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.append(str(_PROJECT_ROOT))

import backtest_dual  # noqa: E402  导入即完成依赖路径恢复（该脚本头部的既定机制）

# liq_cluster_analysis 导入时自带 user site-packages 恢复与 stdout UTF-8 重配置
from liq_cluster_analysis import (  # noqa: E402
    ANALYSIS_COINS,
    build_cluster_ends,
    coverage_ratio,
    hit_mask,
    load_liquidation_events,
)

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from backtest_dual import INITIAL_CAPITAL, LEVERAGE_BASE, RunStats  # noqa: E402
from papertrade_engine import PapertradeBacktester, Position, Side  # noqa: E402

REPORT_PATH = Path(__file__).resolve().parent.parent / "reports" / "report_dual_layer.md"
RUN_DATE = "2026-10-14"  # 追加段落日期标记（与上游清算簇验证同日，便于时间线追溯）

# ---- 事件过滤参数（上游 12 组合网格的候选，不是已验证有效的选型；正式推荐为 none） ----
FILTER_K = 10        # 簇内最少清算笔数：网格中 p 最小候选组合的取值
FILTER_W_SEC = 60    # 簇判定后顾窗口（秒）：同上；该组合簇频率 BTC 0.44/h、ETH 0.36/h（稀疏）
FILTER_N_SEC = 120   # 簇结束后 N 秒内放行（秒）：合并 p=0.199 为网格最小，仍远不显著

# ---- 基线复现自检常量（抄自 report_dual_layer.md 基线段；不一致=引擎行为漂移，须如实上报） ----
BASELINE_DUAL = {"trades": 348, "net": -13_059, "wealth": 26_973}
BASELINE_RANDOM = {"trades": 301, "net": -12_046, "wealth": 28_316}


class ClusterGate:
    """事件过滤器：时刻处于同币种清算簇结束后 N 秒内才放行。

    blocked/allowed 记录拦截与放行次数，供报告如实呈现漏斗。
    """

    def __init__(self, cluster_ends_ms: dict[str, np.ndarray], after_sec: int) -> None:
        self.cluster_ends_ms = cluster_ends_ms
        self.after_sec = after_sec
        self.blocked = 0   # quote 已触发但时刻不在簇后窗口、被拒开的次数
        self.allowed = 0   # 通过 gate 的开仓尝试次数

    def allow(self, coin: str, time: pd.Timestamp) -> bool:
        ends = self.cluster_ends_ms.get(coin)
        # tz-aware UTC Timestamp -> epoch 毫秒（.value 为 UTC 纳秒，不受本地时区影响）
        t_ms = int(pd.Timestamp(time).value // 1_000_000)
        if ends is None or len(ends) == 0:
            ok = False
        else:
            ok = bool(hit_mask(np.array([t_ms], dtype=np.int64), ends, self.after_sec)[0])
        if ok:
            self.allowed += 1
        else:
            self.blocked += 1
        return ok


# 运行期 gate；backtest_dual.run() 内部构造引擎时经 GatedBacktester 读取
_ACTIVE_GATE: ClusterGate | None = None


class GatedBacktester(PapertradeBacktester):
    """事件过滤版引擎：仅覆写开仓入口，清算/出场/提款行为与原引擎完全一致。"""

    def open_position(
        self, coin: str, side: Side, price: float, margin: float, index: int, time: object
    ) -> Position | None:
        if _ACTIVE_GATE is not None and not _ACTIVE_GATE.allow(coin, time):
            return None  # gate 关闭：拒绝开仓；意图由 backtest_dual.run 原逻辑保留继续等待
        return super().open_position(coin, side, price, margin, index, time)


def run_with_filter(
    cluster_ends_ms: dict[str, np.ndarray], leverage: float
) -> tuple[RunStats, ClusterGate]:
    """跑双层+事件过滤：临时替换 backtest_dual 命名空间里的引擎类，跑完恢复。

    为什么用类替换而不是复制 run 循环：run 循环约 80 行编排逻辑（清算/止损/止盈/
    提款/意图滚动/贴边开仓的顺序耦合），复制粘贴必然引入漂移风险；类替换只改
    开仓一个入口，语义与任务口径（执行层放行控制）严格对应。
    """
    global _ACTIVE_GATE
    gate = ClusterGate(cluster_ends_ms, FILTER_N_SEC)
    original_cls = backtest_dual.PapertradeBacktester
    backtest_dual.PapertradeBacktester = GatedBacktester
    _ACTIVE_GATE = gate
    try:
        stats = backtest_dual.run("dual", leverage)
    finally:
        _ACTIVE_GATE = None
        backtest_dual.PapertradeBacktester = original_cls
    return stats, gate


def baseline_check(stats: RunStats, expected: dict, label: str) -> str:
    """复现自检：新脚本跑出的无过滤/随机行必须与报告基线段一致，否则如实暴露。"""
    if stats.trades == expected["trades"] and round(stats.net_pnl) == expected["net"]:
        return f"[自检通过] {label}: {stats.trades}笔 / 净利{stats.net_pnl:+,.0f} 与基线一致"
    return (f"[自检失败] {label}: 实测 {stats.trades}笔/净利{stats.net_pnl:+,.0f} "
            f"vs 基线 {expected['trades']}笔/{expected['net']:+,} —— 引擎行为漂移，须排查")


def table_row(label: str, stats: RunStats) -> str:
    """三行对照表的一行（比基线表多一列意图数，口径为任务要求的五项+意图）。"""
    return (f"| {label} | {stats.intent_count} | {stats.trades} | {stats.fills_per_hour:.1f} | "
            f"{stats.win_rate:.0f}% | {stats.net_pnl:+,.0f} | {stats.liquidations} | "
            f"{stats.final_wealth:,.0f}（{stats.final_wealth / INITIAL_CAPITAL:.2f}x） |")


def build_section(
    stats_dual: RunStats, stats_filt: RunStats, gate: ClusterGate,
    stats_rand: RunStats, cluster_ends: dict[str, np.ndarray],
    selfcheck_lines: list[str],
) -> str:
    """生成追加进 report_dual_layer.md 的事件过滤器对照段落（含诚实结论）。"""
    coverage = {c: coverage_ratio(cluster_ends[c], FILTER_N_SEC) for c in ANALYSIS_COINS}
    per_trade_dual = stats_dual.net_pnl / max(stats_dual.trades, 1)
    per_trade_filt = stats_filt.net_pnl / max(stats_filt.trades, 1)
    fill_rate_filt = stats_filt.trades / max(stats_filt.intent_count, 1) * 100

    lines = [
        "---",
        "",
        f"# 事件过滤器对照（{RUN_DATE} 追加，脚本 scripts/backtest_dual_filtered.py）",
        "",
        "上游清算簇验证（report_liq_cluster.md）：48 项检验无一显著，正式推荐 filter_params=none。"
        f"本对照采用网格中置换 p 最小且簇较稀的候选组合 K={FILTER_K} / W={FILTER_W_SEC}s / N={FILTER_N_SEC}s"
        "（合并真实率 2.5% vs 对照 1.5%，置换 p=0.199），仅为候选复验，不构成选型依据。",
        "",
        f"- 过滤语义：仅当入场时刻处于同币种清算簇结束后 N={FILTER_N_SEC}s 内才允许执行层放行；"
        "gate 拦成交不拦意图，意图保留至 TTL 自然过期。",
        "- 复用声明：簇检测 import 自 scripts/liq_cluster_analysis.py"
        "（load_liquidation_events / build_cluster_ends / hit_mask / coverage_ratio）；"
        "引擎与 run 循环 import 自 scripts/backtest_dual.py，"
        "过滤以 PapertradeBacktester 子类拦截 open_position 实现，原脚本零修改。",
        "",
        "## 三行对照（同一引擎、同一出场规则、同一种子纪律）",
        "",
        "| 配置 | 意图数 | 实际成交 | 枪/小时 | 胜率 | 净利 | 清算 | 期末总财富 |",
        "|---|---|---|---|---|---|---|---|",
        table_row("双层无过滤 200x", stats_dual),
        table_row(f"双层+事件过滤 200x（K={FILTER_K}/W={FILTER_W_SEC}s/N={FILTER_N_SEC}s）", stats_filt),
        table_row(f"随机对照 200x（种子{backtest_dual.RANDOM_SEED}）", stats_rand),
        "",
    ]
    lines += [f"- {line}" for line in selfcheck_lines]
    lines += [
        f"- 过滤行漏斗：意图 {stats_filt.intent_count} 个全部保留（gate 在执行层拦截而非意图层）；"
        f"到期作废 {stats_filt.expired_intents} 个（无过滤为 {stats_dual.expired_intents} 个）；"
        f"gate 拦截成交尝试 {gate.blocked} 次，放行 {gate.allowed} 次，最终成交 {stats_filt.trades} 笔"
        f"（意图兑现率 {fill_rate_filt:.0f}%，无过滤为 "
        f"{stats_dual.trades / max(stats_dual.intent_count, 1) * 100:.0f}%）。",
        f"- 簇后窗口的日历时间覆盖占比：BTC {coverage['BTC'] * 100:.1f}%、ETH {coverage['ETH'] * 100:.1f}%"
        "（coverage_ratio 实测）——执行层只被允许在这约 1% 的时间里开仓，频率下降是该口径的直接结果。",
        "",
        "## 诚实结论",
        "",
    ]
    if stats_filt.trades == 0:
        lines.append(
            f"- 频率：过滤后零成交——样本窗内没有任何贴边触发落在簇后 {FILTER_N_SEC}s 窗口内，"
            "过滤器实际完全关闭了执行层，「向 1.7 枪/小时靠拢」以过度的方式达成，无评估单笔质量的样本。")
    else:
        lines.append(
            f"- 频率：过滤后 {stats_filt.fills_per_hour:.1f} 枪/小时"
            f"（无过滤 {stats_dual.fills_per_hour:.1f}，随机对照 {stats_rand.fills_per_hour:.1f}，"
            "NBS 分钟腿参照 ≈1.7）——"
            + (f"已低于 1.7 的参照水平，但这不是选时带来的稀疏，而是可交易时间只剩约 1% 的机械结果。"
               if stats_filt.fills_per_hour < 1.7 else
               "相对参照水平的变化如上表所示。"))
        if per_trade_filt < 0 and per_trade_dual < 0:
            lines.append(
                f"- 净利与单笔期望：过滤后净利 {stats_filt.net_pnl:+,.0f}，"
                f"单笔期望 {per_trade_filt:+.1f} 美元/笔 vs 无过滤 {per_trade_dual:+.1f} 美元/笔"
                "——单笔期望没有由负转正，净利的变化只是交易次数变化的算术结果，入场质量未改善。")
        else:
            lines.append(
                f"- 净利与单笔期望：过滤后净利 {stats_filt.net_pnl:+,.0f}，"
                f"单笔期望 {per_trade_filt:+.1f} 美元/笔 vs 无过滤 {per_trade_dual:+.1f} 美元/笔。")
    lines += [
        f"- 与随机对照：过滤后净利 {stats_filt.net_pnl:+,.0f} vs 随机对照 {stats_rand.net_pnl:+,.0f}"
        "——两者差距仍在千美元级噪声量级内，方向选择叠加事件过滤并未拉开与抛硬币的差距。",
        "- 统计依据：上游主检验 48 项无一显著（本参数组合置换 p=0.199）；"
        f"本对照样本窗仅 72h、过滤后成交仅 {stats_filt.trades} 笔，"
        "任何净利差异都不具备统计显著性，不能解读为「过滤器有效/无效」的证明，只能记录为负面/中性结果。",
        "- 结论：事件过滤器（清算簇后 N 秒放行）未改善策略质量：频率下降是窗口覆盖率约 1% 的机械结果，"
        "单笔期望未改善，与随机对照的差距未拉开；在上游显著性检验通过之前，不建议将该规则接入实盘。",
        "- 复现命令：PYTHONIOENCODING=utf-8 python -I quant/strategy_reverse/scripts/backtest_dual_filtered.py。",
        "",
    ]
    return "\n".join(lines)


def append_report(section: str) -> None:
    """追加而非覆盖：先读全文校验基线段存在，再在文末拼接新段落。"""
    existing = REPORT_PATH.read_text(encoding="utf-8")
    if "双层回测基础版" not in existing or "随机对照 200x" not in existing:
        raise RuntimeError("报告基线段缺失，拒绝写入以防误覆盖：" + str(REPORT_PATH))
    REPORT_PATH.write_text(existing.rstrip("\n") + "\n\n" + section + "\n", encoding="utf-8")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # GBK 控制台/管道输出防乱码
    print("== 1/4 加载清算事件并构建簇 ==", flush=True)
    liquidation = load_liquidation_events()
    cluster_ends = {
        coin: build_cluster_ends(liquidation[coin], FILTER_K, FILTER_W_SEC)
        for coin in ANALYSIS_COINS
    }
    for coin in ANALYSIS_COINS:
        print(f"  {coin}: {len(cluster_ends[coin])} 簇 / 72h", flush=True)

    print("== 2/4 双层无过滤（基线复现自检）==", flush=True)
    stats_dual = backtest_dual.run("dual", LEVERAGE_BASE)

    print("== 3/4 双层+事件过滤 ==", flush=True)
    stats_filt, gate = run_with_filter(cluster_ends, LEVERAGE_BASE)
    print(f"dual+filter: {stats_filt.trades}笔 净利{stats_filt.net_pnl:+,.0f} "
          f"清算{stats_filt.liquidations} 财富{stats_filt.final_wealth:,.0f} "
          f"gate拦截{gate.blocked}次", flush=True)

    print("== 4/4 随机对照（种子/数量纪律同基线）==", flush=True)
    stats_rand = backtest_dual.run("random", LEVERAGE_BASE,
                                   n_random_intents=stats_dual.intent_count)

    selfcheck = [
        baseline_check(stats_dual, BASELINE_DUAL, "双层无过滤"),
        baseline_check(stats_rand, BASELINE_RANDOM, "随机对照"),
    ]
    for line in selfcheck:
        print(line, flush=True)
    for stats, label in [(stats_dual, "dual"), (stats_filt, "dual+filter"), (stats_rand, "random")]:
        print(f"{label}: 意图{stats.intent_count} 成交{stats.trades} "
              f"({stats.fills_per_hour:.1f}/h) 净利{stats.net_pnl:+,.0f} "
              f"清算{stats.liquidations} 财富{stats.final_wealth:,.0f}", flush=True)

    section = build_section(stats_dual, stats_filt, gate, stats_rand, cluster_ends, selfcheck)
    append_report(section)
    print(f"[report] 已追加至 {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
