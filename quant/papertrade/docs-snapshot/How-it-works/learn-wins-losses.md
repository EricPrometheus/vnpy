---
slug: learn/wins-losses
title: "Wins and losses"
section: "How it works"
source: https://docs.papertrade.xyz/#/learn/wins-losses
fetched: 2026-10-14
---

# Wins and losses

> What happens at close: what you keep, what the protocol takes, and what you receive on losses.

## Winning closes

Your raw gain is the price move multiplied by your position notional.
Before the protocol credits the gain to your account, it applies an
**asymmetric impact**: a smooth haircut that scales with how far price
moved between entry and exit. Bigger moves keep more of the raw gain.
Tiny moves are scaled the most. A **2% win fee** then comes off the gain
that remains.

That is everything the protocol takes from your trade. Neither is a
percentage fee on notional or a spread on the price you see: both scale
the realised gain, and they only ever apply to gains.

<figure style="margin:22px 0">
<img
src="data:image/svg+xml;base64,PHN2ZyB2aWV3Ym94PSIwIDAgNzYwIDI4MCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IldpbnMgYW5kIGxvc3NlcyBjb21wYXJpc29uIiBzdHlsZT0id2lkdGg6MTAwJTtoZWlnaHQ6YXV0bztkaXNwbGF5OmJsb2NrO2JhY2tncm91bmQ6I0ZBRjZFRDtib3JkZXI6MXB4IHNvbGlkICNENENCQkE7Ym9yZGVyLXJhZGl1czo2cHgiPgogICAgICAgICAgPHJlY3QgeD0iMjAiIHk9IjIwIiB3aWR0aD0iMzUwIiBoZWlnaHQ9IjI0MCIgcng9IjgiIGZpbGw9InJnYmEoNDUsOTUsNTgsMC4wNCkiIHN0cm9rZT0iIzJENUYzQSIgc3Ryb2tlLXdpZHRoPSIxIiBzdHJva2UtZGFzaGFycmF5PSI0IDMiIC8+CiAgICAgICAgICA8dGV4dCB4PSIxOTUiIHk9IjUwIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC13ZWlnaHQ9IjcwMCIgZmlsbD0iIzJENUYzQSIgdGV4dC1hbmNob3I9Im1pZGRsZSIgbGV0dGVyLXNwYWNpbmc9Ii4wNWVtIiBmb250LXNpemU9IjEyIj5XSU5OSU5HIENMT1NFPC90ZXh0PgoKICAgICAgICAgIDx0ZXh0IHg9IjQwIiB5PSI5MCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM3QTcwNjAiPlJhdyBnYWluPC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iNDAiIHk9Ijk2IiB3aWR0aD0iMzEwIiBoZWlnaHQ9IjI4IiBmaWxsPSJyZ2JhKDQ1LDk1LDU4LDAuMjUpIiBzdHJva2U9IiMyRDVGM0EiIHN0cm9rZS13aWR0aD0iMS4yIiAvPgoKICAgICAgICAgIDx0ZXh0IHg9IjQwIiB5PSIxNTIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIj5Zb3UgcmVjZWl2ZTwvdGV4dD4KICAgICAgICAgIDxyZWN0IHg9IjQwIiB5PSIxNTgiIHdpZHRoPSIyODAiIGhlaWdodD0iMjgiIGZpbGw9InJnYmEoNDUsOTUsNTgsMC4yNSkiIHN0cm9rZT0iIzJENUYzQSIgc3Ryb2tlLXdpZHRoPSIxLjIiIC8+CiAgICAgICAgICA8cmVjdCB4PSIzMjAiIHk9IjE1OCIgd2lkdGg9IjMwIiBoZWlnaHQ9IjI4IiBmaWxsPSJyZ2JhKDEyMiw5OCw1MywwLjQ1KSIgc3Ryb2tlPSIjN0E2MjM1IiBzdHJva2Utd2lkdGg9IjEuMiIgLz4KCiAgICAgICAgICA8cGF0aCBkPSJNIDMyMCAxOTIgTCAzMjAgMTk4IEwgMzUwIDE5OCBMIDM1MCAxOTIiIHN0cm9rZT0iIzdBNjIzNSIgc3Ryb2tlLXdpZHRoPSIxIiBmaWxsPSJub25lIiAvPgogICAgICAgICAgPHRleHQgeD0iMzM1IiB5PSIyMTQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E2MjM1IiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBmb250LXN0eWxlPSJpdGFsaWMiPmltcGFjdCArIGZlZTwvdGV4dD4KCiAgICAgICAgICA8dGV4dCB4PSIxOTUiIHk9IjI0NCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTEiIGZpbGw9IiM1RjU2NEIiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkJpZ2dlciBwcmljZSBtb3ZlcyBrZWVwIG1vcmUgb2YgdGhlIGdhaW4uPC90ZXh0PgoKICAgICAgICAgIDxyZWN0IHg9IjM5MCIgeT0iMjAiIHdpZHRoPSIzNTAiIGhlaWdodD0iMjQwIiByeD0iOCIgZmlsbD0icmdiYSgxMzksMzIsMzIsMC4wNCkiIHN0cm9rZT0iIzhCMjAyMCIgc3Ryb2tlLXdpZHRoPSIxIiBzdHJva2UtZGFzaGFycmF5PSI0IDMiIC8+CiAgICAgICAgICA8dGV4dCB4PSI1NjUiIHk9IjUwIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC13ZWlnaHQ9IjcwMCIgZmlsbD0iIzhCMjAyMCIgdGV4dC1hbmNob3I9Im1pZGRsZSIgbGV0dGVyLXNwYWNpbmc9Ii4wNWVtIiBmb250LXNpemU9IjEyIj5MT1NJTkcgQ0xPU0U8L3RleHQ+CgogICAgICAgICAgPHRleHQgeD0iNDEwIiB5PSI5MCIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM3QTcwNjAiPlJhdyBsb3NzPC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iNDEwIiB5PSI5NiIgd2lkdGg9IjMxMCIgaGVpZ2h0PSIyOCIgZmlsbD0icmdiYSgxMzksMzIsMzIsMC4yNSkiIHN0cm9rZT0iIzhCMjAyMCIgc3Ryb2tlLXdpZHRoPSIxLjIiIC8+CgogICAgICAgICAgPHRleHQgeD0iNDEwIiB5PSIxNTIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E3MDYwIj5QYWlkIHRvIExQPC90ZXh0PgogICAgICAgICAgPHJlY3QgeD0iNDEwIiB5PSIxNTgiIHdpZHRoPSIzMTAiIGhlaWdodD0iMjgiIGZpbGw9InJnYmEoMTM5LDMyLDMyLDAuMjUpIiBzdHJva2U9IiM4QjIwMjAiIHN0cm9rZS13aWR0aD0iMS4yIiAvPgoKICAgICAgICAgIDx0ZXh0IHg9IjU2NSIgeT0iMjE0IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZm9udC13ZWlnaHQ9IjYwMCIgZmlsbD0iIzJENUYzQSIgdGV4dC1hbmNob3I9Im1pZGRsZSI+KyB5b3UgcmVjZWl2ZSBQQVBFUiBmb3IgdGhlIGxvc3M8L3RleHQ+CgogICAgICAgICAgPHRleHQgeD0iNTY1IiB5PSIyNDQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5ObyBoYWlyY3V0LCBubyBleHRyYSBmZWUuPC90ZXh0PgogICAgICAgIDwvc3ZnPg==" />
</figure>

## Losing closes

Your raw loss is the price move multiplied by your position notional.
Nothing extra is taken from you on top of that loss. For a position
opened from your available balance, when the payout queue is empty a 2%
LP-side fee is carved from the LP's gain on the loss; when the queue is
active, the fee is waived and the lost margin is held in `sideBucket`
for queued payouts. For a position opened from your queued balance, the
lost part of that queued balance is cancelled, and the 2% LP-side fee is
paid from free LP cash only when the queue is empty and that cash covers
both what you're owed back and the fee.

You also receive PAPER tokens for the realised loss. The amount depends
on where tracked LP is on its [emissions
curve](#/learn/paper-emissions): the lower the LP, the more PAPER you
mint per dollar of eligible loss basis. Every loss counts toward tracked
LP when it settles, including while the queue is active.

## Why it's called asymmetric

Wins are scaled (a haircut). Losses pay the full PnL but face no scaling
on top. The cost of trading lives entirely on the win side, scaled by
how much you actually won.

For the exact mechanics see [Asymmetric impact
PnL](#/how/asymmetric-impact).
