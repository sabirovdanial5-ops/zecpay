# ZecPay — private Zcash payments inside Telegram

**Track:** Payments, Finance & Commerce · Zcash Build Weekend Astana 2026

## Team
- Danial — team lead, product, bot development (with AI assistance)
- [member] — testing, GitHub, wallet setup
- [member] — documentation, demo script
- [member] — QA (buyer/seller testing), demo recording

## Problem
Millions of small sellers (sneaker resellers, designers, bakers, freelancers) sell through Telegram.
With most crypto, every payment is public: anyone can see how much a seller earns, who pays them and when.
Banks and payment processors add fees, paperwork and a middleman.

## Solution
ZecPay is a Telegram bot that lets anyone accept **shielded Zcash** payments in seconds:

1. Seller: `/invoice 0.5 sneakers`
2. The bot creates a **ZIP-321 payment request** and a QR code. The order number (`ZecPay #1042`) goes into the **encrypted memo**.
3. Seller shares a link; the buyer opens it in Telegram, scans the QR with any Zcash wallet and pays.
4. The bot detects the shielded payment, matches the memo to the order, checks the amount and tells **both** sides: ✅ PAID.

### Built for real Telegram shops
- **Buy button for shop channels** — `/product 25000 KZT Nike Air` creates a product card with a **💎 Buy with ZEC** button.
  Forward it to your channel: every buyer who taps it gets *their own* invoice and order number in a private chat,
  so nobody in the channel sees who bought or how much they paid.
- **Local prices** — price in tenge (`25000 KZT`, `25000₸`, `25000 тг`) or USD; the bot converts to ZEC at the live
  CoinGecko rate and locks it for that invoice (fallback rate from `.env` if the API is unreachable).
- **Sales report + selective disclosure** — `/report` gives the owner a summary and a CSV. For accounting or taxes the
  owner can share the shop's **viewing key**: an accountant can independently verify every sale on-chain, but can never
  spend funds, and the rest of the world still sees nothing.

## Zcash integration
- **ZIP-321** payment URIs (`zcash:<unified address>?amount=…&memo=<base64url>&message=…`) — `zecpay/zip321.py`
- **Shielded payments to a Unified Address**, order id carried in the **encrypted memo** (ZIP-302 text memo)
- **Viewing-key-only watcher**: the server holds only the shop's **UFVK** (unified full viewing key) in a view-only
  `zcash-devtool` wallet (`init-fvk`), syncs with lightwalletd and reads incoming outputs + memos from the
  `zcash_client_sqlite` wallet database — `zecpay/watcher.py`
- Underpayment detection, duplicate protection (each on-chain output processed once)
- Selective disclosure via the viewing key for accounting (`/report`)

## Privacy & security
- **No spending key on the server.** A compromised bot server cannot move funds — the viewing key can only *see* incoming payments.
- Amounts, sender and memo stay encrypted on-chain; only the shop (holder of the viewing key) can read them.
- The bot stores only: invoice id, item text, amount, status, Telegram chat ids, txid.
- No private keys, seed phrases or tokens in this repo; secrets live in `.env` (git-ignored). Everything runs on **testnet**.
- Known trade-off: the bot operator (the shop) sees its own incoming payments — that is the point of a viewing key.

## Architecture
```
Telegram ──► bot.py (python-telegram-bot) ──► SQLite (invoices)
                     │  every N seconds
                     ▼
        zcash-devtool view-only wallet (UFVK) ──sync──► lightwalletd (testnet)
                     │
                     ▼
        wallet db: received outputs + memos ──► match "ZecPay #id" + amount ──► notify seller & buyer
```

## Install
Requirements: macOS/Linux, Python 3.10+, Rust (to build `zcash-devtool`).
```bash
git clone <this repo> && cd zecpay
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# zcash-devtool (no binary releases — build from source)
git clone https://github.com/zcash/zcash-devtool && (cd zcash-devtool && cargo build --release)
cp .env.example .env   # fill in BOT_TOKEN, MERCHANT_ADDRESS, paths
```
Create the view-only wallet from the shop's UFVK (see `zcash-devtool wallet init-fvk --help` for exact flags):
```bash
./zcash-devtool/target/release/zcash-devtool wallet -w ./watch-wallet init-fvk --name shop-view <UFVK + birthday flags>
```

## Run
```bash
source .venv/bin/activate
python -m zecpay.bot
```
Set `DEMO_MODE=1` to enable `/simulate <invoice id>` for UI testing without the chain (clearly a simulation — not used in the judged demo).

## Test
```bash
python -m unittest -v tests.test_core
```
11 tests. Covers ZIP-321 URI building, price parsing (ZEC/KZT/USD, unsupported currencies rejected),
fiat→ZEC conversion with rounding up (never undercharge) and rate fallback, the sales report/CSV, products and the
database migration, plus (base64url memo, amounts in zatoshis), ZIP-302 memo decoding, payment matching
(paid / underpaid / change / outgoing / empty memo) against a fake `zcash_client_sqlite` view, and the invoice store.

## Limitations
- One shop (one viewing key) per bot instance; multi-merchant support is next.
- Fiat prices depend on the CoinGecko rate at invoice time; the buyer must pay the locked ZEC amount.
- To ship goods the seller sees the buyer's Telegram first name for product orders (needed to deliver); nothing else about the buyer is stored.
- Detection happens after the transaction is mined (~75 s blocks) plus the poll interval; mempool detection is not implemented.
- The watcher reads `zcash_client_sqlite` views; column names can change between devtool versions (the reader picks a compatible view at runtime).
- Testnet only.

## Demo
- Video: [link to the Telegram submission post]
- Flow shown: `/invoice` → QR → buyer pays from a Zcash wallet → bot detects shielded payment → memo matched → ✅ PAID to both sides.

## What we built before the event / reused / AI use
- Before the event: [fill in — e.g. project skeleton and demo video animation, Dec 18].
- Reused: `python-telegram-bot`, `qrcode`, `zcash-devtool` (Zcash, MIT/Apache), ZIP-321 spec.
- AI use: code was written with the help of Claude (Anthropic); the team designed the product, tested every flow and reviewed the code. The demo video animation was also produced with Claude.
