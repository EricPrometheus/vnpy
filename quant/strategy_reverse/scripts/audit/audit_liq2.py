# 独立审计 v2：修正并簇规则（相邻标记事件间隔）与币种掩码
import io, json, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import site
us = site.getusersitepackages()
if us and us not in sys.path: sys.path.insert(0, us)
import numpy as np
import pyarrow as pa, pyarrow.compute as pc, pyarrow.dataset as ds, pyarrow.parquet as pq
from scipy import stats

BASE = Path(r"D:\Code\Projects\vnpy\quant\strategy_reverse")
HL = BASE/"data"/"hl"
SPAN_START = int(datetime(2026,10,10,tzinfo=timezone.utc).timestamp()*1000)
SPAN_END   = int(datetime(2026,10,13,tzinfo=timezone.utc).timestamp()*1000)
HOURS = (SPAN_END-SPAN_START)/3.6e6

files = {"acc9":"trades_acc9_0x8d3ddfeb.json","NBS":"trades_NBS_3.json","acc6":"trades_acc6_0x99460c6b.json"}
acc = {}
for name, fn in files.items():
    raw = json.loads((BASE/"data"/fn).read_text(encoding="utf-8"))
    rows = sorted((int(datetime.fromisoformat(t["openedAt"].replace("Z","+00:00")).timestamp()*1000), t["market"])
                  for t in raw if SPAN_START <= int(datetime.fromisoformat(t["openedAt"].replace("Z","+00:00")).timestamp()*1000) < SPAN_END)
    acc[name] = rows
merged = sorted(acc["acc9"]+acc["NBS"]+acc["acc6"])

liq = {"BTC": [], "ETH": []}
for day in ("2026-10-10","2026-10-11","2026-10-12"):
    tb = pq.read_table(HL/f"fills_{day}.parquet", columns=["coin","timestamp"],
                       filters=(ds.field("is_liquidation") == True))
    coins = tb.column("coin").to_numpy()
    ts = pc.cast(tb.column("timestamp"), pa.int64()).to_numpy()
    for c in ("BTC","ETH"): liq[c].append(np.sort(ts[coins==c]))
liq = {k: np.concatenate(v) for k, v in liq.items()}

def clusters(xs, K, W):
    ms = W*1000
    left = np.searchsorted(xs, xs-ms, side="left")
    right = np.searchsorted(xs, xs, side="right")
    marked = xs[(right-left) >= K]
    ends, prev = [], -1
    for t in marked:
        if prev >= 0 and t - prev <= ms: ends[-1] = t   # 相邻标记事件间隔<=W 并簇
        else: ends.append(int(t))
        prev = t
    return np.asarray(ends, dtype=np.int64)

cc = {}
for (K,W),exp in {(10,30):(38,30),(10,60):(32,26),(50,30):(15,7),(50,60):(16,7)}.items():
    cb, ce = clusters(liq["BTC"],K,W), clusters(liq["ETH"],K,W)
    cc[(K,W)] = {"BTC":cb,"ETH":ce}
    st = "OK" if (len(cb),len(ce))==exp else "MISMATCH"
    print(f"[clusters] K={K} W={W}: BTC={len(cb)} ETH={len(ce)} 报告={exp} {st}")

def coverage(ends, N):
    Nms=N*1000
    ivs = sorted((max(int(e),SPAN_START), min(int(e)+Nms,SPAN_END)) for e in ends)
    tot, cur = 0, SPAN_START
    for lo, hi in ivs:
        if hi <= cur: continue
        tot += hi - max(lo, cur); cur = hi
    return tot/(SPAN_END-SPAN_START)

def hits(tms, coin, K, W, N):
    ends = cc[(K,W)][coin]
    if len(ends)==0 or len(tms)==0: return 0
    idx = np.searchsorted(ends, tms, side="right")-1
    ok = idx >= 0
    return int(np.sum((tms[ok]-ends[idx[ok]]) <= N*1000))

m_ms = np.array([t for t,_ in merged], dtype=np.int64)
m_coin = np.array([c for _,c in merged])
print(f"[coverage] K10/W60/N120 BTC={coverage(cc[(10,60)]['BTC'],120)*100:.2f}% ETH={coverage(cc[(10,60)]['ETH'],120)*100:.2f}%")
rep = {(10,30,30):1,(10,30,60):3,(10,30,120):5,(10,60,30):1,(10,60,60):3,(10,60,120):5,
       (50,30,30):0,(50,30,60):0,(50,30,120):1,(50,60,30):0,(50,60,60):0,(50,60,120):2}
all_ok = True
for key, exp in sorted(rep.items()):
    K,W,N = key
    h = sum(hits(m_ms[m_coin==c], c, K, W, N) for c in ("BTC","ETH"))
    ok = "OK" if h==exp else "MISMATCH"
    all_ok &= (h==exp)
    print(f"[merged hits] {key}: {h}/200 报告={exp} {ok}")
print("merged 全表:", "全部一致" if all_ok else "存在不一致")

# 独立置换（不同种子2000轮）merged K10/W60/N120
rng = np.random.default_rng(987654321)
lo_s, hi_s = m_ms.min(), m_ms.max()
ge = np.zeros(2000, dtype=int)
for r in range(2000):
    rand = rng.integers(lo_s, hi_s+1, size=200, dtype=np.int64)
    ge[r] = sum(hits(rand[m_coin==c], c, 10, 60, 120) for c in ("BTC","ETH"))
print(f"[perm indep] merged K10/W60/N120: ctrl_mean={ge.mean()/200:.4f} 报告0.0154, "
      f"p={(np.sum(ge>=5)+1)/2001:.3f} 报告0.199（种子不同允许浮动）")

# acc9 与 binom
a9 = np.array([t for t,_ in acc["acc9"]], dtype=np.int64)
a9c = np.array([c for _,c in acc["acc9"]])
h9 = sum(hits(a9[a9c==c], c, 10, 30, 120) for c in ("BTC","ETH"))
print(f"[acc9 hits] K10/W30/N120: {h9}/66 报告=4")
for name, tms, cn, key, n, h in [
    ("acc9 K10/W30/N120", a9, a9c, (10,30,120), 66, h9),
    ("merged K10/W60/N120", m_ms, m_coin, (10,60,120), 200, rep[(10,60,120)])]:
    sp = Counter(cn.tolist())
    base = sum(sp[c]*coverage(cc[(key[0],key[1])][c], key[2]) for c in ("BTC","ETH"))/n
    p = stats.binomtest(h, n, base, alternative="greater").pvalue
    print(f"[binom indep] {name}: baseline={base*100:.2f}% p={p:.3f}")
