---
slug: how/risk
title: "Risk"
section: "How it actually works"
source: https://docs.papertrade.xyz/#/how/risk
fetched: 2026-10-14
---

# Risk

> The main protocol-level risk surface is BBO price manipulation on Hyperliquid's order book. This page covers that unresolved vector, the contract's economic frictions and exposure controls, the operational guards on top, and the gated/public/admin surfaces.

## BBO jitter risk

Papertrade reads its execution price directly from Hyperliquid's BBO.
The natural BBO spread on BTC and ETH is tight but non-zero, and within
that spread an attacker can place a small limit order on HL's book that
does not need to fill: simply sitting on the inside changes the best bid
or best ask, which moves the BBO mid by a tick or two.

An attacker who shifts BBO this way may be able to open or close a
Papertrade position at a distorted midpoint and profit when the quote
returns toward the natural market. This is a real residual risk: the
pricing pipeline has no independent reference price against which to
reject the quote.

## Economic frictions and exposure controls

The protocol has three relevant controls, but none is proof that BBO
manipulation is impossible or unprofitable:

1.  **0.2 bps jitter-protection deadband.** On a winning close, raw
    profit smaller than `entryPrice / 50000` (≈0.2 bps of price) is
    zeroed before the impact curve runs; larger wins have that amount
    removed before scaling.
2.  **Asymmetric impact curve.** The [haircut](#/how/asymmetric-impact)
    on profitable closes is steepest on the smallest moves, reducing the
    payout from some small BBO distortions without comparing BBO to an
    independent price.
3.  **Configurable directional OI caps.** Every instrument has
    independent long and short caps, and an open that would exceed the
    selected side's cap reverts. For launch, the keeper will be
    configured to target each side's current OI plus asset quantity
    worth \$1 billion at the current BBO. The keeper leaves the cap
    alone while that headroom remains within a 10% hysteresis band
    (\$900M–\$1.1B) and rebuilds it toward \$1 billion outside the band.
    These are limits on new per-side exposure, not a \$1 billion
    total-OI ceiling, a loss ceiling, or a guarantee against
    manipulation profit.

Together these controls can reduce payoff and limit how much new
directional exposure fits under the configured caps. A manipulated but
non-zero, uncrossed BBO can still pass the oracle, so residual
manipulation and LP-loss risk remain.

## Operational guards

- **Rigorous watching keeper set.** The protocol team operates an active
  keeper set that monitors BBO, open interest, and live position health,
  and runs harvests and liquidations.
- **Terminal market retirement and global opens gate.** The pause
  guardian can retire a market ID if something looks anomalous; that ID
  can never accept another open, and existing positions remain closeable
  only against the BBO frozen at retirement. Retirement can't be undone,
  which blocks obscure attack vectors around reopening a market; the
  product may later be listed again under a fresh instrument ID. The
  separate global trading pause is the reversible way to halt opens
  without retiring markets.
- **Trailing OI cap operator.** The market keeper applies the configured
  policy independently to each side. For launch, it will be configured
  to target current OI plus \$1 billion of BBO-valued headroom and
  update only after that headroom leaves the 10% hysteresis band.

## Permissionless and gated surfaces

Trading goes through Papertrade's relayer: opens, closes, session-key
registration, proxy deployment, and staking actions are submitted by
configured relayer keys through the batch executor. Every intent is
still signed by the user's wallet or session key and checked onchain, so
the relayer can't act on an account without its signature.

Withdrawals remain user-controlled: direct `withdrawToCore` is callable
by the wallet, and `withdrawToCoreBySig` can be submitted by anyone but
requires the user's real wallet signature. Liquidations, queue harvest,
sweep/finalize maintenance, and pushing Exchange-held staker fees remain
public maintenance paths. The contract has no admin kill-switch on user
balances; user value can be in available balance, open-position margin,
or queued debt collateral.

## Admin keys

Three roles, each scoped to a narrow surface:

- **Pause guardian.** Can retire an instrument ID or engage the global
  opens gate. Market retirement *freezes the oracle*: the BBO snapshot
  captured at retirement becomes the permanent close price for that ID.
  The retired ID cannot be unpaused or reopened; a later relist uses a
  fresh instrument ID. Existing positions remain closeable against the
  frozen BBO. The global gate blocks opens on every market without
  freezing prices; the guardian can engage it, but only the owner can
  lift it.
- **Owner.** Can tune impact-curve and fee-rate parameters, set the dev
  fee recipient (only it can claim accumulated dev fees), swap
  configured relayers/keepers, list new markets, reconcile deposits
  whose normal sweep failed, and upgrade the contract implementations.
  The contracts are proxied, so in principle the owner can do anything
  the implementation can be rewritten to do.
- **Market keeper.** Moves the configurable per-asset, per-side OI caps
  and holds the minimum margin and minimum position value (margin ×
  leverage) for opens. Can effectively pause new opens on a side by
  setting its cap to zero, but unlike the pause guardian this does not
  freeze the oracle: the BBO still floats and closes still settle at
  live BBO mid. Cannot move user collateral, cannot freeze the oracle,
  and cannot touch the impact curve.
