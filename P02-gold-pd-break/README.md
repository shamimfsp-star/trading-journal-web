# P02 | Gold PD Break Demo Test

- **Project ID:** P02
- **নাম দেওয়া হয়েছে:** ২৩ ডিসেম্বর ২০২৬ (Shamim-এর নির্দেশে)
- **অবস্থা:** শুরু হচ্ছে (forward test)
- **Project chat:** একটাই `📁 Projects` hub chat — chat_id `fcc37748-3d7a-4d69-b5e7-745714558452`; report **P02** label দিয়ে যাবে
- **Details:** Shamim Projects Space (`shamim-projects`) — P02 card

## উদ্দেশ্য
Gold Previous-Day Level Break Continuation setup demo forward test: মাসে ~14 trade, 2 বছরে +66.85R, PF 1.36 (PAXG proxy backtest, 23 Dec 2026)। Report: `~/workspace/topics/pine-script/daily-trade-setup-search-report.md`

## Setup-এর নিয়ম
- Market: Gold (XAUUSDm), timeframe 15-minute, BUY ও SELL দুটোই
- 1h EMA50 > EMA200 হলে শুধু BUY: 15m candle previous day high-এর ওপরে close করলে entry
- 1h EMA50 < EMA200 হলে শুধু SELL: 15m candle previous day low-এর নিচে close করলে entry
- Previous day = UTC day (backtest-এর মতো); broker server time-এর সঙ্গে মিলিয়ে নিতে হবে
- SL: previous-day midpoint / 1.5 ATR, cap 2 ATR (backtest নিয়ম)
- Take-profit 2.0R
- Session: 05:00–01:00 Asia/Riyadh, সোম–শুক্র; বড় US news-এর 15 মিনিট আগে–পরে নতুন entry নয়
- দিনে সর্বোচ্চ 2 trade; একসাথে 2 position নয়; একই signal-এ duplicate নয়

## Account ও risk
- Zuperior Demo #20398953 "P02 PD Break Test", Startup MT5, server ZuperiorFX-Limited, leverage 1:2000
- Balance লক্ষ্য 1000 USD, fixed risk 10 USD/trade (1%), target 20 USD (2R)
- Lot = 10 / (stop distance × contract size); 0.01-এর নিচে গেলে trade নয়; সর্বোচ্চ lot 0.05
- Zuperior-এ real টাকা নয় — শুধু demo

## থামার শর্ত
- 30টা closed demo trade, অথবা balance 800 USD-এর নিচে: থামিয়ে review
- Shamim থামাতে বললে সঙ্গে সঙ্গে

## রেকর্ড
- Journal: `~/workspace/goals/goal/files/p02-demo-forward-test-journal.md`
- State: `~/workspace/goals/goal/hidden_files/p02-demo-forward-test-state.md`
- Screenshot: `~/workspace/goals/goal/files/p02-demo-trade-screenshots/`

## Update 25 Dec 2026
- অবস্থা: holiday pause (24 Dec 21:45 – 28 Dec 02:00 Riyadh)। শেষ যাচাই (23 Dec): balance $1,000, open position নেই, closed trade 0।
- Human verification-এ আটকে ছিল; Shamim বলেছেন ছুটির পর সোমবারের পরে check।
- 28 Dec Gold খোলার পর যাচাই, আটকে থাকলে Shamim একবার verification পার করে দেবেন।
