---
slug: martingaler/overview
title: "Overview"
section: "Martingaler LP"
source: https://docs.papertrade.xyz/#/martingaler/overview
fetched: 2026-10-14
---

# Overview

> How Papertrade's LP bootstraps from zero with no upfront capital. A summary of the relevant parts of the Martin Galer whitepaper.

## Why this mechanism

Papertrade's LP is built on the Martingaler mechanism, designed to
launch an asynchronous speculation game with no upfront LP capital and
no constraints on bet size. The full whitepaper walks through the
theory; this page captures the parts directly relevant to Papertrade.

Traditional onchain speculation games (SatoshiDice, Bustabit, Etheroll,
EtherCrash) all needed an LP pool seeded upfront. That meant either
centralised capital (with all the trust and incentive design that
entails) or token rewards that complicated the protocol's economics.
EtherCrash famously had its LP drained by a bad actor; Rollbit-style
platforms still face the same solvency anxiety from users.

The Martingaler mechanism removes both constraints (no initial LP, no
bet-size cap) by replacing instant-payout LP economics with a payout
queue.

## The payout queue

Instead of holding an LP that pays winners on demand, the protocol
routes every winning wager through a FIFO queue. The protocol can be
temporarily insolvent on aggregate, but every winner gets paid in order
as soon as solvency permits.

Per-wager logic:

1.  A new wager is placed and wins.
2.  If a queue already exists:
    - Add the wager to the back of the queue.
    - Evaluate whether the *front* of the queue can now be paid out (per
      the solvency ratio).
    - If yes, pay it out.
3.  If no queue exists:
    - Evaluate whether this wager can be paid out directly.
    - If yes, pay it. Otherwise, start a queue of length one with this
      wager.

<figure style="margin:22px 0">
<img
src="data:image/svg+xml;base64,PHN2ZyB2aWV3Ym94PSIwIDAgNzIwIDI4MCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlBheW91dCBxdWV1ZSBGSUZPIGRpYWdyYW0iIHN0eWxlPSJ3aWR0aDoxMDAlO2hlaWdodDphdXRvO2Rpc3BsYXk6YmxvY2s7YmFja2dyb3VuZDojRkFGNkVEO2JvcmRlcjoxcHggc29saWQgI0Q0Q0JCQTtib3JkZXItcmFkaXVzOjZweCI+CiAgICAgICAgICA8ZGVmcz4KICAgICAgICAgICAgPG1hcmtlciBpZD0iYXJNR2ciIHZpZXdib3g9IjAgMCAxMCAxMCIgcmVmeD0iOSIgcmVmeT0iNSIgbWFya2Vyd2lkdGg9IjYiIG1hcmtlcmhlaWdodD0iNiIgb3JpZW50PSJhdXRvIj48cGF0aCBkPSJNIDAgMCBMIDEwIDUgTCAwIDEwIHoiIGZpbGw9IiM1RjU2NEIiIC8+PC9tYXJrZXI+CiAgICAgICAgICAgIDxtYXJrZXIgaWQ9ImFyTUdnciIgdmlld2JveD0iMCAwIDEwIDEwIiByZWZ4PSI5IiByZWZ5PSI1IiBtYXJrZXJ3aWR0aD0iNiIgbWFya2VyaGVpZ2h0PSI2IiBvcmllbnQ9ImF1dG8iPjxwYXRoIGQ9Ik0gMCAwIEwgMTAgNSBMIDAgMTAgeiIgZmlsbD0iIzJENUYzQSIgLz48L21hcmtlcj4KICAgICAgICAgIDwvZGVmcz4KICAgICAgICAgIDx0ZXh0IHg9IjM2MCIgeT0iMjgiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEzIiBmb250LXdlaWdodD0iNzAwIiBmaWxsPSIjOEIyMDIwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBsZXR0ZXItc3BhY2luZz0iLjA0ZW0iPlBBWU9VVCBRVUVVRSAoRklGTyk8L3RleHQ+CgogICAgICAgICAgPHRleHQgeD0iMTQwIiB5PSI2MCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTEiIGZvbnQtd2VpZ2h0PSI2MDAiIGZpbGw9IiMyRDVGM0EiIHRleHQtYW5jaG9yPSJtaWRkbGUiPnBhaWQgZmlyc3Q8L3RleHQ+CiAgICAgICAgICA8bGluZSB4MT0iMTQwIiB5MT0iNjgiIHgyPSIxNDAiIHkyPSIxMTMiIHN0cm9rZT0iIzJENUYzQSIgc3Ryb2tlLXdpZHRoPSIxLjUiIG1hcmtlci1lbmQ9InVybCgjYXJNR2dyKSI+PC9saW5lPgoKICAgICAgICAgIDx0ZXh0IHg9IjYyMCIgeT0iNjAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmb250LXdlaWdodD0iNjAwIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5uZXcgd2FnZXJzIGFwcGVuZCBoZXJlPC90ZXh0PgogICAgICAgICAgPGxpbmUgeDE9IjYyMCIgeTE9IjY4IiB4Mj0iNjIwIiB5Mj0iMTEzIiBzdHJva2U9IiM1RjU2NEIiIHN0cm9rZS13aWR0aD0iMS41IiBtYXJrZXItZW5kPSJ1cmwoI2FyTUdnKSI+PC9saW5lPgoKICAgICAgICAgIDxyZWN0IHg9IjYwIiB5PSIxMjAiIHdpZHRoPSI2MDAiIGhlaWdodD0iODAiIHJ4PSI2IiBmaWxsPSJyZ2JhKDEzOSwzMiwzMiwwLjA2KSIgc3Ryb2tlPSIjOEIyMDIwIiBzdHJva2Utd2lkdGg9IjEuNSIgLz4KICAgICAgICAgIDx0ZXh0IHg9Ijc4IiB5PSIxMzgiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZpbGw9IiM5OThDNzYiIHRleHQtYW5jaG9yPSJzdGFydCI+4oaQIEZST05UPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iNjQyIiB5PSIxMzgiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZpbGw9IiM5OThDNzYiIHRleHQtYW5jaG9yPSJlbmQiPkJBQ0sg4oaSPC90ZXh0PgogICAgICAgICAgPGcgZm9udC1mYW1pbHk9InVpLW1vbm9zcGFjZSxNZW5sbyxtb25vc3BhY2UiPgogICAgICAgICAgICA8cmVjdCB4PSIxMDAiIHk9IjE0NiIgd2lkdGg9IjgwIiBoZWlnaHQ9IjQ0IiByeD0iNCIgZmlsbD0iI0ZBRjZFRCIgc3Ryb2tlPSIjOEIyMDIwIiBzdHJva2Utd2lkdGg9IjEuNSIgLz4KICAgICAgICAgICAgPHRleHQgeD0iMTQwIiB5PSIxNjciIGZvbnQtc2l6ZT0iMTIiIGZpbGw9IiMyQTI1MjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPnfigoE8L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjE0MCIgeT0iMTgyIiBmb250LXNpemU9IjkiIGZpbGw9IiM3QTcwNjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPnVzZXIgQTwvdGV4dD4KICAgICAgICAgICAgPHJlY3QgeD0iMTk1IiB5PSIxNDYiIHdpZHRoPSI4MCIgaGVpZ2h0PSI0NCIgcng9IjQiIGZpbGw9IiNGQUY2RUQiIHN0cm9rZT0iI0Q0Q0JCQSIgc3Ryb2tlLXdpZHRoPSIxLjUiIC8+CiAgICAgICAgICAgIDx0ZXh0IHg9IjIzNSIgeT0iMTY3IiBmb250LXNpemU9IjEyIiBmaWxsPSIjMkEyNTIwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj534oKCPC90ZXh0PgogICAgICAgICAgICA8dGV4dCB4PSIyMzUiIHk9IjE4MiIgZm9udC1zaXplPSI5IiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj51c2VyIEI8L3RleHQ+CiAgICAgICAgICAgIDxyZWN0IHg9IjI5MCIgeT0iMTQ2IiB3aWR0aD0iODAiIGhlaWdodD0iNDQiIHJ4PSI0IiBmaWxsPSIjRkFGNkVEIiBzdHJva2U9IiNENENCQkEiIHN0cm9rZS13aWR0aD0iMS41IiAvPgogICAgICAgICAgICA8dGV4dCB4PSIzMzAiIHk9IjE2NyIgZm9udC1zaXplPSIxMiIgZmlsbD0iIzJBMjUyMCIgdGV4dC1hbmNob3I9Im1pZGRsZSI+d+KCgzwvdGV4dD4KICAgICAgICAgICAgPHRleHQgeD0iMzMwIiB5PSIxODIiIGZvbnQtc2l6ZT0iOSIgZmlsbD0iIzdBNzA2MCIgdGV4dC1hbmNob3I9Im1pZGRsZSI+dXNlciBDPC90ZXh0PgogICAgICAgICAgICA8cmVjdCB4PSIzODUiIHk9IjE0NiIgd2lkdGg9IjgwIiBoZWlnaHQ9IjQ0IiByeD0iNCIgZmlsbD0iI0ZBRjZFRCIgc3Ryb2tlPSIjRDRDQkJBIiBzdHJva2Utd2lkdGg9IjEuNSIgLz4KICAgICAgICAgICAgPHRleHQgeD0iNDI1IiB5PSIxNjciIGZvbnQtc2l6ZT0iMTIiIGZpbGw9IiMyQTI1MjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPnfigoQ8L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjQyNSIgeT0iMTgyIiBmb250LXNpemU9IjkiIGZpbGw9IiM3QTcwNjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPnVzZXIgRDwvdGV4dD4KICAgICAgICAgICAgPHJlY3QgeD0iNDgwIiB5PSIxNDYiIHdpZHRoPSI4MCIgaGVpZ2h0PSI0NCIgcng9IjQiIGZpbGw9IiNGQUY2RUQiIHN0cm9rZT0iI0Q0Q0JCQSIgc3Ryb2tlLXdpZHRoPSIxLjUiIC8+CiAgICAgICAgICAgIDx0ZXh0IHg9IjUyMCIgeT0iMTY3IiBmb250LXNpemU9IjEyIiBmaWxsPSIjMkEyNTIwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj534oKFPC90ZXh0PgogICAgICAgICAgICA8dGV4dCB4PSI1MjAiIHk9IjE4MiIgZm9udC1zaXplPSI5IiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj51c2VyIEU8L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjU4NSIgeT0iMTcyIiBmb250LXNpemU9IjE0IiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj7igKY8L3RleHQ+CiAgICAgICAgICA8L2c+CiAgICAgICAgICA8dGV4dCB4PSIzNjAiIHk9IjIyNiIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTEiIGZpbGw9IiM1RjU2NEIiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkVhY2ggYm94IGlzIG9uZSB1bnBhaWQgd2lubmluZyB3YWdlci48L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSIzNjAiIHk9IjI0NiIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTEiIGZpbGw9IiM1RjU2NEIiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkhhcnZlc3QgZmlyZXMgd2hlbmV2ZXIgdGhlIHByb3RvY29sIGNhbiBwYXkgdGhlIGZyb250LCBkcmFpbmluZyBwYXlvdXRzIGluIG9yZGVyLjwvdGV4dD4KICAgICAgICA8L3N2Zz4=" />
</figure>

The queue absorbs variance that an LP couldn't have absorbed on its own.
Multiple front-of-queue payouts can fire per new wager when solvency
allows. In Papertrade's deployed accounting, margin lost on positions
opened from available balance becomes free LP cash (net of the 2% fee)
while the queue is empty; while the queue is active it is earmarked in
`sideBucket` and harvested into queued payouts instead of freeing LP
cash ahead of them.

## Why token emissions help

Token emissions let a positive-house-edge game present as **+EV** for
the player by remunerating realised losses with a claim on future
protocol value. Early participants, who carry the most variance risk,
are rewarded most.

For Papertrade, this is implemented as the [PAPER mint
curve](#/how/mint-curve): 100 tokens per dollar of loss mint basis while
tracked LP is below \$2M (the flat region, including underwater), then
decaying asymptotically past that point. The flat-region rate is what
makes early trading attractive even before the LP becomes solvent.

## Whitepaper

Full text: <a href="/martingaler-whitepaper.pdf" target="_blank"
rel="noopener noreferrer">A Bootstrapping Mechanism for Sustainable
Asynchronous Speculation Games of Chance</a> (Galer).

The whitepaper also covers worked examples (a fair coin flip; a
3/4-chance-to-win-4/3 game with positive house edge), a
yield-bearing-collateral variant, and a queue-redemption escape valve
for stuck participants. Those are out of scope for Papertrade as
deployed; this page summarises only the parts that map to the live
system.
