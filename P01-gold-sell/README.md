# P01 | Gold SELL Demo Test

- **Project ID:** P01
- **নাম দেওয়া হয়েছে:** ২২ ডিসেম্বর ২০২৬ (Shamim-এর নির্দেশে; আগে নাম ছিল “Demo Trading Test”)
- **অবস্থা:** চলছে (forward test)
- **Project chat:** একটাই `📁 Projects` hub chat — chat_id `fcc37748-3d7a-4d69-b5e7-745714558452`
  - Demo trade report, entry/exit chart screenshot, journal update hub chat-এ **P01** label দিয়ে যাবে; main chat-এ নয়, আলাদা project chat-ও নয়।
  - পুরোনো আলাদা P01 chat (`e852a374-776e-4fc3-a686-81db6c250a54`) ২২ ডিসেম্বর ২০২৬ archive করা হয়েছে, যাতে chat list লম্বা না হয়; ইতিহাস মুছে যায়নি।
  - Details দেখার জায়গা: **Shamim Projects** Space (`shamim-projects`) — P01 card-এ tap করলে details।
- **Topic folder:** `~/workspace/topics/demo-trading-test/`

## উদ্দেশ্য

Gold EMA Pullback + ADX (SELL only) setup-টা real টাকায় ব্যবহারের আগে demo-তে forward test করে যাচাই করা: setup-টা আসল broker price, spread আর live candle-এ টেকে কি না।

## Setup-এর নিয়ম

- Market: Gold (XAUUSDm), timeframe 15-minute, **শুধু SELL** (BUY বন্ধ)
- EMA20 < EMA50 < EMA200
- ADX কমপক্ষে 30
- আগের 5 candle-এর মধ্যে EMA20-এর কাছে pullback (0.20 ATR tolerance)
- সর্বশেষ closed candle bearish confirmation: আগের candle-এর low ও EMA20-এর নিচে close
- Stop-loss pullback high-এর উপরে, সর্বোচ্চ 2 ATR; 0.35 ATR-এর কম হলে trade নয়
- Take-profit 1.5R
- Session: সোম–শুক্র, প্রায় 11:00–01:00 Asia/Riyadh; বড় US news-এর 15 মিনিট আগে–পরে নতুন entry নয়
- দিনে সর্বোচ্চ 2 trade; দ্বিতীয়টা শুধু প্রথমটা close হওয়ার পর নতুন আলাদা setup-এ; একসাথে 2 position নয়; একই signal candle-এ duplicate নয়

## Account ও risk

- শুধু Zuperior Demo **#20396264** (“Gold demo test”, Startup MT5, server ZuperiorFX-Limited, leverage 1:1000), web terminal দিয়ে
- Balance: 1000 USD (22 ডিসেম্বর 2026 virtual top-up-এর পর)
- Fixed risk: **10 USD/trade** (1%), target **15 USD** (1.5R)
- Lot = 10 / (stop distance × contract size); 100 oz contract-এ lot = 10 / (stop distance × 100); 0.01-এর নিচে গেলে trade নয়; সর্বোচ্চ lot 0.05
- Zuperior-এ real টাকা নয় — শুধু demo test

## থামার শর্ত

- 30টা closed demo trade হলে, অথবা balance 800 USD-এর নিচে গেলে: test থামিয়ে review
- Shamim থামাতে বললে সঙ্গে সঙ্গে থামবে

## রেকর্ড কোথায় থাকে

- Journal: `~/workspace/goals/goal/files/demo-forward-test-journal.md`
- State: `~/workspace/goals/goal/hidden_files/demo-forward-test-state.md`
- Entry/exit screenshot: `~/workspace/goals/goal/files/demo-trade-screenshots/`
- Scheduled check: cron `exness-demo-gold-sell-forward-test` (নাম পুরোনো, কাজ Zuperior demo-র; প্রায় প্রতি 15 মিনিটে, session-এর বাইরে entry নয়)

## ইতিহাস (সংক্ষেপ)

- 21 ডিসেম্বর 2026: Exness demo দিয়ে শুরু, পরে login/Cloudflare সমস্যায় Zuperior demo-তে সরানো হয়; Shamim Exness যাচাই বাতিল করে শুধু Zuperior test রাখতে বলেন।
- 21 ডিসেম্বর 2026: দিনে সর্বোচ্চ 2 trade ঠিক হয়।
- 22 ডিসেম্বর 2026: 15m stop-loss distance বড় হওয়ায় 500 USD balance-এ 5 USD risk রাখা যাচ্ছিল না; balance 1000 USD, risk 10 USD করা হয়।
- 22 ডিসেম্বর 2026 পর্যন্ত closed trade: 0।

## Update 25 Dec 2026
- অবস্থা: holiday pause (24 Dec 21:45 – 28 Dec 02:00 Riyadh)। শেষ যাচাই: balance $1,000, open position নেই, closed trade 0।
- 23–24 Dec একাধিক check sign-in/Cloudflare-এ আটকেছে; blocked check মানে no-setup নয়।
- 28 Dec Gold খোলার পর প্রথমে P01/P02 যাচাই, আটকে থাকলে Shamim একবার verification পার করে দেবেন।
