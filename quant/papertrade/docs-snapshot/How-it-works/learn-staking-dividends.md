---
slug: learn/staking-dividends
title: "Staking Dividends"
section: "How it works"
source: https://docs.papertrade.xyz/#/learn/staking-dividends
fetched: 2026-10-14
---

# Staking Dividends

> What you can do with PAPER once you have it: stake to earn USDC, with no lockup.

## Staking PAPER

Stake any amount of PAPER, any time, with a wallet signature. Stake and
unstake are both **instant**: there is no cooldown, no lockup, no
vesting. Once your PAPER is staked, every distribution pays you a
pro-rata share of the protocol's USDC dividends.

## Where the dividends come from

Two sources, both paid to stakers in USDC.

1.  **Half of every trading fee.** Winning closes pay a 2% fee out of
    the trader's gain; losing closes and liquidations carry a 2% fee
    carved from the LP's gain, not added to the trader's loss
    (liquidations of positions opened from queued balance carry none).
    Half of each fee goes to stakers and half to the dev fee recipient.
    Fees are paid out only while the payout queue is empty and the LP
    can cover them; queued winners always come first.
2.  **An LP excess sweep.** Once tracked LP (the protocol's running
    tally of LP profit and loss) grows past its **\$5M cap**, every
    dollar past that point is sweepable to stakers. Below \$5M, only the
    fee share routes to stakers; above, the surplus routes too.

## Claiming

Your accrued dividends sit in the staking contract until you claim. The
frontend shows your accumulated balance live; you can claim at any time
with a wallet signature and the USDC moves to your trading balance.

For the on-chain mechanics see [Staking & claims](#/paper/staking).
