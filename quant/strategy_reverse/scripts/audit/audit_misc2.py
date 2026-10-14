import io, sys
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
SCRIPTS = Path(r"D:\Code\Projects\vnpy\quant\strategy_reverse\scripts")
sys.path.insert(0, str(SCRIPTS))
import backtest_dual_filtered  # 借其头部引导恢复项目根（vnpy 包路径）
import backtest_dual as bd
data = {c: bd.load_hl_1s(c) for c in bd.COINS}
tot = 0
for c in bd.COINS:
    iv = bd.build_intents(bd.resample_1m(data[c]))
    tot += len(iv)
    longs = sum(1 for i in iv if i["side"] == bd.Side.LONG)
    print(f"[dual intents] {c}: {len(iv)} (long {longs} / short {len(iv)-longs})")
print(f"[dual intents] 合计 {tot}，随机对照按 178/178 均分（对齐口径=仅总数）")
