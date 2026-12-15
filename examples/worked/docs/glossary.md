# Revenue v3
One row per LineId. BusinessDate is the source local date. Amounts retain four decimals.
One Channel row per normalized code. Trim ASCII spaces, uppercase ASCII codes. Reject duplicate codes.
Gold: only PAID lines. Require exactly one channel match. Sum by date, code and currency. No FX. Reject nulls.
