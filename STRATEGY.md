# Senja Steady Crypto — strategy

Scoring is annualized MPPM(gamma=10) over two equal 12-hour UTC splits,
paid places require MPPM > 0, ties break on lower max drawdown. With
gamma=10 the variance penalty is (gamma/2)·sigma² between splits: a
+2%/−2% pair scores far below zero, while +0.5%/+0.5% scores strongly.
So the entry is engineered for a *steady positive pair of splits*:

1. **Breadth**: 14 liquid spot symbols screened every 10 minutes
   (BTC, ETH, SOL, XRP, LTC, LINK, AVAX, ADA, DOGE, TRX, PAXG, HYPE,
   NEAR, SUI); only positive risk-adjusted momentum (24h/72h, vol-scaled)
   receives weight, inverse-volatility sized, 18% per-asset cap.
2. **Regime gross**: 55% of equity only in a confirmed BTC uptrend
   (24h and 6h positive), 38% neutral, 22% weak, 12% in a downtrend.
   Low-vol ballast (PAXG gold, TRX) steadies both splits.
3. **No fragile part**: hard split rules — gross cut to 10% at −1.2%
   split return, flatten for the rest of the split at −2.2%; lock-in
   caps at +1.5% (gross ≤20%) and +3% (≤8%); flatten in the last
   20 minutes before the deadline to remove end-of-window variance.
4. **Activity without churn**: rebalance only when drift exceeds
   max($700, 0.7% of equity); initial diversification plus regime
   shifts clear the ≥10 fills gate, every order tagged
   `mf1.<commit8>.<n>` (≥80% tagged gate).

Long-only spot, no leverage, no liquidation path. The bot is stdlib
Python, prices from Binance Vision public klines (predicted.gg serves
no quotes), orders via `POST /v1/orders` on api.predicted.gg.
