---
slug: learn/session-keys
title: "Session keys"
section: "How it works"
source: https://docs.papertrade.xyz/#/learn/session-keys
fetched: 2026-10-14
---

# Session keys

> Why you don't get a wallet popup on every trade, and what's actually being authorised.

## Why one click is enough

When you first connect your wallet to Papertrade, the app asks you to
sign a single message to register a **session key**. After that, your
individual trades (opens and closes) don't pop a wallet signature. The
session key signs them on your behalf, scoped to your account, for a
window of time, and the relayer/batcher submits the signed intents
onchain.

## What a session key can do

- Open positions on your account, funded from your available balance or
  your queued balance.
- Close positions on your account.

## What a session key cannot do

- **It cannot withdraw your funds.** Withdrawals always require your
  real wallet's signature.
- It cannot stake, unstake, or claim PAPER rewards. Those are signed by
  your wallet too.

Worst case if a session key is compromised: an attacker can open and
close positions on your account, and so could lose your balance in
trades, but cannot withdraw it or move it anywhere else. You can revoke
a session key at any time by calling `revokeSessionKey` on the
SessionKeyManager from your wallet. It is a HyperEVM transaction, so it
needs a little HYPE for gas. Trades the key signed that are still queued
are cancelled.

## Expiry

Session keys last 30 days. Every trade a session key signs is valid for
one hour, so the app asks you to sign a new session key once the current
one has less than an hour left.
