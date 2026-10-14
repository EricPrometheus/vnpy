---
slug: how/asymmetric-impact
title: "Asymmetric impact PnL"
section: "How it actually works"
source: https://docs.papertrade.xyz/#/how/asymmetric-impact
fetched: 2026-10-14
---

# Asymmetric impact PnL

> How Papertrade settles closing PnL, where the protocol takes its cut of a trade.

Trades enter at [BBO mid](#/how/pricing-bbo), and a later close uses the
BBO mid at the block in which that close executes. There is no spread,
no slippage, no funding, no notional trading fee, and no gas charged to
the user. Losses are not charged above the loss itself; in solvent cases
the LP-side loss fee is carved from the LP's gain, and in insolvent
cases it is waived.

On **profitable closes**, the protocol applies an *asymmetric-impact
haircut* to the resulting PnL. It is not a percentage fee on notional or
a spread on the execution price: it multiplies the raw gain by a scale
factor determined by the entry-to-exit move. The haircut can consume
most of a very small gain and becomes less severe as the move grows.

A winning close goes through three steps, in order:

1.  **Deadband.** The gain is measured as if the exit were 0.2 bps
    (`entryPrice / 50000`) less favourable. A win smaller than that
    becomes zero.
2.  **Impact.** The remaining gain is scaled by the formula below.
3.  **Win fee.** 2% of the scaled gain comes off. The trader receives
    the other 98%.

## Properties

- **Asymmetric.** Only winning closes are scaled. Losing closes pay
  nothing extra.
- **Move-sized, not position-sized.** The haircut percentage doesn't
  depend on whether you're closing \$100 or \$100K of notional. A
  reference notional set per market controls the steepness; the size of
  your trade does not.
- **Bigger moves keep more of the gain.** The haircut shrinks smoothly
  as the move grows. Tiny moves are scaled the most aggressively; larger
  moves keep most of the raw gain.

## The formula

For a winning close, the protocol applies a scale factor to the raw PnL:

    adjustedPnl = rawPnl × scale
    scale       = (1 − baseRate) / (1 + term1 + term2)
    term1       = 1 / (move × rateMultiplier)
    term2       = referenceNotional / (10⁶ × move × positionMultiplier)
    move        = |exitPrice − entryPrice| / entryPrice

`baseRate`, `rateMultiplier`, `positionMultiplier`, and
`referenceNotional` are per-instrument parameters set by the contract
owner. As `move` grows, both `term1` and `term2` shrink, the denominator
approaches 1, and the trader keeps a larger share of `rawPnl`, up to
`1 − baseRate`. As `move` approaches zero, the terms blow up and the
scaled gain collapses toward zero. The exact implementation lives in
`QueueLib.applyMarketImpact`; `move` there uses the exit price after the
deadband.

At launch both BTC and ETH use `baseRate = 10%`,
`rateMultiplier = 15,000` and `referenceNotional = $100,000`, with
`positionMultiplier` of 814.598 for BTC and 483.979 for ETH. So a
winning close never keeps more than 90% of its raw gain before the win
fee. On BTC, counting the deadband, a 1% move keeps about 88% of the raw
gain and a 0.1% move about 74%.

## Why `term2` is fixed

In Rollbit's original formulation, `term2` scales with the actual
position notional, so the haircut percentage grows with trade size. We
can't carry that property at 1000× leverage: it would push traders
toward many small positions (more trades, more state, more gas) without
making the per-trade economics any better for anyone. Papertrade
substitutes a per-instrument `referenceNotional` constant for the
position size in `term2`. The curve is otherwise sound; the haircut
percentage is now identical for a \$100 close and a \$100K close.

## Why this design

At 1000× leverage, no fee on notional and no spread on price could
plausibly sustain the LP: each one would either be invisible to the
protocol or impossible for the user to bear. The asymmetric impact moves
the cost into the only place that scales with realised outcome: the
user's gain on a successful trade. Losses never pay extra.

The curve also adds economic friction to small gains, including gains
that may come from briefly distorting BBO. It is not a deviation check,
however, and does not guarantee that a manipulation strategy is
unprofitable. Papertrade accepts that residual risk when it reads BBO
without a breaker; see [No deviation breaker](#/how/pricing-bbo).

## Inspiration

The mechanism is adapted from Rollbit's market-impact model, which uses
a similar PnL-side haircut to fund their LP without a traditional
spread. Papertrade's variant fixes the position-size factor to a
per-market reference notional, so the haircut percentage doesn't depend
on how big a position you take.
