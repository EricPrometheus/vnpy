---
slug: learn/trades-pricing
title: "Trades and pricing"
section: "How it works"
source: https://docs.papertrade.xyz/#/learn/trades-pricing
fetched: 2026-10-14
---

# Trades and pricing

> What a trade looks like from the trader's side, and where the price comes from.

To open a trade, you pick a market (BTC or ETH for now), pick a
direction (long or short), pick how much margin you want to commit and
how much leverage you want on top, and click. The protocol opens the
position immediately at Hyperliquid's order-book mid price. Closing
works the same way: you click, the protocol reads the current mid, and
your PnL settles against the LP.

## Who you're trading against

The counterparty on every trade is the LP. There is no orderbook on
Papertrade, no matching engine, no other trader on the other side.
Whether you win or lose flows directly to or from the LP's balance. This
is what lets the protocol skip slippage and funding costs entirely.

## Where the price comes from

The price you trade at is Hyperliquid's order-book mid for that asset,
read directly by the smart contract from Hyperliquid's network. There's
no separate price feed, no oracle committee, no admin signer. The price
the contract sees is the same price Hyperliquid's market makers are
quoting at that block.

## Fees, funding, slippage

No funding cost, no spread, and no user-paid gas. The relayer pays gas.
The protocol's cut comes from profitable closes: an [asymmetric
impact](#/learn/wins-losses) haircut and a 2% win fee. Losses are not
charged above the loss itself.

## Margin

Each trade lives as its own self-contained position. The margin you
commit at open is the margin that position carries until it ends. You
cannot top it up to push back a liquidation, and you cannot pull margin
out to free up collateral elsewhere. There's no cross-margining between
positions, no isolated-vs-cross toggle, no leverage adjustment after the
fact.

The only way to edit a position is to close it (you decide when, full
size only) or have it liquidated (the protocol decides when, by hitting
your bust price). Want to scale into the same direction? Open a second
position. Want to take some risk off the table? Close this one and open
a smaller one.

## What's available, what's the cap

BTC and ETH today, both with up to **1000× leverage**. A single
position's notional (margin × leverage) can be up to **\$10M**. Markets
are added by the contract owner and are limited to assets that exist on
Hyperliquid's order book.
