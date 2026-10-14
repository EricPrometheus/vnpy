# 复跑双层回测三行对照（不调用 main，不写报告）
import io, sys
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
SCRIPTS = Path(r"D:\Code\Projects\vnpy\quant\strategy_reverse\scripts")
for p in (str(SCRIPTS),): 
    if p not in sys.path: sys.path.insert(0, p)

import backtest_dual_filtered as bdf
import backtest_dual as bd

liq = bdf.load_liquidation_events()
cluster_ends = {c: bdf.build_cluster_ends(liq[c], bdf.FILTER_K, bdf.FILTER_W_SEC) for c in bdf.ANALYSIS_COINS}
for c in bdf.ANALYSIS_COINS:
    print(f"clusters {c}: {len(cluster_ends[c])}")

s_dual = bd.run("dual", bd.LEVERAGE_BASE)
per_coin = {}
print(f"[dual] intents={s_dual.intent_count} fills={s_dual.trades} ({s_dual.fills_per_hour:.2f}/h) "
      f"win={s_dual.win_rate:.1f}% net={s_dual.net_pnl:+,.0f} liq={s_dual.liquidations} "
      f"wealth={s_dual.final_wealth:,.0f} pocket={s_dual.pocket:.0f} expired={s_dual.expired_intents}")

s_filt, gate = bdf.run_with_filter(cluster_ends, bd.LEVERAGE_BASE)
print(f"[filt] intents={s_filt.intent_count} fills={s_filt.trades} ({s_filt.fills_per_hour:.2f}/h) "
      f"win={s_filt.win_rate:.1f}% net={s_filt.net_pnl:+,.0f} liq={s_filt.liquidations} "
      f"wealth={s_filt.final_wealth:,.0f} pocket={s_filt.pocket:.0f} expired={s_filt.expired_intents} "
      f"gate blocked={gate.blocked} allowed={gate.allowed}")

s_rand = bd.run("random", bd.LEVERAGE_BASE, n_random_intents=s_dual.intent_count)
print(f"[rand] intents={s_rand.intent_count} fills={s_rand.trades} ({s_rand.fills_per_hour:.2f}/h) "
      f"win={s_rand.win_rate:.1f}% net={s_rand.net_pnl:+,.0f} liq={s_rand.liquidations} "
      f"wealth={s_rand.final_wealth:,.0f} pocket={s_rand.pocket:.0f} expired={s_rand.expired_intents}")

print(f"[算术] 单笔期望 dual={s_dual.net_pnl/s_dual.trades:.1f} filt={s_filt.net_pnl/max(s_filt.trades,1):.1f} "
      f"rand={s_rand.net_pnl/s_rand.trades:.1f}")
print(f"[漏斗] dual expired+fills={s_dual.expired_intents+s_dual.trades} vs intents={s_dual.intent_count}")
print(f"[漏斗] filt expired+fills={s_filt.expired_intents+s_filt.trades} vs intents={s_filt.intent_count}")
print(f"[对照意图同约束] 随机对照每币意图数 = {s_rand.intent_count}//2, 双层版意图是否按币均匀未知，仅总对齐")
