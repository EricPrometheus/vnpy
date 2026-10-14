# papertrade 规则专用的事件驱动回测引擎。
# 为什么不用 vnpy 现有引擎：alpha 引擎面向因子组合调仓，经典 CTA 引擎需额外装包且费率模型固定；
# 平台的"盈利才收费 + 不对称折减 + 清算全损"必须自定义撮合会计，故复用 vnpy.trader 的
# BarData 结构自写轻量引擎（依赖最小化）。
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

from vnpy.trader.constant import Exchange, Interval
from vnpy.trader.object import BarData

# ---- 平台费率与清算参数（来源：papertrade-费率调研.md，已被四账户数据四重验证） ----
BASE_RATE: float = 0.10              # 折减公式的 baseRate
RATE_MULTIPLIER: float = 15000.0     # 折减公式 rateMultiplier
REFERENCE_NOTIONAL: float = 100_000.0  # 折减公式 referenceNotional
POSITION_MULTIPLIER: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}
WIN_FEE: float = 0.02                # 盈利费 2%
DEADBAND_NOTIONAL: float = 1.0 / 50_000.0  # deadband 0.2bps（按价格差比例）
LIQ_BUFFER_BPS: float = 0.0005       # 清算缓冲 5bps


class Side(Enum):
    """持仓方向。"""
    LONG = "long"
    SHORT = "short"


class ExitReason(Enum):
    """平仓原因（用于统计区分策略行为与清算）。"""
    STOP_LOSS = "止损"
    QUICK_TAKE = "快跑止盈"
    CHANDELIER = "吊灯止盈"
    TIMEOUT = "超时平仓"
    LIQUIDATED = "清算"
    MOMENTUM_FLIP = "动量反转"


@dataclass
class Position:
    """一笔独立的整仓仓位（平台不允许加保证金，只能整仓平）。"""
    coin: str
    side: Side
    entry_price: float
    leverage: float
    margin: float
    open_index: int          # 开仓 bar 序号
    open_time: object        # datetime
    peak_roi: float = 0.0    # 保证金收益率峰值（吊灯止盈用）

    @property
    def notional(self) -> float:
        return self.margin * self.leverage

    def roi(self, price: float) -> float:
        """当前保证金收益率（未扣费，费率在结算时按平台公式计算）。"""
        move = (price - self.entry_price) / self.entry_price
        signed = move if self.side == Side.LONG else -move
        return signed * self.leverage

    def liquidation_price(self) -> float:
        """清算价：反向偏离 1/杠杆 - 5bps 即全损。"""
        adverse = 1.0 / self.leverage - LIQ_BUFFER_BPS
        if self.side == Side.LONG:
            return self.entry_price * (1 - adverse)
        return self.entry_price * (1 + adverse)


def settle_win(coin: str, move: float, notional: float) -> tuple[float, float]:
    """盈利平仓结算：deadband → 不对称折减 → 2% 盈利费。

    返回 (净收益, 费用)。公式已由四个账户的逐笔数据回归验证（残差中位 <2%）。
    """
    price_move = move * notional                       # 原始价差收益
    gain = max(price_move - notional * DEADBAND_NOTIONAL, 0.0)  # 减 deadband
    pm = POSITION_MULTIPLIER[coin]
    denom = 1.0 + 1.0 / (move * RATE_MULTIPLIER) + REFERENCE_NOTIONAL / (
        1e6 * move * pm
    )
    scale = (1 - BASE_RATE) / denom                    # 折减系数 ≤0.9
    net_gain = gain * scale
    fee = net_gain * WIN_FEE
    return net_gain - fee, fee


class SizingManager:
    """仓位管理器：实现 report_sizing.md 交叉印证出的五条规则。

    - 单笔风险 ≤15% 权益（乘以连亏/连赢档位）
    - 连亏 ≥2 笔缩到 0.75x；连赢 ≥3 笔升档，封顶 2x
    - 权益创新高提走 ≥50% 利润（利润外移，不参与复利）
    - 总名义敞口 ≤300x 权益
    """

    RISK_PER_TRADE: float = 0.15
    LOSS_STREAK_CUT: float = 0.75
    WIN_STREAK_UP: float = 1.25
    TIER_CAP: float = 2.0
    TIER_FLOOR: float = 0.5
    PROFIT_SKIM: float = 0.5
    MAX_NOTIONAL_EQUITY: float = 300.0

    def __init__(self, initial_capital: float) -> None:
        self.initial_capital = initial_capital
        self.pocket = 0.0            # 已提走的利润（不参与复利）
        self.high_water = initial_capital
        self.tier = 1.0              # 连亏/连赢档位
        self.win_streak = 0
        self.loss_streak = 0

    def on_trade_closed(self, pnl: float) -> None:
        """平仓后更新连亏/连赢档位（等量加仓禁加倍 → 无加码逻辑）。"""
        if pnl > 0:
            self.win_streak += 1
            self.loss_streak = 0
            if self.win_streak >= 3:
                self.tier = min(self.TIER_CAP, self.tier * self.WIN_STREAK_UP)
        else:
            self.loss_streak += 1
            self.win_streak = 0
            if self.loss_streak >= 2:
                self.tier = self.LOSS_STREAK_CUT

    def skim_profit(self, equity: float) -> None:
        """权益创新高时提走超出部分的一半（利润外移）。"""
        if equity > self.high_water:
            excess = equity - self.high_water
            self.pocket += excess * self.PROFIT_SKIM
            self.high_water = equity - excess * self.PROFIT_SKIM

    def margin_for_trade(self, equity: float, open_notional: float) -> float | None:
        """计算下一笔保证金；不满足敞口上限时返回 None（拒绝开仓）。"""
        margin = equity * self.RISK_PER_TRADE * self.tier
        if open_notional + margin * 200 > equity * self.MAX_NOTIONAL_EQUITY:
            return None
        return margin


class PapertradeBacktester:
    """逐 bar 事件驱动回测：先查清算 → 再查策略出场 → 最后处理开仓信号。"""

    def __init__(self, initial_capital: float, leverage: float) -> None:
        self.cash = initial_capital
        self.leverage = leverage
        self.sizer = SizingManager(initial_capital)
        self.positions: list[Position] = []
        self.closed: list[dict] = []       # 平仓记录
        self.equity_curve: list[tuple[object, float, float]] = []  # (time, 账户内权益, 总财富)
        self.last_prices: dict[str, float] = {}  # 各币种最新价缓存（供权益估算兜底）

    def update_prices(self, bars: dict) -> None:
        """每根 bar 刷新最新价（bar 对象需有 close_price 属性，vnpy/适配器皆可）。"""
        for coin, bar in bars.items():
            self.last_prices[coin] = bar.close_price

    def unrealized_net(self, pos: Position, price: float) -> float:
        """按平台公式估算持仓的未实现净收益（与平仓结算同口径）。

        浮亏截断到 -保证金：因为反向到清算线就是全损，不会更差。
        """
        roi = pos.roi(price)
        if roi <= 0:
            return max(roi / pos.leverage * pos.notional, -pos.margin)
        move = roi / pos.leverage
        net, _ = settle_win(pos.coin, move, pos.notional)
        return net

    def account_equity(self, prices: dict[str, float] | None = None) -> float:
        """账户内权益 = 现金 + 各仓保证金 + 未实现净收益（扣费口径）。

        prices 缺某币种时退回最新价缓存；缓存也没有则按保证金中性计。
        """
        price_map = prices if prices is not None else self.last_prices
        equity = self.cash
        for pos in self.positions:
            price = price_map.get(pos.coin)
            if price is None:
                equity += pos.margin
                continue
            equity += pos.margin + self.unrealized_net(pos, price)
        return equity

    def open_position(
        self, coin: str, side: Side, price: float, margin: float, index: int, time: object
    ) -> Position | None:
        """开仓：现金不足时拒绝。"""
        if margin <= 0 or margin > self.cash:
            return None
        self.cash -= margin
        pos = Position(coin, side, price, self.leverage, margin, index, time)
        self.positions.append(pos)
        return pos

    def close_position(
        self, pos: Position, price: float, reason: ExitReason, time: object
    ) -> dict:
        """平仓结算：盈利走平台公式，亏损/清算全额损失。"""
        roi = pos.roi(price)
        if reason == ExitReason.LIQUIDATED:
            net, fee = -pos.margin, 0.0
        elif roi > 0:
            net, fee = settle_win(pos.coin, roi / pos.leverage, pos.notional)
        else:
            net, fee = roi * pos.margin, 0.0
        self.cash += pos.margin + net
        self.positions.remove(pos)
        self.sizer.on_trade_closed(net)
        record = {
            "coin": pos.coin, "side": pos.side.value, "entry": pos.entry_price,
            "exit": price, "margin": pos.margin, "pnl": net, "fee": fee,
            "reason": reason.value, "open_time": pos.open_time, "close_time": time,
            "hold_minutes": (time - pos.open_time).total_seconds() / 60,
        }
        self.closed.append(record)
        return record

    def check_liquidations(self, index: int, bars: dict[str, BarData], time: object) -> None:
        """逐仓检查本根 bar 是否穿透清算价（用 low/high 判断，更保守）。"""
        for pos in list(self.positions):
            bar = bars.get(pos.coin)
            if bar is None:
                continue
            liq_price = pos.liquidation_price()
            hit = (
                bar.low_price <= liq_price
                if pos.side == Side.LONG
                else bar.high_price >= liq_price
            )
            if hit:
                self.close_position(pos, liq_price, ExitReason.LIQUIDATED, time)

    def check_exits(
        self, index: int, bars: dict[str, BarData], time: object,
        rules: dict[str, float],
    ) -> None:
        """按混合出场规则检查（快跑/吊灯/止损/超时），按当根 close 成交。"""
        for pos in list(self.positions):
            bar = bars.get(pos.coin)
            if bar is None:
                continue
            roi = pos.roi(bar.close_price)
            pos.peak_roi = max(pos.peak_roi, roi)
            hold_bars = index - pos.open_index
            if roi <= rules["stop_loss_roi"]:
                self.close_position(pos, bar.close_price, ExitReason.STOP_LOSS, time)
            elif hold_bars < rules["quick_hold_bars"] and roi >= rules["quick_take_roi"]:
                self.close_position(pos, bar.close_price, ExitReason.QUICK_TAKE, time)
            elif (
                pos.peak_roi >= rules["chandelier_trigger"]
                and pos.peak_roi - roi >= rules["chandelier_drawdown"]
            ):
                self.close_position(pos, bar.close_price, ExitReason.CHANDELIER, time)
            elif hold_bars >= rules["max_hold_bars"]:
                self.close_position(pos, bar.close_price, ExitReason.TIMEOUT, time)

    def total_wealth(self) -> float:
        """总财富 = 账户现金 + 已提走利润（回撤按此口径，与提款策略公平比较）。"""
        return self.cash + self.pocket + sum(p.margin for p in self.positions)
