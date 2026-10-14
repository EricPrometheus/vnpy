---
slug: learn/paper-emissions
title: "Paper Emissions"
section: "How it works"
source: https://docs.papertrade.xyz/#/learn/paper-emissions
fetched: 2026-10-14
---

# Paper Emissions

> Why PAPER exists, how you earn it, and why the rate is biggest at the start.

## A fair launch by construction

PAPER starts at **zero supply**. No pre-mint, no team allocation, no VC
allocation, no airdrop, no vesting. Every token that will ever exist has
to be minted through the emissions curve described below, and the only
people who can trigger a mint are the traders who close at a loss or get
liquidated. The supply is purely community-owned by definition. At
launch PAPER can't be transferred between wallets, only staked and
unstaked.

## Why PAPER exists

PAPER is the LP's fee-claim token. Staking it gives you a pro-rata share
of the protocol's future revenue. There is no other path to LP exposure:
minting PAPER is how the protocol bootstraps an LP without any upfront
capital, by routing a token reward to the people who put money in
(which, in this design, means the people who lose trades).

## How you earn it

PAPER mints to your account whenever you close a trade at a loss or get
liquidated. Nothing else mints PAPER. The amount minted scales with your
eligible realised loss basis: bigger losses mint more PAPER.

## When the rate is highest

The mint rate isn't fixed. It depends on where the LP is sitting:

- While tracked LP is below **\$2M** (including any time it's
  underwater), the rate is a flat **100 PAPER per \$1 of eligible loss
  basis**.
- Above \$2M, the rate decays smoothly as the LP grows. The further the
  LP gets, the less PAPER each new dollar of loss mints.

Early traders earn materially more PAPER per dollar lost than late
traders. By design: early activity carries the most variance risk and is
rewarded the most.

<figure style="margin:22px 0">
<img
src="data:image/svg+xml;base64,PHN2ZyB2aWV3Ym94PSIwIDAgNzAwIDMwMCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiByb2xlPSJpbWciIGFyaWEtbGFiZWw9Ik1pbnQgcmF0ZSB2cyBMUCBiYWxhbmNlLCBzaW1wbGlmaWVkIiBzdHlsZT0id2lkdGg6MTAwJTtoZWlnaHQ6YXV0bztkaXNwbGF5OmJsb2NrO2JhY2tncm91bmQ6I0ZBRjZFRDtib3JkZXI6MXB4IHNvbGlkICNENENCQkE7Ym9yZGVyLXJhZGl1czo2cHgiPgogICAgICAgICAgPHJlY3QgeD0iODAiIHk9IjUwIiB3aWR0aD0iNTAiIGhlaWdodD0iMTcwIiBmaWxsPSJyZ2JhKDEzOSwzMiwzMiwwLjA2KSIgLz4KICAgICAgICAgIDxyZWN0IHg9IjEzMCIgeT0iNTAiIHdpZHRoPSI3MCIgaGVpZ2h0PSIxNzAiIGZpbGw9InJnYmEoNDUsOTUsNTgsMC4wNikiIC8+CiAgICAgICAgICA8cmVjdCB4PSIyMDAiIHk9IjUwIiB3aWR0aD0iNDYwIiBoZWlnaHQ9IjE3MCIgZmlsbD0icmdiYSgxMjIsOTgsNTMsMC4wNCkiIC8+CgogICAgICAgICAgPGxpbmUgeDE9IjgwIiB5MT0iMjIwIiB4Mj0iNjYwIiB5Mj0iMjIwIiBzdHJva2U9IiM3QTcwNjAiIHN0cm9rZS13aWR0aD0iMSI+PC9saW5lPgogICAgICAgICAgPGxpbmUgeDE9IjgwIiB5MT0iNTAiIHgyPSI4MCIgeTI9IjIyMCIgc3Ryb2tlPSIjN0E3MDYwIiBzdHJva2Utd2lkdGg9IjEiPjwvbGluZT4KCiAgICAgICAgICA8bGluZSB4MT0iMTMwIiB5MT0iNTAiIHgyPSIxMzAiIHkyPSIyMjAiIHN0cm9rZT0iIzhCMjAyMCIgc3Ryb2tlLXdpZHRoPSIxIiBzdHJva2UtZGFzaGFycmF5PSIzIDMiPjwvbGluZT4KICAgICAgICAgIDx0ZXh0IHg9IjEzMCIgeT0iNDIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjkiIGZpbGw9IiM4QjIwMjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPkxQID0gJDA8L3RleHQ+CgogICAgICAgICAgPGxpbmUgeDE9IjIwMCIgeTE9IjUwIiB4Mj0iMjAwIiB5Mj0iMjIwIiBzdHJva2U9IiM3QTYyMzUiIHN0cm9rZS13aWR0aD0iMSIgc3Ryb2tlLWRhc2hhcnJheT0iMyAzIj48L2xpbmU+CiAgICAgICAgICA8dGV4dCB4PSIyMDAiIHk9IjQyIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSI5IiBmaWxsPSIjN0E2MjM1IiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj4kMk08L3RleHQ+CgogICAgICAgICAgPHBhdGggZD0iTSA4MCA3MCBMIDIwMCA3MCBDIDI2MCA3MCwgMzYwIDE2NSwgNjYwIDE5OCIgc3Ryb2tlPSIjMkQ1RjNBIiBzdHJva2Utd2lkdGg9IjIuNSIgZmlsbD0ibm9uZSIgLz4KCiAgICAgICAgICA8dGV4dCB4PSIxNjUiIHk9IjkyIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzJENUYzQSIgdGV4dC1hbmNob3I9Im1pZGRsZSIgZm9udC13ZWlnaHQ9IjYwMCI+MTAwIC8gJDwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9IjQzMCIgeT0iMTI1IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzdBNjIzNSIgZm9udC1zdHlsZT0iaXRhbGljIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5kZWNheXMgYXMgTFAgZ3Jvd3M8L3RleHQ+CgogICAgICAgICAgPHRleHQgeD0iMTA1IiB5PSIyNDQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjOEIyMDIwIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj51bmRlcndhdGVyPC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iMTY1IiB5PSIyNDQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjMkQ1RjNBIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj5mbGF0PC90ZXh0PgogICAgICAgICAgPHRleHQgeD0iNDMwIiB5PSIyNDQiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjN0E2MjM1IiB0ZXh0LWFuY2hvcj0ibWlkZGxlIj50YWlsIChMUCBncm93aW5nIOKGkik8L3RleHQ+CgogICAgICAgICAgPHRleHQgeD0iNzQiIHk9Ijc0IiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMCIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9ImVuZCI+aGlnaGVzdDwvdGV4dD4KICAgICAgICAgIDx0ZXh0IHg9Ijc0IiB5PSIyMDIiIGZvbnQtZmFtaWx5PSJJbnRlcixzYW5zLXNlcmlmIiBmb250LXNpemU9IjEwIiBmaWxsPSIjNUY1NjRCIiB0ZXh0LWFuY2hvcj0iZW5kIj5sb3dlcjwvdGV4dD4KCiAgICAgICAgICA8dGV4dCB0cmFuc2Zvcm09InJvdGF0ZSgtOTAgMjYgMTM1KSIgeD0iMjYiIHk9IjEzNSIgZm9udC1mYW1pbHk9IkludGVyLHNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTAiIGZpbGw9IiM1RjU2NEIiIGZvbnQtd2VpZ2h0PSI2MDAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPm1pbnQgcmF0ZSAoUEFQRVIgcGVyICQxIGxvc3MgYmFzaXMpPC90ZXh0PgoKICAgICAgICAgIDx0ZXh0IHg9IjM3MCIgeT0iMjgyIiBmb250LWZhbWlseT0iSW50ZXIsc2Fucy1zZXJpZiIgZm9udC1zaXplPSIxMSIgZmlsbD0iIzVGNTY0QiIgdGV4dC1hbmNob3I9Im1pZGRsZSI+TWludCByYXRlIGlzIGhpZ2hlc3Qgd2hpbGUgdGhlIExQIGlzIHNtYWxsIG9yIHVuZGVyd2F0ZXIsIHRoZW4gZGVjYXlzIHNtb290aGx5IGFzIGl0IGdyb3dzLjwvdGV4dD4KICAgICAgICA8L3N2Zz4=" />
</figure>

For the technical curve and exact formula see [Mint
curve](#/how/mint-curve).
