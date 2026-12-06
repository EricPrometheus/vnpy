from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.borders import Side as BorderSide

OUTPUT_PATH = Path("papertrade-不对称影响折减计算示例.xlsx")

HDR_FILL = PatternFill("solid", fgColor="1F4E78")
HDR_FONT = Font(color="FFFFFF", bold=True)
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")   # 黄色 = 可以改的输入
NOTE_FILL = PatternFill("solid", fgColor="EDEDED")    # 灰色 = 说明行/列
THIN = BorderSide(style="thin", color="B0B0B0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def style_header(row) -> None:
    for cell in row:
        cell.fill = HDR_FILL
        cell.font = HDR_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER


def set_widths(ws, widths: dict[str, float]) -> None:
    for column, width in widths.items():
        ws.column_dimensions[column].width = width


def label_cell(ws, cell_ref: str, text: str) -> None:
    c = ws[cell_ref]
    c.value = text
    c.fill = NOTE_FILL
    c.font = Font(italic=True, color="555555")
    c.alignment = Alignment(vertical="top", wrap_text=True)


# ---------------------------------------------------------------- 参数页
def create_params_sheet(wb: Workbook) -> None:
    ws = wb.active
    ws.title = "参数"

    # 行号固定约定（其余工作表的跨表引用依赖它，不可改动）：
    # B2 baseRate / B3 rateMultiplier / B4 referenceNotional / B5 winFeeRate /
    # B6 deadbandBps / B7 deadbandMove / B8 defaultNotional / B11 BTC / B12 ETH
    rows = [
        ("参数（黄色格可修改，全表联动）", "值", "单位", "它是什么（不省略版）"),
        ("baseRate", 0.10, "小数(10%)", "基础折减率。无论你赚多大，折减系数 scale 最高只能到 1−10%=90%，也就是说赢再多最多拿走盈利的九成（还没算 2% 费）"),
        ("rateMultiplier", 15000, "无量纲", "term1 的分母因子。它越大，term1 越小，小额波动的惩罚越轻。官方上线值 15000"),
        ("referenceNotional", 100000, "美元", "固定参考名义价值 $10 万。Rollbit 原版公式这里放的是你自己的仓位大小（仓位越大扣越多）；Papertrade 把它固定成常数，所以折减比例与你的仓位大小无关"),
        ("winFeeRate", 0.02, "小数(2%)", "盈利费率。注意：收在『折减后』的盈利上，不是原始盈利上。这 2% 一半给 PAPER 质押者、一半给开发方"),
        ("deadbandBps", 0.2, "bps(基点)", "抖动保护死区。1 bps = 0.01%，所以 0.2 bps = 0.002%"),
        ("deadbandMove", "=B6/10000", "小数", "上一行换算成小数：0.2/10000 = 0.00002。盈利的波动幅度先减掉它再计算"),
        ("defaultNotional", 100000, "美元", "样例默认名义价值（= 保证金 $100 × 1000 倍杠杆）。可在样例表里改"),
    ]
    # 从第 1 行开始显式写入（不用 append，保证行号与约定一致）
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row, start=1):
            ws.cell(i, j, v)
    style_header(ws[1])
    for r in range(2, 9):
        ws.cell(r, 2).fill = INPUT_FILL
        ws.cell(r, 2).border = BORDER
    ws["B2"].number_format = "0.00%"
    ws["B5"].number_format = "0.00%"
    ws["B6"].number_format = "0.0"
    ws["B4"].number_format = "$#,##0"
    ws["B8"].number_format = "$#,##0"

    assets = [
        ("资产", "positionMultiplier", "单位", "它是什么"),
        ("BTC", 814.598, "无量纲", "BTC 的校准系数，只影响 term2。它越大 term2 越小，同幅度波动下 BTC 折减比 ETH 轻"),
        ("ETH", 483.979, "无量纲", "ETH 的校准系数，官方上线值"),
    ]
    for i, row in enumerate(assets, start=10):
        for j, v in enumerate(row, start=1):
            ws.cell(i, j, v)
    style_header(ws[10])
    for r in (11, 12):
        ws.cell(r, 2).fill = INPUT_FILL
        ws.cell(r, 2).border = BORDER

    # 单位与概念换算区（此前省略、现在全部写明）
    ws["A14"] = "② 单位与概念换算（公式里每个量的含义）"
    ws["A14"].font = Font(bold=True, size=13)
    ws["A14"].font = Font(bold=True, size=13)
    conv = [
        ("名称", "公式/换算", "举例"),
        ("bps（基点）", "1 bps = 0.01% = 0.0001（小数）", "0.2 bps = 0.002% = 0.00002"),
        ("move（波动幅度）", "|出场价 − 入场价| ÷ 入场价，用小数表示", "100,000 涨到 100,500 → move = 500/100000 = 0.005 = 0.5%"),
        ("名义价值 notional", "保证金 × 杠杆", "$100 保证金 × 1000 倍 = $100,000 名义价值"),
        ("deadband（价格形式）", "入场价 ÷ 50000 = 入场价 × 0.00002", "入场 $100,000 → deadband = $2。两种写法完全等价"),
        ("盈利归零条件", "rawMove − 0.00002 ≤ 0，即波动 < 0.2 bps", "涨了不足 0.002% → 盈利按 0 算，拿回本金"),
        ("亏损侧", "不经过以上任何公式", "亏损平仓只亏亏损本身，没有折减、没有 2% 费"),
    ]
    start = 15
    for i, row in enumerate(conv):
        for j, v in enumerate(row):
            ws.cell(start + i, 1 + j, v)
        if i == 0:
            style_header(ws[start])
    set_widths(ws, {"A": 22, "B": 40, "C": 16, "D": 95})
    for r in range(15, 22):
        ws.cell(r, 3).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 2).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"


# ---------------------------------------------------------------- 逐步手算页
def create_walkthrough_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("逐步手算演示")

    ws["A1"] = "② 单例逐步手算：一个盈利平仓从头算到尾（改黄色格，右侧全程联动）"
    ws["A1"].font = Font(bold=True, size=13)

    inputs = [
        ("入场价 entry", 100000, "开仓瞬间 Hyperliquid 订单簿 BBO 中间价"),
        ("保证金 margin", 100, "你投入的本金"),
        ("杠杆 leverage", 1000, "官方上限 1000 倍"),
        ("名义 notional", "=B4*B5", "保证金 × 杠杆 = 实际头寸大小"),
        ("价格波动 move", 0.005, "0.5%，用小数填。想试 1% 就改成 0.01"),
    ]
    for i, (name, val, note) in enumerate(inputs, start=3):
        ws.cell(i, 1, name)
        ws.cell(i, 2, val)
        ws.cell(i, 3, note)
        ws.cell(i, 2).fill = INPUT_FILL
        ws.cell(i, 2).border = BORDER
    ws["B7"].number_format = "0.000%"
    ws["B6"].number_format = "$#,##0"
    ws["B3"].number_format = "$#,##0"

    ws["A9"] = "每一步：『字母公式』→『代入本例数字』→『结果』"
    ws["A9"].font = Font(bold=True, size=12)

    headers = ["步骤", "在做什么", "字母公式", "代入本例数字", "结果", "说明"]
    for j, h in enumerate(headers, start=1):
        ws.cell(10, j, h)
    style_header(ws[10])

    # 引用：B3 entry / B4 margin / B5 leverage / B6 notional / B7 move
    steps = [
        ("原始盈利", "rawPnl = notional × move",
         "= $100,000 × 0.005", "=B6*B7",
         "还没扣任何东西的账面盈利"),
        ("deadband 的价格形式", "deadband$ = entry ÷ 50000",
         "= 100,000 ÷ 50000", "=B3/50000",
         "等价说法：0.2 bps 对应的价格偏移"),
        ("deadband 的 move 形式", "deadbandMove = 0.2 bps = 0.2/10000",
         "= 0.00002", "=参数!B7",
         "与上一行等价：$2 ÷ $100,000 = 0.00002"),
        ("扣死区后的波动", "effMove = move − deadbandMove",
         "= 0.005 − 0.00002", "=B7-参数!B7",
         "官方规定：盈利按『出场价差 0.2bps』折算"),
        ("扣死区后的盈利", "effPnl = notional × effMove",
         "= $100,000 × 0.00498", "=B6*(B7-参数!B7)",
         "若上一步 ≤0，盈利直接归零（不亏不赚）"),
        ("term1", "term1 = 1 ÷ (effMove × rateMultiplier)",
         "= 1 ÷ (0.00498 × 15000)", "=1/((B7-参数!B7)*参数!B3)",
         "纯波动项：波动越小它越大"),
        ("term2", "term2 = refNotional ÷ (10⁶ × effMove × posMult)",
         "= 100,000 ÷ (10⁶×0.00498×814.598)", "=参数!B4/(1000000*(B7-参数!B7)*参数!B11)",
         "10⁶=1,000,000 是合约里的固定常数；posMult=BTC 的 814.598"),
        ("折减系数 scale", "scale = (1−baseRate) ÷ (1+term1+term2)",
         "= 0.9 ÷ (1+0.0134+0.0247)", "=(1-参数!B2)/(1+G16+G17)",
         "本例保留 86.7%。move→∞ 时逼近上限 90%"),
        ("折减后盈利", "adjustedPnl = effPnl × scale",
         "= $498 × 0.867", "=G18*G19",
         "这就是『最多保留90%』那一层的结果"),
        ("2% 盈利费", "winFee = adjustedPnl × 2%",
         "= $431.78 × 0.02", "=G20*参数!B5",
         "收在折减后的盈利上，不是原始盈利"),
        ("最终到手", "到手 = adjustedPnl − winFee",
         "= $431.78 − $8.64", "=G20-G21",
         "等价于 adjustedPnl × 98%"),
        ("总扣减比例", "1 − 到手 ÷ rawPnl",
         "= 1 − 423.14/500", "=1-G22/G15",
         "本例：账面赚 $500，实际到手约 $423"),
    ]
    # E 列（第4列）代入数字是文本；F 列（第5列）结果是公式
    # 为了让公式能串起来，把每步结果放到 F 列：F15..F26；scale 行引用 F16(F term1)、F17(F term2)
    for i, (what, formula, subst, excel, note) in enumerate(steps):
        r = 15 + i
        ws.cell(r, 1, i + 1)
        ws.cell(r, 2, what)
        ws.cell(r, 3, formula)
        ws.cell(r, 4, subst)
        ws.cell(r, 6, excel)
        ws.cell(r, 7, note)
    # 修正 scale 行引用：F 列的 term1 在第 20 行(步骤6)、term2 第 21 行(步骤7)
    # 步骤行号：15 rawPnl,16 deadband$,17 deadbandMove,18 effMove,19 effPnl,
    # 20 term1,21 term2,22 scale,23 adjusted,24 fee,25 到手,26 总扣减
    ws["F22"] = "=(1-参数!B2)/(1+F20+F21)"
    ws["F23"] = "=F19*F22"
    ws["F24"] = "=F23*参数!B5"
    ws["F25"] = "=F23-F24"
    ws["F26"] = "=1-F25/F15"
    ws["F18"] = "=B7-参数!B7"
    ws["F19"] = "=B6*F18"

    for r in range(15, 27):
        for c in range(1, 8):
            ws.cell(r, c).border = BORDER
            ws.cell(r, c).alignment = Alignment(vertical="top", wrap_text=True)
        ws.cell(r, 4).fill = NOTE_FILL
    for r in (15, 19, 23, 24, 25):
        ws.cell(r, 6).number_format = "$#,##0.00"
    ws["F26"].number_format = "0.00%"
    for r in (17, 18):
        ws.cell(r, 6).number_format = "0.00000"
    for r in (20, 21, 22):
        ws.cell(r, 6).number_format = "0.000000"

    set_widths(ws, {"A": 6, "B": 20, "C": 40, "D": 34, "E": 3, "F": 14, "G": 52})
    ws.freeze_panes = "A11"


# ---------------------------------------------------------------- 样例表
def create_sample_sheet(wb: Workbook, title: str, mult_ref: str, entry_price: float) -> None:
    ws = wb.create_sheet(title)
    headers = [
        "样例(波动幅度)", "入场价", "波动move", "出场价", "名义价值",
        "原始盈利", "扣死区后move", "扣死区后盈利",
        "term1", "term2", "scale保留比例", "折减后盈利",
        "2%盈利费", "最终到手", "总扣减比例",
    ]
    ws.append(headers)
    style_header(ws[1])

    # 第二行：每列的公式文字（灰色），数据从第 3 行开始
    formula_notes = [
        "样例：七个典型波动幅度",
        "输入", "输入", "=入场×(1+move)", "=参数!B8",
        "=名义×move", "=move−0.00002", "=名义×扣死区后move",
        "=1/(move×15000)", "=100000/(10⁶×move×posMult)",
        "=0.9/(1+term1+term2)", "=扣死区后盈利×scale",
        "=折减后×2%", "=折减后×98%", "=1−到手/原始盈利",
    ]
    for j, txt in enumerate(formula_notes, start=1):
        label_cell(ws, f"{chr(64+j)}2", txt)

    moves = [0.0001, 0.0002, 0.0005, 0.001, 0.005, 0.01, 0.05]
    labels = ["0.01%（低于死区→盈利归零）", "0.02%（刚过死区）", "0.05%", "0.1%", "0.5%", "1%", "5%"]
    for index, (label, move) in enumerate(zip(labels, moves), start=3):
        ws.cell(index, 1, label)
        ws.cell(index, 2, entry_price)
        ws.cell(index, 3, move)
        ws.cell(index, 4, f"=B{index}*(1+C{index})")
        ws.cell(index, 5, "=参数!$B$8")
        ws.cell(index, 6, f"=E{index}*C{index}")
        ws.cell(index, 7, f"=MAX(C{index}-参数!$B$7,0)")
        ws.cell(index, 8, f"=E{index}*G{index}")
        ws.cell(index, 9, f"=IF(G{index}>0,1/(G{index}*参数!$B$3),0)")
        ws.cell(index, 10, f"=IF(G{index}>0,参数!$B$4/(1000000*G{index}*{mult_ref}),0)")
        ws.cell(index, 11, f"=IF(G{index}>0,(1-参数!$B$2)/(1+I{index}+J{index}),0)")
        ws.cell(index, 12, f"=H{index}*K{index}")
        ws.cell(index, 13, f"=L{index}*参数!$B$5")
        ws.cell(index, 14, f"=L{index}-M{index}")
        ws.cell(index, 15, f"=IF(F{index}>0,1-N{index}/F{index},0)")

    for row in ws.iter_rows(min_row=3, max_row=9):
        for cell in row:
            cell.border = BORDER
            if cell.column in [2, 4, 5, 6, 8, 12, 13, 14]:
                cell.number_format = "$#,##0.00"
            elif cell.column in [3, 7, 11, 15]:
                cell.number_format = "0.0000%"
            elif cell.column in [9, 10]:
                cell.number_format = "0.000000"
    for cell in ws["A3":"A9"]:
        for c in cell:
            c.alignment = Alignment(wrap_text=True)

    # 结果解读行
    ws["A11"] = "怎么读这张表："
    label_cell(ws, "A11", "怎么读这张表：")
    ws["B11"] = ("波动 0.01% 低于 0.2bps 死区 → 盈利归零；"
                 "波动越小 scale 越低（0.1% 时 BTC 只保留约 76%）；"
                 "波动越大 scale 越接近 90% 上限；最后再统一扣 2%。")
    ws["B11"].alignment = Alignment(wrap_text=True, vertical="top")

    set_widths(ws, {"A": 24, "B": 11, "C": 10, "D": 12, "E": 12, "F": 12, "G": 13,
                    "H": 13, "I": 11, "J": 11, "K": 13, "L": 13, "M": 11, "N": 12, "O": 12})
    ws.freeze_panes = "B3"


# ---------------------------------------------------------------- 公式汇总页
def create_formula_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("④公式汇总")
    lines = [
        ["#", "公式（文档原文）", "人话解释"],
        ("0", "deadband：win < entryPrice/50000 → 0", "盈利的波动小于 0.2bps（0.002%）→ 盈利直接归零，不亏不赚"),
        ("1", "effMove = move − 0.2bps", "波动幅度先砍掉 0.2bps 再往下算"),
        ("2", "term1 = 1/(effMove × 15000)", "波动惩罚项①：波动越小越大。0.5% 波动时 = 0.0134"),
        ("3", "term2 = 100000/(10⁶ × effMove × posMult)", "波动惩罚项②：来自 Rollbit 模型。posMult：BTC=814.598、ETH=483.979"),
        ("4", "scale = 0.9/(1+term1+term2)", "保留比例。波动小 → 惩罚项大 → 保留少；波动大 → 逼近 90% 上限"),
        ("5", "adjustedPnl = effPnl × scale", "『最多保留90%』就是指 scale ≤ 0.9 这一层"),
        ("6", "winFee = adjustedPnl × 2%", "盈利费收在折减后。一半给质押者一半给开发方"),
        ("7", "到手 = adjustedPnl × 98%", "最终落袋"),
        ("8", "亏损侧：不经过以上任何一步", "亏损只亏亏损本身；2% LP 侧费用从 LP 收益里扣，与你无关"),
    ]
    for i, row in enumerate(lines, start=1):
        for j, v in enumerate(row):
            ws.cell(i, 1 + j, v)
    style_header(ws[1])
    for r in range(2, len(lines) + 1):
        for c in range(1, 4):
            ws.cell(r, c).border = BORDER
            ws.cell(r, c).alignment = Alignment(wrap_text=True, vertical="top")
    ws["A11"] = "资料来源：docs.papertrade.xyz → #/how/asymmetric-impact（含上线参数）；精确实现在链上 Exchange 合约的 QueueLib.applyMarketImpact"
    label_cell(ws, "A11", ws["A11"].value)
    set_widths(ws, {"A": 5, "B": 52, "C": 78})


def main() -> None:
    wb = Workbook()
    create_params_sheet(wb)
    create_walkthrough_sheet(wb)
    create_sample_sheet(wb, "BTC样例", "参数!$B$11", 100000)
    create_sample_sheet(wb, "ETH样例", "参数!$B$12", 4000)
    create_formula_sheet(wb)
    wb.save(OUTPUT_PATH)

    loaded = load_workbook(OUTPUT_PATH, data_only=False)
    expected = {"参数", "逐步手算演示", "BTC样例", "ETH样例", "④公式汇总"}
    if set(loaded.sheetnames) != expected:
        raise RuntimeError(f"工作表不完整: {loaded.sheetnames}")

    # 手算对照：0.5% 波动样例的期望值（与逐步演示页一致）
    move, deadband = 0.005, 0.00002
    eff = move - deadband
    term1 = 1 / (eff * 15000)
    term2 = 100000 / (1_000_000 * eff * 814.598)
    scale = 0.9 / (1 + term1 + term2)
    received = 100000 * eff * scale * 0.98
    assert abs(received - 423.14) < 0.5, received
    print("自检通过：0.5% 波动到手 ≈", round(received, 2))


if __name__ == "__main__":
    main()
