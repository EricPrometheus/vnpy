---
slug: how/deposits
title: "Deposits: CREATE2 proxies"
section: "How it actually works"
source: https://docs.papertrade.xyz/#/how/deposits
fetched: 2026-10-14
---

# Deposits: CREATE2 proxies

> Deposits work by sending USDC to a personal, per-user address. Whatever arrives there is credited to you: there is no deposit call to the Exchange and nothing to approve on it. It's the same model as a CEX deposit address, built on top of entirely on-chain mechanics.

<figure style="margin:22px 0">
<img
src="data:image/svg+xml;base64,PHN2ZyB2aWV3Ym94PSIwIDAgNjAwIDUwMCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IkRlcG9zaXQgZmxvdzogd2FsbGV0IHRvIFBhcGVydHJhZGUgYmFsYW5jZSIgc3R5bGU9IndpZHRoOjEwMCU7aGVpZ2h0OmF1dG87ZGlzcGxheTpibG9jaztiYWNrZ3JvdW5kOiNGQUY2RUQ7Ym9yZGVyOjFweCBzb2xpZCAjRDRDQkJBO2JvcmRlci1yYWRpdXM6NnB4Ij4KICAgICAgICAgIDxkZWZzPjxtYXJrZXIgaWQ9ImFyRFAiIHZpZXdib3g9IjAgMCAxMCAxMCIgcmVmeD0iOSIgcmVmeT0iNSIgbWFya2Vyd2lkdGg9IjYiIG1hcmtlcmhlaWdodD0iNiIgb3JpZW50PSJhdXRvIj48cGF0aCBkPSJNIDAgMCBMIDEwIDUgTCAwIDEwIHoiIGZpbGw9IiM1RjU2NEIiIC8+PC9tYXJrZXI+PC9kZWZzPgogICAgICAgICAgPHJlY3QgeD0iODAiIHk9IjIwIiB3aWR0aD0iMjgwIiBoZWlnaHQ9IjYwIiByeD0iNiIgZmlsbD0iI0ZBRjZFRCIgc3Ryb2tlPSIjRDRDQkJBIiBzdHJva2Utd2lkdGg9IjEuNSIgLz4KICAgICAgICAgIDx0ZXh0IHg9IjIyMCIgeT0iNDYiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEzIiBmb250LXdlaWdodD0iNzAwIiBmaWxsPSIjMkEyNTIwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5Vc2VyIHdhbGxldDwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjIyMCIgeT0iNjQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBmb250LXN0eWxlPSJpdGFsaWMiPk1ldGFNYXNrLCBSYWJieSwgRnJhbWUsIFJhaW5ib3figKY8L3RleHQ+CiAgICAgICAgICA8bGluZSB4MT0iMjIwIiB5MT0iODAiIHgyPSIyMjAiIHkyPSIxMTUiIHN0cm9rZT0iIzVGNTY0QiIgc3Ryb2tlLXdpZHRoPSIxLjUiIG1hcmtlci1lbmQ9InVybCgjYXJEUCkiPjwvbGluZT4KICAgICAgICAgIDx0ZXh0IHg9IjM3OCIgeT0iMTAyIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9InN0YXJ0Ij5Db3JlIHNwb3QvcGVycCBVU0RDPC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iODAiIHk9IjEyMCIgd2lkdGg9IjI4MCIgaGVpZ2h0PSI2MCIgcng9IjYiIGZpbGw9InJnYmEoNDUsOTUsNTgsMC4wNikiIHN0cm9rZT0iIzJENUYzQSIgc3Ryb2tlLXdpZHRoPSIxLjUiIC8+CiAgICAgICAgICA8dGV4dCB4PSIyMjAiIHk9IjE0NiIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTMiIGZvbnQtd2VpZ2h0PSI3MDAiIGZpbGw9IiMyRDVGM0EiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkNSRUFURTIgcHJveHk8L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSIyMjAiIHk9IjE2NCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM1RjU2NEIiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtc3R5bGU9Iml0YWxpYyI+eW91ciB1bmlxdWUgZGV0ZXJtaW5pc3RpYyBhZGRyZXNzPC90ZXh0PgogICAgICAgICAgPGxpbmUgeDE9IjIyMCIgeTE9IjE4MCIgeDI9IjIyMCIgeTI9IjIxNSIgc3Ryb2tlPSIjNUY1NjRCIiBzdHJva2Utd2lkdGg9IjEuNSIgbWFya2VyLWVuZD0idXJsKCNhckRQKSI+PC9saW5lPgogICAgICAgICAgPHRleHQgeD0iMzc4IiB5PSIyMDIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ic3RhcnQiPnN3ZWVwZXIgZGV0ZWN0cyBiYWxhbmNlPC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iODAiIHk9IjIyMCIgd2lkdGg9IjI4MCIgaGVpZ2h0PSI2MCIgcng9IjYiIGZpbGw9InJnYmEoNDUsOTUsNTgsMC4wNikiIHN0cm9rZT0iIzJENUYzQSIgc3Ryb2tlLXdpZHRoPSIxLjUiIC8+CiAgICAgICAgICA8dGV4dCB4PSIyMjAiIHk9IjI0NiIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTMiIGZvbnQtd2VpZ2h0PSI3MDAiIGZpbGw9IiMyRDVGM0EiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkNvcmVXcml0ZXIgcHJlY29tcGlsZTwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjIyMCIgeT0iMjY0IiBmb250LWZhbWlseT0idWktbW9ub3NwYWNlLE1lbmxvLG1vbm9zcGFjZSIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9Im1pZGRsZSI+c3dlZXBBbGxUb0V4Y2hhbmdlPC90ZXh0PgogICAgICAgICAgPGxpbmUgeDE9IjIyMCIgeTE9IjI4MCIgeDI9IjIyMCIgeTI9IjMxNSIgc3Ryb2tlPSIjNUY1NjRCIiBzdHJva2Utd2lkdGg9IjEuNSIgbWFya2VyLWVuZD0idXJsKCNhckRQKSI+PC9saW5lPgogICAgICAgICAgPHRleHQgeD0iMzc4IiB5PSIyOTQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ic3RhcnQiPm1vdmVzIENvcmUgVVNEQzwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjM3OCIgeT0iMzA4IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9InN0YXJ0Ij7ihpIgRXhjaGFuZ2U8L3RleHQ+CiAgICAgICAgICA8cmVjdCB4PSI4MCIgeT0iMzIwIiB3aWR0aD0iMjgwIiBoZWlnaHQ9IjYwIiByeD0iNiIgZmlsbD0icmdiYSg0NSw5NSw1OCwwLjA2KSIgc3Ryb2tlPSIjMkQ1RjNBIiBzdHJva2Utd2lkdGg9IjEuNSIgLz4KICAgICAgICAgIDx0ZXh0IHg9IjIyMCIgeT0iMzQ2IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMyIgZm9udC13ZWlnaHQ9IjcwMCIgZmlsbD0iIzJENUYzQSIgdGV4dC1hbmNob3I9Im1pZGRsZSI+SHlwZXJDb3JlIHNwb3Q8L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSIyMjAiIHk9IjM2NCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM1RjU2NEIiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtc3R5bGU9Iml0YWxpYyI+VVNEQyBsYW5kcyBoZXJlLCBzd2VwdCB0byBFeGNoYW5nZTwvdGV4dD4KICAgICAgICAgIDxsaW5lIHgxPSIyMjAiIHkxPSIzODAiIHgyPSIyMjAiIHkyPSI0MTUiIHN0cm9rZT0iIzVGNTY0QiIgc3Ryb2tlLXdpZHRoPSIxLjUiIG1hcmtlci1lbmQ9InVybCgjYXJEUCkiPjwvbGluZT4KICAgICAgICAgIDx0ZXh0IHg9IjM3OCIgeT0iNDAyIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9InN0YXJ0Ij5jcmVkaXQgdXNlciBhY2NvdW50PC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iODAiIHk9IjQyMCIgd2lkdGg9IjI4MCIgaGVpZ2h0PSI2MCIgcng9IjYiIGZpbGw9InJnYmEoMTM5LDMyLDMyLDAuMDYpIiBzdHJva2U9IiM4QjIwMjAiIHN0cm9rZS13aWR0aD0iMS41IiAvPgogICAgICAgICAgPHRleHQgeD0iMjIwIiB5PSI0NDYiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEzIiBmb250LXdlaWdodD0iNzAwIiBmaWxsPSIjOEIyMDIwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5QYXBlcnRyYWRlIGJhbGFuY2U8L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSIyMjAiIHk9IjQ2NCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM1RjU2NEIiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtc3R5bGU9Iml0YWxpYyI+dHJhZGUtcmVhZHk6IH4x4oCTMyBITCBibG9ja3MgdG90YWw8L3RleHQ+CiAgICAgICAgPC9zdmc+" />
</figure>

## Your own deposit address

Every user has a unique deposit address, computed deterministically from
their wallet address using CREATE2. The address can be predicted before
deployment, so it can receive funds first: the relayer deploys the proxy
contract once at least 10 USDC has arrived there.

The app registers this address with the relayer before it sends a
deposit. Hyperliquid transfers, Circle CCTP bridge routes and Across
fills from Robinhood Chain all land on the HyperCore side of that
address. The guided HL EVM route first moves canonical native USDC
through CoreDepositWallet; a raw ERC-20 transfer to the proxy is not
monitored.

## The sweeper picks it up

The relayer's deposit process (the "sweeper") reacts to evidence that
funds have arrived: indexed CCTP and HyperEVM deposits, HyperCore
transfers into registered addresses, and address checks from the app.
When a proxy holds at least 10 USDC across spot and withdrawable perp
balances, it drives the Exchange sweep flow:

- `requestSweep(user)`: records the proxy's Core balances and calls the
  proxy to move spot/perp USDC into the Exchange's Core account.
- `finalizeSweep(user)`: after the Core transfer clears, credits the
  user's internal Exchange balance.

The proxy calls HL's `CoreWriter` precompile under the hood. Funds
usually land in your Papertrade balance within a few HL blocks of
arriving at your address; a first deposit also waits for its proxy to be
deployed.

A sweep moves at least 10 USDC; a smaller balance waits at your address
until more arrives.

Finalize credits a sweep only if the proxy's balance went down. If it
didn't, because the transfer failed or another deposit arrived in the
same window and hid it, finalize drops the old snapshot uncredited and
requests a fresh sweep of what is there. Any funds from the dropped
sweep that did reach the Exchange are then credited manually by the
contract owner through `reconcileSweepCredit`. That is why the app sends
one deposit at a time and waits for it to be credited before allowing
another.

The sweep/finalize Exchange calls are public maintenance paths, but only
the relayer can deploy proxies, to avoid public gas griefing. The
protocol team operates the sweeper for normal UX latency.

## Why proxies, not direct deposits

Two reasons. First: UX. A direct deposit would require you to sign two
transactions (the approval and the deposit) each with gas. Proxies turn
the deposit into a plain transfer to an address, which works the same
whether it comes from Hyperliquid, a Circle bridge or Across.

Second: per-user isolation. Each user's proxy is a distinct address.
Nobody else's balance can collide with yours, and the sweeper can reason
about each user independently without global accounting. If the sweeper
misbehaves for one user, the others are unaffected.

## What you're trusting

The proxy contracts are deployed from a single `DepositProxyFactory`
using CREATE2 with a fixed bytecode. Anyone can derive the expected
proxy address for any wallet off-chain and verify the on-chain proxy
matches: the factory, the salt, and the init code hash are all public.
If the bytecode ever changes, the derived address changes; your old
deposit address would become an empty slot and would not silently map to
different code.

The proxy's sweep function, `sweepAllToExchange`, can only be called by
the Exchange contract, so nothing else can trigger Core transfers out of
the proxy. ERC-20 tokens accidentally sent to the HyperEVM proxy can be
recovered by the proxy owner with `withdrawStuckToken`; they are not
counted as Papertrade deposits.
