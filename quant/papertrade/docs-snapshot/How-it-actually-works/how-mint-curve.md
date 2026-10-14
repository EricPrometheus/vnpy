---
slug: how/mint-curve
title: "Mint curve"
section: "How it actually works"
source: https://docs.papertrade.xyz/#/how/mint-curve
fetched: 2026-10-14
---

# Mint curve

> The flat-then-ratchet curve that turns realised loss basis into PAPER supply. Early activity mints at a constant rate while tracked LP is underwater or small; later activity mints asymptotically less.

## The shape

The curve has two regions, parametrised by four constants in
`PaperTokenomics`:

- **Flat region** (when `trackedLpUsd < lpFlatThresholdUsd`, including
  negative): mint rate is the constant
  `flatRate = 100 PAPER per $1 of mint basis`. The mint basis is the
  user's eligible realised loss, not necessarily the amount credited to
  `trackedLpUsd`.
- **Ratchet region** (when `trackedLpUsd ≥ lpFlatThresholdUsd`): rate
  decays as the high-water-mark of cumulative LP gain past the threshold
  (`tailProgressUsd`) grows. The closed-form rate at HWM `H` is
  `flatRate · (S / (S + H))²` where `S = tailDecayScaleUsd`.

Live defaults: `lpFlatThresholdUsd = $2M`, `flatRate = 100`,
`tailDecayScaleUsd = $120M`.

<figure style="margin:22px 0">
<img
src="data:image/svg+xml;base64,PHN2ZyB2aWV3Ym94PSIwIDAgNzAwIDM2MCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiByb2xlPSJpbWciIGFyaWEtbGFiZWw9Ik1pbnQgcmF0ZSB2cyBMUCBiYWxhbmNlIiBzdHlsZT0id2lkdGg6MTAwJTtoZWlnaHQ6YXV0bztkaXNwbGF5OmJsb2NrO2JhY2tncm91bmQ6I0ZBRjZFRDtib3JkZXI6MXB4IHNvbGlkICNENENCQkE7Ym9yZGVyLXJhZGl1czo2cHgiPgogICAgICAgICAgPHJlY3QgeD0iNTAiIHk9IjMwIiB3aWR0aD0iMjkuNSIgaGVpZ2h0PSIyODAiIGZpbGw9InJnYmEoMTM5LDMyLDMyLDAuMDYpIiAvPgogICAgICAgICAgPHJlY3QgeD0iNzkuNSIgeT0iMzAiIHdpZHRoPSIxMS44IiBoZWlnaHQ9IjI4MCIgZmlsbD0icmdiYSgxMjIsOTgsNTMsMC4wOCkiIC8+CiAgICAgICAgICA8ZyBzdHJva2U9InJnYmEoNDIsMzcsMzIsMC4xMCkiIHN0cm9rZS13aWR0aD0iMSI+CiAgICAgICAgICAgIDxsaW5lIHgxPSI1MCIgeTE9IjU1LjUiIHgyPSI2NzAiIHkyPSI1NS41Ij48L2xpbmU+CiAgICAgICAgICAgIDxsaW5lIHgxPSI1MCIgeTE9IjExOS4xIiB4Mj0iNjcwIiB5Mj0iMTE5LjEiPjwvbGluZT4KICAgICAgICAgICAgPGxpbmUgeDE9IjUwIiB5MT0iMTgyLjciIHgyPSI2NzAiIHkyPSIxODIuNyI+PC9saW5lPgogICAgICAgICAgICA8bGluZSB4MT0iNTAiIHkxPSIyNDYuNCIgeDI9IjY3MCIgeTI9IjI0Ni40Ij48L2xpbmU+CiAgICAgICAgICA8L2c+CiAgICAgICAgICA8ZyBzdHJva2U9InJnYmEoNDIsMzcsMzIsMC4wNikiIHN0cm9rZS13aWR0aD0iMSI+CiAgICAgICAgICAgIDxsaW5lIHgxPSIxMzguNiIgeTE9IjMwIiB4Mj0iMTM4LjYiIHkyPSIzMTAiPjwvbGluZT4KICAgICAgICAgICAgPGxpbmUgeDE9IjIyNy4xIiB5MT0iMzAiIHgyPSIyMjcuMSIgeTI9IjMxMCI+PC9saW5lPgogICAgICAgICAgICA8bGluZSB4MT0iMzc0LjgiIHkxPSIzMCIgeDI9IjM3NC44IiB5Mj0iMzEwIj48L2xpbmU+CiAgICAgICAgICAgIDxsaW5lIHgxPSI1MjIuNCIgeTE9IjMwIiB4Mj0iNTIyLjQiIHkyPSIzMTAiPjwvbGluZT4KICAgICAgICAgICAgPGxpbmUgeDE9IjY3MCIgeTE9IjMwIiB4Mj0iNjcwIiB5Mj0iMzEwIj48L2xpbmU+CiAgICAgICAgICA8L2c+CiAgICAgICAgICA8ZyBmb250LWZhbWlseT0idWktbW9ub3NwYWNlLE1lbmxvLG1vbm9zcGFjZSIgZm9udC1zaXplPSIxMSIgZmlsbD0iIzdBNzA2MCIgdGV4dC1hbmNob3I9ImVuZCI+CiAgICAgICAgICAgIDx0ZXh0IHg9IjQ0IiB5PSI1OSI+MTAwPC90ZXh0PgogICAgICAgICAgICA8dGV4dCB4PSI0NCIgeT0iMTIzIj43NTwvdGV4dD4KICAgICAgICAgICAgPHRleHQgeD0iNDQiIHk9IjE4NiI+NTA8L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjQ0IiB5PSIyNTAiPjI1PC90ZXh0PgogICAgICAgICAgICA8dGV4dCB4PSI0NCIgeT0iMzEzIj4wPC90ZXh0PgogICAgICAgICAgPC9nPgogICAgICAgICAgPGcgZm9udC1mYW1pbHk9InVpLW1vbm9zcGFjZSxNZW5sbyxtb25vc3BhY2UiIGZvbnQtc2l6ZT0iMTEiIGZpbGw9IiM3QTcwNjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPgogICAgICAgICAgICA8dGV4dCB4PSI1MCIgeT0iMzI4Ij7iiJIkNU08L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9Ijc5LjUiIHk9IjMyOCI+JDA8L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjEzOC42IiB5PSIzMjgiPiQxME08L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjIyNy4xIiB5PSIzMjgiPiQyNU08L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjM3NC44IiB5PSIzMjgiPiQ1ME08L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjUyMi40IiB5PSIzMjgiPiQ3NU08L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjY3MCIgeT0iMzI4Ij4kMTAwTTwvdGV4dD4KICAgICAgICAgIDwvZz4KICAgICAgICAgIDxsaW5lIHgxPSI3OS41IiB5MT0iMzAiIHgyPSI3OS41IiB5Mj0iMzEwIiBzdHJva2U9IiM4QjIwMjAiIHN0cm9rZS13aWR0aD0iMS41IiBzdHJva2UtZGFzaGFycmF5PSI0LDQiPjwvbGluZT4KICAgICAgICAgIDx0ZXh0IHg9Ijc2IiB5PSIyNiIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM4QjIwMjAiIHRleHQtYW5jaG9yPSJlbmQiPkxQPSQwPC90ZXh0PgogICAgICAgICAgPGxpbmUgeDE9IjkxLjMiIHkxPSIzMCIgeDI9IjkxLjMiIHkyPSIzMTAiIHN0cm9rZT0iIzdBNjIzNSIgc3Ryb2tlLXdpZHRoPSIxLjUiIHN0cm9rZS1kYXNoYXJyYXk9IjQsNCI+PC9saW5lPgogICAgICAgICAgPHRleHQgeD0iOTUiIHk9IjI2IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzdBNjIzNSI+ZmxhdCDihpIgdGFpbCAoJDJNKTwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjM4MCIgeT0iNTAiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmb250LXdlaWdodD0iNjAwIiBmaWxsPSIjOTk4Qzc2IiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBsZXR0ZXItc3BhY2luZz0iLjA1ZW0iPlRBSUwgKGFzeW1wdG90aWMgZGVjYXkpPC90ZXh0PgogICAgICAgICAgPHBhdGggZD0iTSA1MCA1NS41IEwgOTEuMyA1NS41IEwgOTcuMiA1OS43IEwgMTA5LjEgNjcuNyBMIDEzOC42IDg2LjMgTCAxNjguMSAxMDIuOCBMIDE5Ny42IDExNy42IEwgMjU2LjcgMTQyLjcgTCAzMTUuNyAxNjMuMiBMIDM3NC44IDE4MC4xIEwgNDkyLjkgMjA2LjIgTCA2NzAgMjMyLjkiIHN0cm9rZT0iIzJENUYzQSIgc3Ryb2tlLXdpZHRoPSIyLjUiIGZpbGw9Im5vbmUiIHN0cm9rZS1saW5lam9pbj0icm91bmQiIC8+CiAgICAgICAgICA8ZyBmaWxsPSIjMkQ1RjNBIj4KICAgICAgICAgICAgPGNpcmNsZSBjeD0iOTEuMyIgY3k9IjU1LjUiIHI9IjMuNSI+PC9jaXJjbGU+CiAgICAgICAgICAgIDxjaXJjbGUgY3g9IjEzOC42IiBjeT0iODYuMyIgcj0iMy41Ij48L2NpcmNsZT4KICAgICAgICAgICAgPGNpcmNsZSBjeD0iMzc0LjgiIGN5PSIxODAuMSIgcj0iMy41Ij48L2NpcmNsZT4KICAgICAgICAgICAgPGNpcmNsZSBjeD0iNjcwIiBjeT0iMjMyLjkiIHI9IjMuNSI+PC9jaXJjbGU+CiAgICAgICAgICA8L2c+CiAgICAgICAgICA8ZyBmb250LWZhbWlseT0idWktbW9ub3NwYWNlLE1lbmxvLG1vbm9zcGFjZSIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzJENUYzQSI+CiAgICAgICAgICAgIDx0ZXh0IHg9IjE0NiIgeT0iODAiPjg4IC8kPC90ZXh0PgogICAgICAgICAgICA8dGV4dCB4PSIzODIiIHk9IjE3NCI+NTEgLyQ8L3RleHQ+CiAgICAgICAgICAgIDx0ZXh0IHg9IjY2NCIgeT0iMjI2IiB0ZXh0LWFuY2hvcj0iZW5kIj4zMCAvJDwvdGV4dD4KICAgICAgICAgICAgPHRleHQgeD0iOTgiIHk9IjUwIj4xMDAgLyQ8L3RleHQ+CiAgICAgICAgICA8L2c+CiAgICAgICAgICA8dGV4dCBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZm9udC13ZWlnaHQ9IjYwMCIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9Im1pZGRsZSIgdHJhbnNmb3JtPSJyb3RhdGUoLTkwIDE4IDE3MCkiIHg9IjE4IiB5PSIxNzAiPlBBUEVSIHBlciAkMSBtaW50IGJhc2lzPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iMzYwIiB5PSIzNTIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjExIiBmb250LXdlaWdodD0iNjAwIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj50cmFja2VkTHBVc2Q8L3RleHQ+CiAgICAgICAgPC9zdmc+" />
<figcaption>Marginal mint rate vs tracked LP, with defaults
<code>flatRate=100</code>, <code>threshold=$2M</code>,
<code>S=$120M</code>. Insolvent region (tracked LP &lt; 0) and flat
region both mint at the full <strong>100 PAPER/$</strong> of eligible
loss basis; the tail decays as <code>100 · (S/(S+H))²</code> where
<code>H = tailProgressUsd</code>.</figcaption>
</figure>

## One-way ratchet (v2)

`tailProgressUsd` is a high-water-mark that never decreases: staker
drains debit `trackedLpUsd` but **do not** reduce `tailProgressUsd`.
Once the cumulative tail-region gain has advanced, the rate is
permanently decayed by that amount. Concrete consequence: cumulative
tail-region losses of \$100M ⇒ HWM stays at \$100M ⇒ the rate is now
`100 · (120/220)² ≈ 30 PAPER/$` regardless of how often the LP got
drained to stakers in between.

**Early traders mint at materially higher rates than late traders.** By
design.

## What counts as "loss"

For a close, the mint basis is the user's eligible realised loss after
any LP-side loss-fee carve; a liquidation always mints on the full lost
margin. On a USD-funded losing close while the queue is empty, the 2%
loss-branch fee is carved from LP's side, so PAPER mints on
`rawLoss − fee` and tracked LP advances by that same amount. On a
USD-funded losing close while the queue is active, no fee is taken and
the loss is earmarked in `sideBucket`; PAPER mints on the full loss and
`trackedLpUsd` advances by the same amount. `sideBucket` only decides
that this cash funds queued payouts first; neither harvest nor the
release of any residual changes `trackedLpUsd`. Liquidations mint on the
lost margin in full, regardless of queue state; tracked LP advances by
that margin net of the 2% fee when one is charged. Debt-funded losing
closes mint on the destroyed portion of the user's queue claim, net of
the loss fee when one is charged, and tracked LP advances by the same
amount. A debt-funded liquidation destroys the whole claim, charges no
fee, and mints on all of it.
