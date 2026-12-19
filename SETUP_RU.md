# Запуск ZecPay на Маке — пошагово

Все команды вводятся в Терминале, внутри папки проекта:
```bash
cd ~/Desktop/my-project/zecpay
```

## 1. Telegram-бот (5 минут)
1. В Telegram открой **@BotFather** → `/newbot` → имя `ZecPay` → username, например `ZecPayAstanaBot`.
2. Скопируй токен (вида `123456:ABC...`). **Никому его не показывай и не клади в GitHub.**
3. Узнай свой Telegram ID у **@userinfobot** — пригодится для `ADMIN_IDS`.

## 2. Python-часть (5 минут)
```bash
python3 --version            # нужен 3.10 или новее
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest -v tests.test_core   # должно быть OK
```

## 3. Rust и zcash-devtool (20–40 минут, делаем ЗАРАНЕЕ)
```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh     # Enter на всё
source "$HOME/.cargo/env"
git clone https://github.com/zcash/zcash-devtool
cd zcash-devtool && cargo build --release && cd ..
alias zdt=./zcash-devtool/target/release/zcash-devtool
zdt --help
```
Сборка долгая — запускайте сегодня или 18-го, не в день хакатона.

## 4. Кошелёк магазина (testnet)
Для шифрования seed-фразы нужен файл-ключ age:
```bash
brew install rage            # если нет Homebrew: https://brew.sh
rage-keygen -o shop-identity.txt
zdt wallet -w ./shop-wallet init --name shop -i ./shop-identity.txt -n test
zdt wallet -w ./shop-wallet sync
zdt wallet -w ./shop-wallet list-addresses
```
- Из вывода `init` сохрани **UFVK** (`uviewtest1...`) и номер блока (birthday).
- Из `list-addresses` возьми **unified address** (`utest1...`) → это `MERCHANT_ADDRESS`.
- `shop-identity.txt` и папку `shop-wallet` **никогда** не коммитим (они уже в .gitignore).

## 5. Кошелёк «только просмотр» для бота
Это и есть главная фишка приватности: бот получает только viewing key.
```bash
zdt wallet init-fvk --help          # посмотри точные названия флагов
zdt wallet -w ./watch-wallet init-fvk --name shop-view <флаги для UFVK и birthday> -n test
zdt wallet -w ./watch-wallet sync
ls watch-wallet                     # там должен быть файл .sqlite
```
Если файл базы называется не `data.sqlite`, впиши его путь в `WALLET_DB` в `.env`.

## 6. Кошелёк покупателя + тестовые монеты
```bash
rage-keygen -o buyer-identity.txt
zdt wallet -w ./buyer-wallet init --name buyer -i ./buyer-identity.txt -n test
zdt wallet -w ./buyer-wallet list-addresses
```
Найди в Google «Zcash testnet faucet», отправь монеты (TAZ) на адрес покупателя, потом `zdt wallet -w ./buyer-wallet sync` и `balance`.

## 7. Настройки и запуск
```bash
cp .env.example .env
open -e .env        # впиши BOT_TOKEN, MERCHANT_ADDRESS, ADMIN_IDS
python -m zecpay.bot
```

## 8. Проверка полного цикла
1. В Telegram боту: `/invoice 0.01 test` → придёт QR, номер заказа, например #1001.
2. Оплата от покупателя (0.01 TAZ = 1 000 000 зат):
```bash
zdt wallet -w ./buyer-wallet send -i ./buyer-identity.txt --address <MERCHANT_ADDRESS> --value 1000000 --memo "ZecPay #1001"
```
3. Через 1–3 минуты (блок + опрос) бот пишет: ⏳ detected → ✅ PAID.

Если что-то падает — копируй текст ошибки из Терминала и присылай в чат.

## Запасной вариант
`DEMO_MODE=1` в `.env` включает команду `/simulate 1001` — она имитирует оплату, чтобы проверить интерфейс без блокчейна. **В видео для жюри используем только настоящий платёж.**
