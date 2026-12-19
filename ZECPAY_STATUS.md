# ZecPay — status handoff (for a teammate's AI agent)

_Updated: Dec 19, 2026, ~13:15 Almaty time (UTC+5). Zcash Build Weekend Astana. Deadline: Dec 20, 23:59 UTC+5._

## TL;DR
ZecPay is a Telegram bot for accepting **shielded Zcash** payments. **A real end-to-end testnet payment works**:
`/invoice` in Telegram → ZIP-321 link + QR → buyer pays from a real zcash-devtool wallet → transaction mined on
Zcash **testnet** → the bot sees it with a **viewing key only** → memo `ZecPay #<id>` matched → ✅ PAID.

- Repo: https://github.com/sabirovdanial5-ops/zecpay (public, branch `main`)
- First live payment — **confirmed ✅ PAID by the bot** (invoice #1002 status `paid`, 1,000,000 zat): txid `9e7e28de85044727533f7411df109a7d650e1a85dbefdcda1ada6b2b84a00d38`
  (0.01 TAZ, invoice #1002, mined at testnet height 4761688, Ironwood pool)
- Please build on this repo rather than starting a second bot: the submission takes one repo + one commit hash.

## Stack
- Python 3.10+, `python-telegram-bot` v21, `qrcode`, SQLite (`zecpay.sqlite`)
- `zcash-devtool` (built from source: `git clone https://github.com/zcash/zcash-devtool && cargo build --release`)
- lightwalletd: `testnet.zec.rocks:443` (devtool default `-s zecrocks`, connection `direct`)

## Code map (`zecpay/`)
| file | what it does |
|---|---|
| `bot.py` | Telegram handlers: `/start`, `/invoice <amount> <item>` (ZEC/KZT/USD), `/product`, buy deep links `buy_<pid>`, `/orders`, `/report`, `/simulate` (only if `DEMO_MODE=1`); background poller every `POLL_SECONDS` |
| `zip321.py` | builds `zcash:<addr>?amount=…&memo=<base64url>&message=…`; memo text is `ZecPay #<invoice id>` |
| `watcher.py` | runs `zcash-devtool wallet -w ./watch-wallet sync` **then `enhance`**, reads `v_tx_outputs` from the view-only wallet DB, decodes memos |
| `db.py` | invoices, products, seen_outputs (+ migration) |
| `pricing.py` | KZT/USD → ZEC via CoinGecko, env fallback `ZEC_KZT_RATE`/`ZEC_USD_RATE`, rounds up |
| `report.py` | sales summary + CSV, selective disclosure via viewing key |
| `tests/test_core.py` | 11 unit tests, all pass: `python -m unittest -v tests.test_core` |

## Wallet setup that works (zcash-devtool, testnet)
```bash
alias zdt=./zcash-devtool/target/release/zcash-devtool
mkdir -p shop-wallet buyer-wallet
zdt wallet -w ./shop-wallet init --name shop -i ./shop-wallet/identity.txt -n test     # press Enter = new seed
zdt wallet -w ./shop-wallet list-addresses      # utest1… -> MERCHANT_ADDRESS
zdt wallet -w ./shop-wallet list-accounts       # UFVK uviewtest1…, birthday height, seed fingerprint
zdt wallet -w ./watch-wallet init-fvk --name shop-view --fvk "<UFVK>" \
  --birthday <height> --seed-fingerprint <hex> --hd-account-index 0                    # NOTE: no -n flag; network comes from the key
zdt wallet -w ./buyer-wallet init --name buyer -i ./buyer-wallet/identity.txt -n test
zdt wallet -w ./buyer-wallet list-addresses     # fund it
zdt wallet -w ./buyer-wallet sync && zdt wallet -w ./buyer-wallet balance
zdt wallet -w ./buyer-wallet pay -i ./buyer-wallet/identity.txt --payment-uri "zcash:…"   # answer y
```
`.env` (git-ignored): `BOT_TOKEN`, `MERCHANT_ADDRESS=utest1…`, `DEVTOOL_PATH=./zcash-devtool/target/release/zcash-devtool`,
`WALLET_DIR=./watch-wallet`, `NETWORK=testnet`, `DEMO_MODE=0|1`, optional `SHOP_NAME`, `ADMIN_IDS`, `POLL_SECONDS=30`.
Run: `source .venv/bin/activate && python -m zecpay.bot`

## Gotchas we hit (save your time)
1. **Memos are empty after `sync`.** Compact blocks carry no memos. You must run `zcash-devtool wallet -w <dir> enhance`
   to download full transactions. `watcher.sync()` now runs `enhance` after every `sync`.
2. **Txid byte order.** `zcash_client_sqlite` stores txids in internal order; explorers/CLI show them reversed.
   `watcher.read_received()` reverses the bytes.
3. **New Ironwood pool.** On current testnet, funds from the faucet and our payment landed in the **Ironwood** shielded pool
   (`output_pool = 4`). Build the latest zcash-devtool from `main`; older builds may not know this pool.
4. **"Insufficient balance (have 0 …)"** right after funding = wallet not synced yet. Run `sync`, check `balance`, then pay.
5. **Don't run devtool against `watch-wallet` while the bot is running** (SQLite lock). Stop the bot (Ctrl+C) first.
6. `init` prompts "Enter mnemonic (or just press Enter…)": press Enter. `pay` asks "Continue? [y/n]".
7. Testnet faucet that worked: https://faucet.testnet.valargroup.dev/ (0.125 TAZ, one payout per IP per 24 h).
8. Network errors (`httpx.ConnectError`) to Telegram on some ISPs: use a VPN or phone hotspot.

## Security rules
- Never commit `.env`, `shop-wallet/`, `watch-wallet/`, `buyer-wallet/`, `zcash-devtool/`, `identity.txt` (all in `.gitignore`).
- The bot server holds **only the viewing key** (view-only wallet). The spending key stays in `shop-wallet` on the owner's machine.
- Revoke and re-issue the Telegram bot token via @BotFather before submission (an old token was exposed in chat).

## Submission (buildz.cash)
1. Demo video ≤ 3 min posted in Telegram topic t.me/zcashkz/595 (show a real payment start to finish, no slides needed).
2. Form at buildz.cash/submit: video post link, GitHub repo link, **full commit hash** (`git rev-parse HEAD`), +7 phone, Luma emails.
3. README follows the 8-section template (Team, Project Description, Zcash Integration, Installation, Running the Project,
   Testing, Project Limitations, Demo) and discloses pre-event work, reused code and AI-generated code. Done in the repo.

## Done since the previous version (12:50)
- [x] Bot confirmed the live payment end to end: invoice #1002 → `paid`.
- [x] Watcher fixes (`enhance` after `sync`, txid byte order), `SHOP_NAME`, README Demo section with the live txid,
      and this file pushed to GitHub — commit `644a8cd`.
- [x] `DEMO_MODE=0` in `.env`: `/simulate` is off, only real on-chain payments.
- [x] Telegram bot token revoked and re-issued (fixes the `Conflict: terminated by other getUpdates request` error:
      only ONE process may poll a bot token — make sure no teammate runs the bot with the old/same token).

## Please verify (for the teammate's agent)
- `git pull` → `python -m unittest -v tests.test_core` → 11 tests OK.
- Read `zecpay/watcher.py`: `sync()` runs `wallet sync` then `wallet enhance`; `read_received()` reverses txid bytes.
- Optional end-to-end on your machine: your own shop/view/buyer wallets + your own bot token (never reuse ours).

## Next steps
- [ ] Record the demo (≤ 3 min, screen recording, new invoice paid live): `/invoice` → QR → `zdt … pay` → ✅ PAID in Telegram for seller and buyer → `/report`.
- [ ] Put the demo txid and the video link into README → Demo.
- [ ] Optional: mainnet demo with a phone wallet (Zashi/YWallet/Zingo scanning the QR), small real ZEC amount.
