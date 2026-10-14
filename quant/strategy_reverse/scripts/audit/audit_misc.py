import io, json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import site
us = site.getusersitepackages()
if us and us not in sys.path: sys.path.insert(0, us)

BASE = Path(r"D:\Code\Projects\vnpy\quant\strategy_reverse")
S0 = int(datetime(2026,10,10,tzinfo=timezone.utc).timestamp()*1000)
S1 = int(datetime(2026,10,13,tzinfo=timezone.utc).timestamp()*1000)

raw = json.loads((BASE/"data"/"trades_acc9_0x8d3ddfeb.json").read_text(encoding="utf-8"))
print("acc9 json 字段:", sorted(raw[0].keys()))
def ms(x): return int(datetime.fromisoformat(x.replace("Z","+00:00")).timestamp()*1000)
open_in = [t for t in raw if S0 <= ms(t["openedAt"]) < S1]
print(f"acc9: openedAt 在窗内 {len(open_in)} / 共 {len(raw)}")
for key in ("closedAt","createdAt","updatedAt"):
    if key in raw[0]:
        n = sum(1 for t in raw if S0 <= ms(t[key]) < S1)
        print(f"  {key} 在窗内: {n}")
# 若有 fills 子结构
if "fills" in raw[0]:
    tot = sum(len(t.get("fills",[])) for t in open_in)
    print(f"  窗内 openedAt 记录的 fills 条数: {tot}")

# 双层意图的每币分布
SCRIPTS = Path(r"D:\Code\Projects\vnpy\quant\strategy_reverse\scripts")
sys.path.insert(0, str(SCRIPTS))
import backtest_dual as bd
data = {c: bd.load_hl_1s(c) for c in bd.COINS}
for c in bd.COINS:
    iv = bd.build_intents(bd.resample_1m(data[c]))
    longs = sum(1 for i in iv if i["side"] == bd.Side.LONG)
    print(f"[dual intents] {c}: {len(iv)} (long {longs} / short {len(iv)-longs})")
