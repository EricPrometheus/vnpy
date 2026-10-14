---
slug: how/solvency-queue
title: "Solvency & queue"
section: "How it actually works"
source: https://docs.papertrade.xyz/#/how/solvency-queue
fetched: 2026-10-14
---

# Solvency & queue

> Papertrade's LP can be temporarily insolvent. A FIFO payout queue and a parked-funds side bucket guarantee winners eventually get paid, in order, while keeping the protocol from blocking new trades.

## The model

Conceptually, Papertrade has three separate accounting buckets:

- **LP cash**: the part of the Exchange's `treasury` that isn't owed to
  anyone else. `treasury` is all the USDC the Exchange holds; subtract
  users' available balances, margin locked in open positions, and
  accrued fees, and what remains is free LP cash. Cannot go negative.
- **`sideBucket`**: loss proceeds parked while the queue is non-empty,
  earmarked inside that cash. Drained first by harvest into queue
  payouts.
- **Payout queue**: a FIFO of unpaid winning closes. Each entry:
  `(user, amount)`.

This is the [Martingaler mechanism](#/martingaler/overview): instead of
holding pre-funded LP that pays winners on demand, the protocol queues
winners when reserves are short, and clears them as future losses
replenish the LP.

**What enters the queue and what doesn't.** The queue holds *only what
the LP owes on a close but cannot pay from its available budget at close
time*: profit after the win fee on a USD-funded close, or the surviving
claim on a debt-funded close. Several things explicitly stay out:

- **Margin / collateral** on a USD-funded close — returned to
  `balances[user]` immediately via `marginCredit` (see
  `QueueLib.settle`: `marginOut = size256`). The user can withdraw or
  reuse it without waiting on the queue.
- **Fees ahead of queued winners** — never paid. Every winner pays the
  2% win fee, but it reaches stakers and the dev only when the queue is
  empty and the LP can fund it as well; otherwise it isn't paid out, and
  the winner's queued claim is that much smaller. Loss and liquidation
  fees are waived while the queue is non-empty.
- **USD-funded losses while queue non-empty** — earmarked in
  `sideBucket` instead of becoming free LP cash. They still credit
  tracked LP in full when they settle; harvest uses available
  queue-backing cash and debits `sideBucket` first.

<figure style="margin:22px 0">
<img
src="data:image/svg+xml;base64,PHN2ZyB2aWV3Ym94PSIwIDAgNzYwIDQ0MCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlRocmVlLWJ1Y2tldCBtb2RlbCBkaWFncmFtIiBzdHlsZT0id2lkdGg6MTAwJTtoZWlnaHQ6YXV0bztkaXNwbGF5OmJsb2NrO2JhY2tncm91bmQ6I0ZBRjZFRDtib3JkZXI6MXB4IHNvbGlkICNENENCQkE7Ym9yZGVyLXJhZGl1czo2cHgiPgogICAgICAgICAgPGRlZnM+CiAgICAgICAgICAgIDxtYXJrZXIgaWQ9ImFyU1FnIiB2aWV3Ym94PSIwIDAgMTAgMTAiIHJlZng9IjkiIHJlZnk9IjUiIG1hcmtlcndpZHRoPSI2IiBtYXJrZXJoZWlnaHQ9IjYiIG9yaWVudD0iYXV0byI+PHBhdGggZD0iTSAwIDAgTCAxMCA1IEwgMCAxMCB6IiBmaWxsPSIjNUY1NjRCIiAvPjwvbWFya2VyPgogICAgICAgICAgICA8bWFya2VyIGlkPSJhclNRYnIiIHZpZXdib3g9IjAgMCAxMCAxMCIgcmVmeD0iOSIgcmVmeT0iNSIgbWFya2Vyd2lkdGg9IjYiIG1hcmtlcmhlaWdodD0iNiIgb3JpZW50PSJhdXRvIj48cGF0aCBkPSJNIDAgMCBMIDEwIDUgTCAwIDEwIHoiIGZpbGw9IiM3QTYyMzUiIC8+PC9tYXJrZXI+CiAgICAgICAgICA8L2RlZnM+CiAgICAgICAgICA8dGV4dCB4PSIxODAiIHk9IjM0IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZm9udC13ZWlnaHQ9IjcwMCIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9Im1pZGRsZSIgbGV0dGVyLXNwYWNpbmc9Ii4wNGVtIj5VU0QtRlVOREVEIExPU1MgLyBMSVFVSURBVElPTjwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjU4MCIgeT0iMzQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmb250LXdlaWdodD0iNzAwIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBsZXR0ZXItc3BhY2luZz0iLjA0ZW0iPldJTk5JTkcgQ0xPU0U8L3RleHQ+CiAgICAgICAgICA8bGluZSB4MT0iMTgwIiB5MT0iNDQiIHgyPSIxODAiIHkyPSI3NCIgc3Ryb2tlPSIjNUY1NjRCIiBzdHJva2Utd2lkdGg9IjEuNSIgbWFya2VyLWVuZD0idXJsKCNhclNRZykiPjwvbGluZT4KICAgICAgICAgIDxsaW5lIHgxPSI1ODAiIHkxPSI0NCIgeDI9IjU4MCIgeTI9Ijc0IiBzdHJva2U9IiM1RjU2NEIiIHN0cm9rZS13aWR0aD0iMS41IiBtYXJrZXItZW5kPSJ1cmwoI2FyU1FnKSI+PC9saW5lPgogICAgICAgICAgPHRleHQgeD0iMTgwIiB5PSIxMDAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5pZiBxdWV1ZSBlbXB0eTwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjU4MCIgeT0iMTAwIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9Im1pZGRsZSI+aWYgcXVldWUgZW1wdHkgQU5EIHNvbHZlbnQ8L3RleHQ+CiAgICAgICAgICA8cGF0aCBkPSJNIDE4MCAxMTAgUSAxODAgMTMwIDEwMCAxNjUiIHN0cm9rZT0iIzVGNTY0QiIgc3Ryb2tlLXdpZHRoPSIxLjUiIGZpbGw9Im5vbmUiIG1hcmtlci1lbmQ9InVybCgjYXJTUWcpIiAvPgogICAgICAgICAgPHBhdGggZD0iTSAxODAgMTEwIFEgMTgwIDEzMCAzMjAgMTY1IiBzdHJva2U9IiM1RjU2NEIiIHN0cm9rZS13aWR0aD0iMS41IiBmaWxsPSJub25lIiBtYXJrZXItZW5kPSJ1cmwoI2FyU1FnKSIgLz4KICAgICAgICAgIDxwYXRoIGQ9Ik0gNTgwIDExMCBRIDU4MCAxMzAgNDYwIDE2NSIgc3Ryb2tlPSIjNUY1NjRCIiBzdHJva2Utd2lkdGg9IjEuNSIgZmlsbD0ibm9uZSIgbWFya2VyLWVuZD0idXJsKCNhclNRZykiIC8+CiAgICAgICAgICA8cGF0aCBkPSJNIDU4MCAxMTAgUSA1ODAgMTMwIDY2MCAxNjUiIHN0cm9rZT0iIzVGNTY0QiIgc3Ryb2tlLXdpZHRoPSIxLjUiIGZpbGw9Im5vbmUiIG1hcmtlci1lbmQ9InVybCgjYXJTUWcpIiAvPgogICAgICAgICAgPHRleHQgeD0iMTE1IiB5PSIxNDAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj55ZXM8L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSIyNDUiIHk9IjE0MCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM3QTcwNjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPm5vPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iNTAwIiB5PSIxNDAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj55ZXM8L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSI2NDAiIHk9IjE0MCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM3QTcwNjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPm5vPC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iMjAiIHk9IjE3MCIgd2lkdGg9IjE2MCIgaGVpZ2h0PSIxMDAiIHJ4PSI2IiBmaWxsPSJyZ2JhKDQ1LDk1LDU4LDAuMDgpIiBzdHJva2U9IiMyRDVGM0EiIHN0cm9rZS13aWR0aD0iMS41IiAvPgogICAgICAgICAgPHRleHQgeD0iMTAwIiB5PSIyMDAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjE0IiBmb250LXdlaWdodD0iNzAwIiBmaWxsPSIjMkQ1RjNBIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5MUCBjYXNoPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iMTAwIiB5PSIyMjIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5mcmVlIHRyZWFzdXJ5PC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iMTAwIiB5PSIyNDgiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBmb250LXN0eWxlPSJpdGFsaWMiPmNhbm5vdCBnbyBuZWdhdGl2ZTwvdGV4dD4KICAgICAgICAgIDxyZWN0IHg9IjI0MCIgeT0iMTcwIiB3aWR0aD0iMTYwIiBoZWlnaHQ9IjEwMCIgcng9IjYiIGZpbGw9InJnYmEoMTIyLDk4LDUzLDAuMDgpIiBzdHJva2U9IiM3QTYyMzUiIHN0cm9rZS13aWR0aD0iMS41IiAvPgogICAgICAgICAgPHRleHQgeD0iMzIwIiB5PSIyMDAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjE0IiBmb250LXdlaWdodD0iNzAwIiBmaWxsPSIjN0E2MjM1IiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5zaWRlQnVja2V0PC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iMzIwIiB5PSIyMjIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5wYXJrZWQgbG9zcyBwcm9jZWVkczwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjMyMCIgeT0iMjQ4IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzdBNzA2MCIgdGV4dC1hbmNob3I9Im1pZGRsZSIgZm9udC1zdHlsZT0iaXRhbGljIj5kcmFpbmVkIGJ5IGhhcnZlc3Q8L3RleHQ+CiAgICAgICAgICA8cmVjdCB4PSI0MDAiIHk9IjE3MCIgd2lkdGg9IjE2MCIgaGVpZ2h0PSIxMDAiIHJ4PSI2IiBmaWxsPSJub25lIiBzdHJva2U9IiM3QTcwNjAiIHN0cm9rZS13aWR0aD0iMSIgc3Ryb2tlLWRhc2hhcnJheT0iNCAzIiAvPgogICAgICAgICAgPHRleHQgeD0iNDgwIiB5PSIyMDUiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEzIiBmb250LXdlaWdodD0iNjAwIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5wYXkgdXNlciBkaXJlY3Q8L3RleHQ+CiAgICAgICAgICA8dGV4dCB4PSI0ODAiIHk9IjIyNiIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM3QTcwNjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZvbnQtc3R5bGU9Iml0YWxpYyI+ZGViaXRzIExQIGNhc2g8L3RleHQ+CiAgICAgICAgICA8cmVjdCB4PSI1ODAiIHk9IjE3MCIgd2lkdGg9IjE2MCIgaGVpZ2h0PSIxMDAiIHJ4PSI2IiBmaWxsPSJyZ2JhKDEzOSwzMiwzMiwwLjA4KSIgc3Ryb2tlPSIjOEIyMDIwIiBzdHJva2Utd2lkdGg9IjEuNSIgLz4KICAgICAgICAgIDx0ZXh0IHg9IjY2MCIgeT0iMjAwIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxNCIgZm9udC13ZWlnaHQ9IjcwMCIgZmlsbD0iIzhCMjAyMCIgdGV4dC1hbmNob3I9Im1pZGRsZSI+cGF5b3V0IHF1ZXVlPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iNjYwIiB5PSIyMjIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5GSUZPIG9mIHVucGFpZCB3aW5zPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iNjYwIiB5PSIyNDgiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBmb250LXN0eWxlPSJpdGFsaWMiPnVzZXIgb3dlZCBidXQgdW5wYWlkPC90ZXh0PgogICAgICAgICAgPHBhdGggZD0iTSAzMjAgMjcyIEMgMzIwIDMyMCwgNjYwIDMyMCwgNjYwIDI3MiIgc3Ryb2tlPSIjN0E2MjM1IiBzdHJva2Utd2lkdGg9IjEuNSIgZmlsbD0ibm9uZSIgbWFya2VyLWVuZD0idXJsKCNhclNRYnIpIiAvPgogICAgICAgICAgPHRleHQgeD0iNDkwIiB5PSIzMzgiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmb250LXdlaWdodD0iNjAwIiBmaWxsPSIjN0E2MjM1IiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5oYXJ2ZXN0PC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iNDkwIiB5PSIzNTMiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBmb250LXN0eWxlPSJpdGFsaWMiPmRyYWlucyBzaWRlQnVja2V0IGludG8gcXVldWUgcGF5b3V0cyAoYW55b25lIGNhbiBjYWxsKTwvdGV4dD4KICAgICAgICAgIDxsaW5lIHgxPSI2MCIgeTE9IjM3NiIgeDI9IjcwMCIgeTI9IjM3NiIgc3Ryb2tlPSIjRDRDQkJBIiBzdHJva2Utd2lkdGg9IjEiPjwvbGluZT4KICAgICAgICAgIDx0ZXh0IHg9IjM4MCIgeT0iNDAwIiBmb250LWZhbWlseT0idWktbW9ub3NwYWNlLE1lbmxvLG1vbm9zcGFjZSIgZm9udC1zaXplPSIxMiIgZmlsbD0iIzJBMjUyMCIgdGV4dC1hbmNob3I9Im1pZGRsZSI+bmV0IExQIGVxdWl0eSA9IExQIGNhc2ggKGluY2wuIHNpZGVCdWNrZXQpIOKIkiBxdWV1ZVRvdGFsPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iMzgwIiB5PSI0MjAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmb250LXN0eWxlPSJpdGFsaWMiIGZpbGw9IiM4QjIwMjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkNBTiBnbyBuZWdhdGl2ZTogdGhhdCYjMzk7cyB0aGUgTWFydGluZ2FsZXIgJnF1b3Q7dGVtcG9yYXJ5IGluc29sdmVuY3kmcXVvdDsgYnkgZGVzaWduPC90ZXh0PgogICAgICAgIDwvc3ZnPg==" />
<figcaption>USD-funded loss/liq proceeds become LP cash (queue empty) or
park in <code>sideBucket</code> (queue active); debt-funded losses bring
in no cash and only shrink the user's queue claim (a liquidation wipes
it). Wins pay direct from LP cash when solvent, else queue. Harvest pays
queued claims from available backing cash and debits
<code>sideBucket</code> first.</figcaption>
</figure>

## Winning closes

When a user closes at a profit, the 2% win fee comes off the profit
whatever the LP's state. Then:

1.  If the queue is empty: pay the user immediately from the LP's free
    cash, up to the payout. The fee goes to stakers and the dev only if
    free cash covers it as well; otherwise it isn't paid out.
2.  Append whatever the LP couldn't pay (the whole payout if the queue
    is non-empty) to the back of the queue as `(user, payout)`. LP cash
    is unchanged for the queued part.

A debt-funded position settles the same way, except the LP owes its
whole surviving claim: margin plus profit after the win fee, or margin
minus the loss. The queue claim it consumed at open was contingent
collateral, not money the user held.

## Losing closes & liquidations

When a USD-funded position closes at a loss (or is liquidated):

1.  If the queue is empty: the LP-retained slice (loss minus 2% fee)
    becomes LP cash directly.
2.  If the queue is non-empty: the loss proceeds stay in `treasury` but
    are earmarked in `sideBucket` for queued payouts instead of becoming
    free LP cash, and the loss or liquidation fee is waived. They still
    count toward tracked LP when they settle. PAPER mint still fires for
    realised losses, including insolvent close losses and liquidations;
    the cash routing to `sideBucket` does not suppress PAPER emission.

A debt-funded loss or liquidation brings in no cash: the destroyed part
of the user's queue claim simply stops being owed, so nothing becomes LP
cash or goes to `sideBucket`. On a losing close, the surviving claim is
paid or queued like a win, and the 2% LP-side loss fee is paid from free
LP cash only when the queue is empty and that cash covers the surviving
claim plus the fee; otherwise it is waived. A liquidation destroys the
whole claim and charges no fee.

## Harvest

A keeper periodically calls `harvest(maxEntries)`:

1.  Walk the queue head forward, paying out each entry `(user, amount)`
    from available queue-backing cash.
2.  Debit `sideBucket` first for the amount paid. If available backing
    cash runs out before the queue is clear, stop. Future losses or
    freed cash can fund later harvests.
3.  If the queue empties with `sideBucket > 0`, the residual is released
    back into ordinary LP cash. Neither harvest nor this release changes
    tracked LP; the loss already counted when it settled.

Harvest is permissionless; anyone can run it, though the caller isn't
paid. The protocol's queue-harvest keeper calls `harvest(32)` on new
blocks whenever there is cash to pay out, so users don't have to.

## Invariants

- `treasury` and `sideBucket` are unsigned, so neither can go negative.
- Free LP cash for new payouts (`lpBankrollAvailable()`) is zero
  whenever anything is queued, so a new winner can never be paid ahead
  of earlier queued ones.
- Net LP equity = LP cash (including `sideBucket`) − `totalQueued`.
  **This can go negative**; that's the Martingaler "temporary
  insolvency" by design.

## What the user sees

Opening a position is unaffected by queue state except for normal OI
caps and debt-queue gas limits. Closing at a profit may either pay you
directly or queue you, depending on solvency. The UI shows both an
"available" balance (paid out) and a "queued" balance (waiting on
harvest); both are spendable for new opens, because queued balance can
be consumed as position collateral.

Source: `contracts/src/QueueLib.sol` and the close/liquidate flows in
`contracts/src/Exchange.sol`.
