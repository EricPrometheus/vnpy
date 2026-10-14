---
slug: intro/what-is-papertrade
title: "What is Papertrade?"
section: "Introduction"
source: https://docs.papertrade.xyz/#/intro/what-is-papertrade
fetched: 2026-10-14
---

# What is Papertrade?

> Papertrade is a fair-launched, fully on-chain perpetuals exchange built on Hyperliquid, with several unique features:

- 1000× leverage
- One-click Buy/Sell, no orderbook
- Zero slippage
- No funding costs
- Self-bootstrapping LP
- No spread

## How it runs

Papertrade's smart contract uses Hyperliquid's [BBO mid as an
oracle](#/how/pricing-bbo) to create synthetic swaps between the user
and the LP. No perpetual contracts are traded on Hyperliquid itself. The
contract lives on the HyperEVM L1 and reads HyperCore state through
precompiles.

[papertrade.xyz](https://papertrade.xyz) is the first canonical frontend
for the protocol, built to make the initial trading experience seamless
and responsive.

## How trades work

All trades on Papertrade are synthetic swaps between the user and the
LP: no orderbook, no matching engine, no other counterparty. When you
open a position, the contract reads Hyperliquid's [BBO mid through a
precompile](#/how/pricing-bbo) and locks that price as your entry. When
you close, the contract reads BBO mid again and settles PnL directly
against the LP.

Because no actual perpetual contract changes hands on Hyperliquid, there
are no funding costs. There is also no slippage: you get the BBO mid
regardless of size, subject to per-instrument OI safety caps.

## The LP and PAPER

The LP bootstraps itself from zero using the Martingaler Protocol. All
trades face the LP directly, and the LP grows over time from cumulative
user losses. If the LP goes insolvent, it issues debt into a queue,
which pays out as soon as the LP receives funds from another user's
loss.

Trading while the LP is low or insolvent is incentivised: PAPER mints
fastest in that regime, and the queue pays out automatically as future
losses refill the LP.

[PAPER](#/paper/overview) is the LP fee-claim token, minted from
realised user losses. There is no way to deposit directly into the LP;
the only path to exposure is through trade losses that mint PAPER for
you. PAPER is a **fair launch**: supply starts at zero, with no
pre-mint, no team allocation, no VC allocation, no airdrop, and no
vesting. Every token in existence has to be minted through the on-chain
emissions curve. At launch PAPER can't be transferred between wallets;
it can only be staked and unstaked. The mint rate is flat at **100 PAPER
per \$1 of loss mint basis** while tracked LP is below **\$2M**
(including underwater), then decays asymptotically past that point.

Staked PAPER earns USDC from two sources. **(1) 1% of PnL:** stakers
receive 1% of the realised PnL of settled trades, winning or losing,
while no payouts are queued and the LP can cover it (liquidations of
positions opened from queued balance excepted). **(2) LP overflow:**
once tracked LP climbs above the **\$5M staker reward cap**, every
dollar of further LP gain past that point is fully distributable to
stakers via the keeper's `pushStakerFees()` call. Below \$5M, stakers
only receive the 1% share.

## No conventional trading fee

Papertrade has no notional swap fee, no spread, and no funding cost. At
1000× leverage, none of those would scale sustainably. Instead, the
protocol takes its cut from profitable closes, as an [asymmetric
impact](#/how/asymmetric-impact) haircut on the gain. Losses pay nothing
on top of the loss itself.
