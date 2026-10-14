---
slug: paper/staking
title: "Staking & claims"
section: "$PAPER"
source: https://docs.papertrade.xyz/#/paper/staking
fetched: 2026-10-14
---

# Staking & claims

> Stake PAPER, earn a pro-rata share of protocol revenue in USDC. Stake and unstake are both instant: no cooldown, no lockup.

## Stake

In the normal app flow, stake from the app with a wallet signature. Your
stake shares in every distribution from then on. No vesting, no lockup.

The app submits your signed stake as `stakeBySig` through the relayer;
direct `stake` calls are disabled. The PAPER token auto-approves the
staking contract, so the user does not need a separate approval
transaction.

## Unstake

Unstake through the same staking flow, again with a wallet signature.
Your PAPER returns to your wallet balance immediately, your stake stops
earning fees, and any USDC rewards already accrued remain claimable.
There is **no cooldown**. The app submits it as `unstakeBySig` through
the relayer.

## Claims

Trading-fee revenue accrues as a per-stake claimable USDC balance via
the global `accRewardPerShare` accumulator. Claim any time through the
app; the claim credits your USDC balance on the Exchange contract, and
from there you can withdraw to HyperCore. The app submits it as
`claimBySig` through the relayer.

Want to know your unclaimed balance without spending gas? Read
`PaperStaking.pendingReward(addr)`. It includes only rewards that have
already been distributed.

## How rewards arrive

Fee revenue lives in two places until distributed:

1.  The **Exchange's `stakerFeeAccumulator`** collects the staker share
    of every trade fee. Anyone can call `Exchange.pushStakerFees()` to
    forward the accumulated balance, plus any LP excess above the staker
    reward cap, to PaperStaking.
2.  Once received by PaperStaking, distribution updates the global
    `accRewardPerShare` so all stakers' pending rewards advance
    pro-rata. Direct public `distribute()` is disabled; distribution
    runs as a keeper-signed `distributeBySig` submitted through the
    relayer, which pushes fees first.

The protocol's fee-push keeper does both, so users don't have to think
about it.

## The math

Each distribution splits the USDC that PaperStaking has newly received
across stakers in proportion to their staked balance at that moment.
There are no boosts, no lockups, no tiers: every staked PAPER earns the
same from a given distribution.
