---
slug: how/pricing-bbo
title: "Pricing: BBO precompile"
section: "How it actually works"
source: https://docs.papertrade.xyz/#/how/pricing-bbo
fetched: 2026-10-14
---

# Pricing: BBO precompile

> Papertrade reads prices directly from Hyperliquid's native order book via an EVM precompile. No off-chain oracle, no pricing bot, no price signer.

## BBO precompile technical implementation

A perps exchange needs a price feed for two things: executing new trades
and marking open positions to compute PnL and liquidations. On most L1s
this is a hard problem: you either trust a centralised oracle, run a
decentralised one that's slow and expensive, or accept that a single
operator can freeze the market by withholding updates.

Hyperliquid ships a way out. HyperCore (the consensus layer that runs
HL's native spot and perp order books) is observable from the HyperEVM
via *L1 read precompiles*: fixed-address system contracts that any EVM
contract can `staticcall` to read live HyperCore state. Prices included.

We use one of them, the **BBO precompile** at
`0x000000000000000000000000000000000000080e`. Given a HyperCore asset
index (on the current chain-999 deployment, BTC = `0` and ETH = `1`), it
returns the current best bid and best ask on HL's native book:

    (bool ok, bytes memory result) = PRECOMPILE_BBO.staticcall(abi.encode(asset));
    (uint64 bid, uint64 ask) = abi.decode(result, (uint64, uint64));

Papertrade's execution price is simply the midpoint:

    price = (bid + ask) / 2;

That's the whole pricing stack.

## What this gives up, and what it gives us

The trade-off is honest: we can only list markets that already exist on
HL's order book. You won't be able to trade something HL doesn't trade:
no long-tail DeFi tokens or hypothetical RWAs, unless HL lists them
first.

In return, we get a pricing pipeline with no off-chain component at all.
The BBO precompile is consensus-verified HyperCore state, same as the
balances on HL's L1 bridge. No price signer and no oracle committee. The
price the exchange sees is the price HL's market makers are quoting at
that block, readable by any contract, provable on-chain.

## No deviation breaker

Someone can try to manipulate the HL order book for a block by widening
the spread or moving the inside quote, then trade Papertrade against the
distorted midpoint. That is a real protocol risk of using BBO directly.

`PriceOracle` reverts if the precompile returns zero or a crossed book
(`ask < bid`), but it has no maximum-deviation, time-weighted-price, or
lookback breaker. A non-zero, uncrossed but manipulated BBO can
therefore be accepted for execution. The deadband and [asymmetric-impact
curve](#/how/asymmetric-impact) reduce some small-move payoffs, while
configurable per-side OI caps limit additional exposure. They do not
prove manipulation unprofitable or place a hard bound on protocol loss;
see [Risk](#/how/risk).

## The one real-time lever: retiring a market

There's exactly one admin action over pricing that runs in real time:
**retiring a market**. The pause guardian calls
`Exchange.pauseMarket(instrumentId)`, which captures the current BBO
into a frozen bid/ask pair and flips the pause flag. From then on:

- New opens on that market revert with `MarketIsPaused`.
- Closes and liquidations still succeed, but they read the frozen BBO
  instead of the live precompile.

Retirement is permanent: nobody, including the contract owner, can
unpause that instrument ID. That is deliberate, to block obscure attack
vectors around reopening. If a market could come back, anyone holding a
position through the pause could pick between the frozen price and the
later live one, and the moment of reopening would itself become
something to game. If the market does come back, it is listed again
under a fresh instrument ID. The frozen price is what lets us stop a
market without stranding open positions: a trader who opened before the
retirement can still get out at a price that made sense at the moment
the operator intervened, even if HL's book has moved wildly since.
Retirement is scoped per-market, so a problem with one asset doesn't
take the whole exchange down.

The same guardian can also call `setTradingPaused(true)`, which blocks
new opens on every market until the contract owner lifts it, without
freezing prices: closes and liquidations keep using the live BBO.

Apart from the market keeper's OI caps and trade minimums (see
[Risk](#/how/risk)), everything else admin can do (tuning fee/impact
params, adding markets, swapping keepers, upgrading contracts) is
owner-only.
