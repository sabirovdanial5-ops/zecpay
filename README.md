# ZecPay — private Zcash payments inside Telegram

**Track:** Payments, Finance & Commerce · Zcash Build Weekend Astana 2026

## Team
- Danial — team lead, product, bot development (with AI assistance)
- Tamer — Zcash integration: zcash-devtool build, testnet wallets, payment watcher
- Ali — GitHub repository, README, submission
- Mia — testing (buyer/seller flows), English texts, demo video recording

## Project Description
### Problem
Millions of small sellers (sneaker resellers, designers, bakers, freelancers) sell through Telegram.
With most crypto, every payment is public: anyone can see how much a seller earns, who pays them and when.
Banks and payment processors add fees, paperwork and a middleman.

### Solution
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

## Zcash Integration
- **ZIP-321** payment URIs (`zcash:<unified address>?amount=…&memo=<base64url>&message=…`) — `zecpay/zip321.py`
- **Shielded payments to a Unified Address**, order id carried in the **encrypted memo** (ZIP-302 text memo)
- **Viewing-key-only watcher**: the server holds only the shop's **UFVK** (unified full viewing key) in a view-only
  `zcash-devtool` wallet (`init-fvk`), runs `sync` (compact blocks) and then `enhance` (fetches the full transactions so the
  encrypted memos can be decrypted), and reads incoming outputs + memos from the `zcash_client_sqlite` wallet database —
  `zecpay/watcher.py`. Works with the new Ironwood shielded pool on current testnet.
- Underpayment detection, duplicate protection (each on-chain output processed once)
- Selective disclosure via the viewing key for accounting (`/report`)

### Privacy & security
- **No spending key on the server.** A compromised bot server cannot move funds — the viewing key can only *see* incoming payments.
- Amounts, sender and memo stay encrypted on-chain; only the shop (holder of the viewing key) can read them.
- The bot stores only: invoice id, item text, amount, status, Telegram chat ids, txid.
- No private keys, seed phrases or tokens in this repo; secrets live in `.env` (git-ignored). Everything runs on **testnet**.
- Known trade-off: the bot operator (the shop) sees its own incoming payments — that is the point of a viewing key.

### Architecture
```
Telegram ──► bot.py (python-telegram-bot) ──► SQLite (invoices)
                     │  every N seconds
                     ▼
        zcash-devtool view-only wallet (UFVK) ──sync──► lightwalletd (testnet)
                     │
                     ▼
        wallet db: received outputs + memos ──► match "ZecPay #id" + amount ──► notify seller & buyer
```

## Installation
Requirements: macOS/Linux, Python 3.10+, Rust (to build `zcash-devtool`).
```bash
git clone https://github.com/sabirovdanial5-ops/zecpay && cd zecpay
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# zcash-devtool (no binary releases — build from source)
git clone https://github.com/zcash/zcash-devtool && (cd zcash-devtool && cargo build --release)
cp .env.example .env   # fill in BOT_TOKEN, MERCHANT_ADDRESS, paths
```
Create the shop wallet (testnet) and its view-only copy for the bot:
```bash
alias zdt=./zcash-devtool/target/release/zcash-devtool
mkdir -p shop-wallet buyer-wallet
# 1) shop wallet (holds the spending key — keep it OFF the bot server in production)
zdt wallet -w ./shop-wallet init --name shop -i ./shop-wallet/identity.txt -n test   # press Enter to generate a new seed
zdt wallet -w ./shop-wallet list-addresses     # utest1…  -> MERCHANT_ADDRESS in .env
zdt wallet -w ./shop-wallet list-accounts      # UFVK uviewtest1…, birthday height, seed fingerprint
# 2) view-only wallet used by the bot (no spending key)
zdt wallet -w ./watch-wallet init-fvk --name shop-view --fvk "<UFVK>" \
  --birthday <birthday height> --seed-fingerprint <fingerprint> --hd-account-index 0
```
`.env`: `MERCHANT_ADDRESS=utest1…`, `DEVTOOL_PATH=./zcash-devtool/target/release/zcash-devtool`, `WALLET_DIR=./watch-wallet`,
optional `SHOP_NAME=…` (shown to buyers). The default lightwalletd server is `testnet.zec.rocks` (zcash-devtool `-s zecrocks`).

## Running the Project
```bash
source .venv/bin/activate
python -m zecpay.bot
```
Set `DEMO_MODE=1` to enable `/simulate <invoice id>` for UI testing without the chain (clearly a simulation — not used in the judged demo).

## Testing
Unit tests (no network needed):
```bash
python -m unittest -v tests.test_core
```
End-to-end on testnet (a real shielded payment):
```bash
zdt wallet -w ./buyer-wallet init --name buyer -i ./buyer-wallet/identity.txt -n test
zdt wallet -w ./buyer-wallet list-addresses        # fund this address with testnet TAZ
zdt wallet -w ./buyer-wallet sync && zdt wallet -w ./buyer-wallet balance
# in Telegram: /invoice 0.01 test  -> copy the zcash:… link from the bot
zdt wallet -w ./buyer-wallet pay -i ./buyer-wallet/identity.txt --payment-uri "zcash:…"
```
After the transaction is mined (~75 s blocks) the bot syncs the view-only wallet, matches the memo and sends ✅ PAID
to the seller and the buyer.
11 tests. Covers ZIP-321 URI building, price parsing (ZEC/KZT/USD, unsupported currencies rejected),
fiat→ZEC conversion with rounding up (never undercharge) and rate fallback, the sales report/CSV, products and the
database migration, plus (base64url memo, amounts in zatoshis), ZIP-302 memo decoding, payment matching
(paid / underpaid / change / outgoing / empty memo) against a fake `zcash_client_sqlite` view, and the invoice store.

## Project Limitations
- One shop (one viewing key) per bot instance; multi-merchant support is next.
- Fiat prices depend on the CoinGecko rate at invoice time; the buyer must pay the locked ZEC amount.
- To ship goods the seller sees the buyer's Telegram first name for product orders (needed to deliver); nothing else about the buyer is stored.
- Detection happens after the transaction is mined (~75 s blocks) plus the poll interval; mempool detection is not implemented.
- The watcher reads `zcash_client_sqlite` views; column names can change between devtool versions (the reader picks a compatible view at runtime).
- Testnet only.

## Demo
- Video: [link to the Telegram submission post]
- Flow shown: `/invoice` → QR / ZIP-321 link → buyer pays from a Zcash wallet → bot detects the shielded payment with a
  viewing key → memo matched → ✅ PAID to both sides.
- Live testnet payment made during the event (Dec 19, 2026): invoice #1002, 0.01 TAZ, memo `ZecPay #1002`, Ironwood pool,
  mined at testnet height 4761688, txid
  `9e7e28de85044727533f7411df109a7d650e1a85dbefdcda1ada6b2b84a00d38`.
- The judged demo runs with `DEMO_MODE=0`: `/simulate` is disabled, only real on-chain payments are shown.

## What we built before the event / reused / AI use
- Before the event (Dec 17–18, disclosed per the rules): bot core (invoices, ZIP-321 URIs, QR, memo matching), products/fiat prices/report, unit tests, README draft, demo animation.
- During the event: real testnet integration (shop + view-only + buyer wallets with zcash-devtool), configurable shop name, end-to-end payment testing, demo recording.
- Reused: `python-telegram-bot`, `qrcode`, `zcash-devtool` (Zcash, MIT/Apache), ZIP-321 spec.
- AI use: code was written with the help of Claude (Anthropic); the team designed the product, tested every flow and reviewed the code. The demo video animation was also produced with Claude.
