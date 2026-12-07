# Analytical SQL Query Results
Executed directly against PostgreSQL (`market_warehouse`) using CTEs and Window Functions.

## 1. Unusual Volume Spike Detection (Volume >= 1.30x 30-Day Moving Average)
| symbol   | trade_date   |   close_price |   daily_return_pct |    volume |   avg_vol_30d |   volume_spike_ratio |
|:---------|:-------------|--------------:|-------------------:|----------:|--------------:|---------------------:|
| MSFT     | 2026-11-05   |        535.93 |              -3.58 |  42507933 |   2.44107e+07 |                 1.74 |
| AAPL     | 2026-11-05   |        344.17 |              -1.53 |  75678945 |   4.40774e+07 |                 1.72 |
| GOOGL    | 2026-11-05   |        282.57 |              -2.2  |  53412839 |   3.35077e+07 |                 1.59 |
| MSFT     | 2026-11-04   |        555.8  |               6.68 |  50807828 |   2.3549e+07  |                 2.16 |
| AAPL     | 2026-11-04   |        349.51 |               5.31 |  89637749 |   4.23792e+07 |                 2.12 |
| GOOGL    | 2026-11-04   |        288.93 |               3.18 |  51550327 |   3.25198e+07 |                 1.59 |
| AAPL     | 2026-11-03   |        331.9  |              -1.9  |  63160026 |   4.04466e+07 |                 1.56 |
| AAPL     | 2026-11-02   |        338.32 |              -1.83 |  64757691 |   3.96983e+07 |                 1.63 |
| MSFT     | 2026-11-02   |        507.12 |              -2.83 |  34743321 |   2.25583e+07 |                 1.54 |
| GOOGL    | 2026-11-02   |        278.99 |              -0.3  |  48512348 |   3.18145e+07 |                 1.52 |
| GOOGL    | 2026-10-30   |        279.84 |              -1.4  |  65695032 |   3.12126e+07 |                 2.1  |
| AAPL     | 2026-10-30   |        344.63 |              -1.23 |  67841555 |   3.87064e+07 |                 1.75 |
| MSFT     | 2026-10-30   |        521.91 |              -1.55 |  35652049 |   2.23322e+07 |                 1.6  |
| GOOGL    | 2026-10-29   |        283.82 |             -12.64 | 139738347 |   3.06105e+07 |                 4.57 |
| MSFT     | 2026-10-29   |        530.14 |              -0.16 |  39333217 |   2.24646e+07 |                 1.75 |

## 2. Golden Cross / Death Cross Trend Signals (7-Day vs 30-Day Moving Average)
| symbol   | trade_date   |   close_price |   ma_7d |   ma_30d | trend_signal      |
|:---------|:-------------|--------------:|--------:|---------:|:------------------|
| MSFT     | 2026-11-13   |        523.88 |  530.41 |   530.55 | BEARISH_CROSSOVER |
| GOOGL    | 2026-10-21   |        334.76 |  344.35 |   345.09 | BEARISH_CROSSOVER |
| GOOGL    | 2026-10-05   |        346.47 |  342.84 |   342.57 | BULLISH_CROSSOVER |
| GOOGL    | 2026-10-01   |        338.24 |  341.44 |   342.42 | BEARISH_CROSSOVER |
| GOOGL    | 2026-09-18   |        349.54 |  343.6  |   343.36 | BULLISH_CROSSOVER |
| MSFT     | 2026-09-18   |        493.78 |  496.06 |   495.74 | BULLISH_CROSSOVER |
| MSFT     | 2026-09-16   |        490.3  |  495.21 |   495.6  | BEARISH_CROSSOVER |
| AAPL     | 2026-09-02   |        324.96 |  317.8  |   315.88 | BULLISH_CROSSOVER |
| GOOGL    | 2026-08-14   |        345.9  |  349.88 |   350.79 | BEARISH_CROSSOVER |
| AAPL     | 2026-08-06   |        312.41 |  316.68 |   317.77 | BEARISH_CROSSOVER |
| GOOGL    | 2026-08-05   |        362.43 |  353.4  |   352.1  | BULLISH_CROSSOVER |
| GOOGL    | 2026-07-16   |        354.46 |  359.34 |   360.08 | BEARISH_CROSSOVER |
| GOOGL    | 2026-07-09   |        358.89 |  361.83 |   360.81 | BULLISH_CROSSOVER |
| MSFT     | 2026-07-09   |        384.36 |  384.44 |   382.46 | BULLISH_CROSSOVER |
| AAPL     | 2026-07-09   |        316.22 |  306.47 |   303.38 | BULLISH_CROSSOVER |

## 3. Top 3 Best & Top 3 Worst Trading Days per Asset (RANK Window Function)
| symbol   | trade_date   |   close_price |   daily_return_pct | category   |
|:---------|:-------------|--------------:|-------------------:|:-----------|
| AAPL     | 2026-06-29   |        281.74 |             nan    | TOP_GAIN   |
| AAPL     | 2026-11-04   |        349.51 |               5.31 | TOP_GAIN   |
| AAPL     | 2026-07-02   |        308.63 |               4.84 | TOP_GAIN   |
| AAPL     | 2026-09-04   |        319.97 |              -2.51 | TOP_LOSS   |
| AAPL     | 2026-09-29   |        329.4  |              -2.66 | TOP_LOSS   |
| AAPL     | 2026-07-31   |        308.91 |              -7.35 | TOP_LOSS   |
| GOOGL    | 2026-06-29   |        353.65 |             nan    | TOP_GAIN   |
| GOOGL    | 2026-07-31   |        356.13 |               6.73 | TOP_GAIN   |
| GOOGL    | 2026-08-03   |        373.51 |               4.88 | TOP_GAIN   |
| GOOGL    | 2026-07-16   |        354.46 |              -4.44 | TOP_LOSS   |
| GOOGL    | 2026-07-23   |        317.69 |              -7.13 | TOP_LOSS   |
| GOOGL    | 2026-10-29   |        283.82 |             -12.64 | TOP_LOSS   |
| MSFT     | 2026-06-29   |        368.57 |             nan    | TOP_GAIN   |
| MSFT     | 2026-07-30   |        451.1  |              15.51 | TOP_GAIN   |
| MSFT     | 2026-11-04   |        555.8  |               6.68 | TOP_GAIN   |
