---
slug: paper/overview
title: "Overview"
section: "$PAPER"
source: https://docs.papertrade.xyz/#/paper/overview
fetched: 2026-10-14
---

# Overview

> $PAPER is Papertrade's native token. It captures a share of protocol revenue when staked and is minted to traders against losing closes and liquidations.

## What \$PAPER is

\$PAPER is an ERC-20-style token with two roles. At launch it can't be
transferred between wallets, but minting, staking, unstaking, and claims
all work.

- **Revenue share.** Staked \$PAPER earns a pro-rata share of half the
  protocol's trading fees, plus LP surplus above the staker reward cap,
  paid in USDC.
- **Loss-backed supply.** \$PAPER is minted to a trader when they
  realise an eligible loss (closing at a loss or being liquidated) as a
  consolation claim on future protocol value.

## Fair launch

\$PAPER is a fair launch in the strictest sense. Supply starts at
**zero**. No pre-mint, no team allocation, no VC allocation, no airdrop,
no vesting schedule. Every token that will ever exist must be minted
through the on-chain emissions curve, and the only people who can
trigger a mint are traders who close at a loss or get liquidated. The
supply is purely community-owned by definition: anyone who wants
exposure has to participate.

## How supply grows

Supply expands purely from trading activity. The [mint
curve](#/how/mint-curve) is front-loaded: while tracked LP is below the
**\$2M flat threshold** (including underwater), every \$1 of eligible
loss mint basis mints **100 PAPER**. Above that threshold, the rate
decays asymptotically as cumulative LP gain grows.

## What stakers earn

Two revenue streams route to staked PAPER.

- **Fee share.** Half of every 2% fee: the win fee out of a winning
  close's gain, and the LP-side fee carved from the LP's gain on losing
  closes and on liquidations of positions opened from available balance.
  The other half goes to the dev fee recipient. Fees are paid out only
  while the payout queue is empty and the LP can cover them.
- **LP excess sweep.** Once tracked LP climbs above the **\$5M staker
  reward cap**, every dollar of further LP gain past that point is fully
  distributable to stakers via the public `pushStakerFees()` call.

Both streams pay out as USDC, claimable through the staking flow with a
wallet signature.

## Contracts

See [Contract addresses](#/dev/contract-addresses) for the on-chain
addresses of `PaperToken`, `PaperStaking`, and `PaperTokenomics`.
