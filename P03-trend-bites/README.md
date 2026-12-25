# P03 | Gold Trend Bites Demo Test

- Started: 2026-12-24 (Shamim-এর নির্দেশে)
- ভিত্তি: Trade Bites ধাঁচ + trend direction + ADX filter backtest (report: ~/workspace/topics/pine-script/trade-bites-trend-direction-report.md)
- Backtest: Gold 15m + trend + 1h ADX≥35, 225 trade/2y, win 32.9%, +57.40R, PF 1.36, DD -17.67R, দুই বছরেই positive
- Account: নতুন Zuperior demo (P01 #20396264 ও P02 #20398953 থেকে আলাদা), balance 1000 USD, risk $10/trade, Gold target RR 1:2 = $20, BTC target RR 1:4 = $40
- Rules Gold (24 Dec 2026 চূড়ান্ত): XAUUSDm 15m; শুধু SELL, BUY বন্ধ; 1h EMA50<EMA200 downtrend-এ resistance zone থেকে SELL; 1h ADX≥35; zone HTF 15m, pivot 3/1, tolerance 1×ATR, padding 0.3, SL zone-এর বাইরে + 0.2 ATR buffer; entry শুধু engulfing confirmation candle close-এ; TP 2R
- Rules BTC (24 Dec 2026 চূড়ান্ত): BUY+SELL trend অনুযায়ী; 1h ADX≥30; zone 15m, pivot 3/3; London session 11:00–16:00 Asia/Riyadh BUY/SELL দুটোই বন্ধ; TP 4R
- Session: Gold সোম-শুক্র 05:00–01:00 Asia/Riyadh; BTC প্রতিদিন 05:00–01:00, London block বাদে; বড় US news-এর 15 min আগে/পরে entry নয়; max 2 trade/day; একসঙ্গে 2 position নয়
- Holiday guard: 2026-12-24 21:45 – 2026-12-28 02:00 Asia/Riyadh কোনো sign-in/trade চেষ্টা নয় (Shamim: সোমবারের পরে check)
- Blocked guard: পরপর 3+ বার Cloudflare/sign-in blocked হলে 6 ঘণ্টা বিরতি
- Journal: ~/workspace/goals/goal/files/p03-demo-forward-test-journal.md
- State: ~/workspace/goals/goal/hidden_files/p03-demo-forward-test-state.md
- Screenshots: ~/workspace/goals/goal/files/p03-demo-trade-screenshots/
- Report: 📁 Projects hub chat-এ P03 label দিয়ে
- Stop/review: 30 closed trade বা balance < 800 USD; Shamim stop বললে সঙ্গে সঙ্গে বন্ধ


Update 2026-12-24: Shamim নতুন setting বেছে দিয়েছেন — zone 15m + ADX≥35 + RR 1:2 (gold-profitable-search-report.md অনুযায়ী)।


Update 2026-12-24: Shamim নির্দেশ দিয়েছেন P03-তে Gold ও BTC দুটোই demo test হবে। একই P03 account, journal-এ symbol/দিক আলাদা হিসাব।

Update 2026-12-24 সন্ধ্যা: P03 scheduled demo check ও এই project file চূড়ান্ত TradingView সিদ্ধান্তের সঙ্গে মিলিয়ে update করা হয়েছে — Gold SELL-only + engulfing-only + ADX≥35 + RR 1:2; BTC ADX≥30 + London 11:00–16:00 Riyadh BUY/SELL বন্ধ + RR 1:4। সোমবার account তৈরি/check শুরুর আগে এই নিয়মই কার্যকর।

## Update 25 Dec 2026
- Account এখনো তৈরি হয়নি; 28 Dec 02:00 Riyadh-এর পর তৈরি/check শুরু।
- Final journal (24 Dec, TradingView): Gold 21 trade, realistic +$1.13 (প্রায় breakeven, 10টা lot-এর কারণে নেওয়া যেত না); BTC 31 trade, +$220.18; Nasdaq 57 trade, +$224.87 (Nasdaq P03 demo-তে যোগ হবে কিনা Shamim সিদ্ধান্ত নেননি)।
- Excel/PowerPoint report mail করা হয়েছে 24 Dec (shamimfsp@gmail.com, CC outlook)।
- One Trade method backtest (25 Dec): নতুন কিছু পাওয়া যায়নি, P03-ই ভরসা।
- নতুন setup test চলছে (25 Dec, Shamim-এর নির্দেশ): liquidity sweep + break of structure + retest + FVG/order block retest entry; সঙ্গে inverse FVG variant। ফল এলে এখানে update হবে; profitable প্রমাণ ছাড়া নতুন project/real trade নয়।
