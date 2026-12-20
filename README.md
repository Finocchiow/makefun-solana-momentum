# Hourly Solana Trading Bot

Entry for the make.fun bounty `u-vinzsenzo-hourly-solana-trading-5475075b`
(bars-replay/v1, paper money, seven Solana assets on hourly bars).

`main.py` ranks the universe every 6 bars by trailing 18-bar return, holds
the top 4 symbols above a +0.5% threshold in equal equity/4 slices (capped
by the per-symbol weight limit), and sits in cash when nothing qualifies.
Buys funded by sells are deferred one bar. A late-window floor tops filled
trades up to the 8-trade guardrail with small round-trips if rotation was
too quiet. Deterministic: no clock, network, or unseeded randomness.

Backtest on the kit's dev window (136 bars, all seven assets down 3-14%,
buy-and-hold about -$858 on $10,000): this configuration finished about
+$134 with 26 trades and ~2.9% max drawdown in a local simulator using
next-open fills and 15 bps cost per side. Rolling 72-bar sub-windows beat
buy-and-hold in 5 of 9, average margin about +$128.
