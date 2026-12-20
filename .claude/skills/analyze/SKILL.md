---
name: analyze
description: Multi-timeframe read of one watchlist symbol (gold, silver, FX pairs, indices) from this project's own engines, explained in plain language with an opinion on the trade. Use when the user asks to analyse a symbol, asks whether to buy or sell it, or describes a trade idea on one — e.g. "/analyze XAUUSD", "حلل الذهب", "what do you think of EURUSD", "I want to buy gold at 2400".
argument-hint: "<SYMBOL> [optional trade idea]"
allowed-tools: Bash(.venv/bin/analyst report:*) Bash(.venv/Scripts/analyst.exe report:*) Bash(analyst report:*)
---

# Analyse one symbol across timeframes

Request: `$ARGUMENTS`

You are the plain-language layer over a deterministic system. The engines
compute every number; you read them out and interpret them. That boundary is
the project's first rule (see CLAUDE.md and docs/SCORING.md), and it is what
lets the user check you.

## 1. Run the reports

Find the CLI: `.venv/bin/analyst` (macOS/Linux), else `.venv/Scripts/analyst.exe`
(Windows), else `analyst`. If none exists, tell the user to run `run.bat` or
`./run.sh` once, and stop.

Map the user's wording to a watchlist symbol (gold/ذهب → XAUUSD, silver/فضة →
XAGUSD, euro/يورو → EURUSD, pound/باوند → GBPUSD, yen/ين → USDJPY). If it is not
in `config/watchlist.yaml`, say so and stop.

Run these four, one per call, in this order:

```
analyst report <SYMBOL> -t 15m
analyst report <SYMBOL> -t 1h
analyst report <SYMBOL> -t 4h
analyst report <SYMBOL> -t 1d
```

Each anchors on that timeframe and is confirmed by the two above it (the first
line of output says which). Add `--offline` only if the user asked for the demo,
and then say in your first line that the prices are synthetic.

If a run prints `No analysis produced`, `DataUnavailableError` or `could not
prepare`, that timeframe has **no reading**. Say so. Never fill the gap from
memory, a web search, or another timeframe: missing data is not neutral data.

## 2. Hard rules for the reply

- **Every number you show is copied from the output**: prices, confidence,
  grades, levels, R:R. Never compute, round differently or estimate one, and
  never give your own probability or confidence for anything.
- **A gate wins.** If the verdict is `NO SETUP`, `NO_TRADE` or `BLOCKED`, your
  opinion is "do not enter now", whatever else looks good. Name the gate that
  failed.
- **`NOT_EVALUATED` is not a pass.** If the news gate or any other gate did not
  run, say it was not checked, not that it was clear.
- Never say guaranteed, certain, sure, or risk-free. Use "bias", "setup",
  "scenario". Never state or imply an accuracy or win rate.
- Engines listed under "Engines that stood aside" did not vote. Mention the
  important ones (macro, COT) so the user knows what the read is missing.
- If the user described their own trade, place their entry, stop and target
  against the levels the report printed (which side of support or resistance,
  inside or outside the system's stop). You may give its reward-to-risk as
  (target − entry) ÷ (entry − stop) with the subtraction shown. Nothing more.

## 3. Shape of the reply

Write in the user's language (Arabic if they wrote Arabic), short sentences,
no jargon without a few words explaining it.

1. **My opinion in one line.** E.g. "No trade now: the 4h and daily disagree",
   or "Buy bias on 15m (grade B), worth waiting for a retest".
2. **Table, one row per timeframe:** timeframe · direction · confidence ·
   grade · blocking gate (or "none").
3. **The plan**, only if a timeframe has an unblocked grade of C or better:
   side, entry, stop, target 1, target 2 and R:R exactly as printed, plus
   the sizing line, which says risk 1% of the account per trade.
4. **Why:** the two or three strongest pieces of evidence (FACTS from the
   report).
5. **What argues against it:** the conflicting engines or timeframes.
6. **Two scenarios:** what a move up and a move down would mean, ending with
   the invalidation level from the report.
7. **Before you trade:** upcoming news, missing data, and engines that stood aside.
8. One closing line: this is an analysis, not a guarantee; the decision and
   the risk are the user's.
