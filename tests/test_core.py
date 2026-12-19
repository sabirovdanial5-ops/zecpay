import base64
import os
import sqlite3
import tempfile
import unittest

from zecpay.db import DB
from zecpay.watcher import match, read_received
from zecpay.zip321 import decode_memo, memo_for, payment_uri, zat_to_zec, zec_to_zat

UA = "utest1qqexampleaddressqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"


class Zip321(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual(zec_to_zat("0.5"), 50_000_000)
        self.assertEqual(zec_to_zat("1,25"), 125_000_000)
        self.assertEqual(zat_to_zec(50_000_000), "0.5")
        self.assertEqual(zat_to_zec(1), "0.00000001")
        for bad in ["0", "-1", "abc", "0.000000001"]:
            with self.assertRaises(Exception):
                zec_to_zat(bad)

    def test_uri(self):
        u = payment_uri(UA, 50_000_000, memo_for(1042), "ZecPay order #1042: sneakers")
        self.assertTrue(u.startswith(f"zcash:{UA}?amount=0.5&memo="))
        memo_b64 = u.split("memo=")[1].split("&")[0]
        self.assertNotIn("=", memo_b64)  # base64url without padding (ZIP-321)
        pad = "=" * (-len(memo_b64) % 4)
        self.assertEqual(base64.urlsafe_b64decode(memo_b64 + pad).decode(), "ZecPay #1042")
        self.assertIn("message=ZecPay%20order%20%231042%3A%20sneakers", u)

    def test_transparent_rejected(self):
        with self.assertRaises(ValueError):
            payment_uri("t1abc", 1, "x")

    def test_memo_decode(self):
        raw = b"ZecPay #1042" + b"\x00" * 500
        self.assertEqual(decode_memo(raw), "ZecPay #1042")
        self.assertEqual(decode_memo(raw.hex()), "ZecPay #1042")
        self.assertEqual(decode_memo(b"\xf6" + b"\x00" * 511), "")  # empty memo marker
        self.assertEqual(decode_memo(None), "")


class Watcher(unittest.TestCase):
    def fake_wallet(self, path):
        c = sqlite3.connect(path)
        c.execute("""CREATE TABLE outs (txid BLOB, output_pool INT, output_index INT, to_account_uuid BLOB,
                     value INT, is_change INT, memo BLOB)""")
        c.execute("CREATE VIEW v_tx_outputs AS SELECT * FROM outs")
        rows = [
            (b"\xaa" * 32, 3, 0, b"acc", 50_000_000, 0, b"ZecPay #1042" + b"\x00" * 500),   # paid in full
            (b"\xbb" * 32, 3, 0, b"acc", 10_000_000, 0, b"ZecPay #1043" + b"\x00" * 500),   # underpaid
            (b"\xcc" * 32, 3, 1, b"acc", 99, 1, b"ZecPay #1044" + b"\x00" * 500),           # change: ignored
            (b"\xdd" * 32, 3, 0, None, 5, 0, b"ZecPay #1045" + b"\x00" * 500),              # outgoing: ignored
            (b"\xee" * 32, 3, 0, b"acc", 7, 0, b"\xf6" + b"\x00" * 511),                    # no memo: ignored
        ]
        c.executemany("INSERT INTO outs VALUES (?,?,?,?,?,?,?)", rows)
        c.commit(); c.close()

    def test_read_and_match(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "data.sqlite"); self.fake_wallet(p)
            got = read_received(p)
            self.assertEqual(sorted(r.order_id for r in got), [1042, 1043])
            r = {x.order_id: x for x in got}
            self.assertEqual(match(50_000_000, r[1042].value_zat), "paid")
            self.assertEqual(match(50_000_000, r[1043].value_zat), "underpaid")
            self.assertEqual(r[1042].txid, "aa" * 32)


class Store(unittest.TestCase):
    def test_flow(self):
        with tempfile.TemporaryDirectory() as d:
            db = DB(os.path.join(d, "z.sqlite"))
            i = db.create(1, "sneakers", 50_000_000)
            self.assertEqual(i, 1001)
            db.set_buyer(i, 2)
            self.assertEqual(len(db.pending()), 1)
            db.mark(i, "paid", 50_000_000, "aa")
            self.assertEqual(db.get(i)["status"], "paid")
            self.assertFalse(db.seen("k")); db.mark_seen("k"); self.assertTrue(db.seen("k"))


class Pricing(unittest.TestCase):
    def test_parse(self):
        from decimal import Decimal
        from zecpay.pricing import parse_price
        self.assertEqual(parse_price(["0.5", "sneakers"]), (Decimal("0.5"), "ZEC", "sneakers"))
        self.assertEqual(parse_price(["25000", "KZT", "Nike", "Air"]), (Decimal("25000"), "KZT", "Nike Air"))
        self.assertEqual(parse_price(["25000kzt", "cap"]), (Decimal("25000"), "KZT", "cap"))
        self.assertEqual(parse_price(["25000₸", "cap"])[1], "KZT")
        self.assertEqual(parse_price(["25000", "тг", "cap"])[1], "KZT")
        self.assertEqual(parse_price(["12.5", "USD", "cap"])[1], "USD")
        for bad in [[], ["abc", "x"], ["0", "x"], ["10"], ["10", "KZT"], ["10", "EUR", "x"]]:
            with self.assertRaises(ValueError):
                parse_price(bad)

    def test_convert(self):
        import asyncio
        from decimal import Decimal
        from zecpay import pricing
        pricing._cache.clear()
        async def fetch(cur): return 274000          # 1 ZEC = 274 000 KZT
        zat, rate = asyncio.run(pricing.to_zat(Decimal("25000"), "KZT", fetch))
        self.assertEqual(rate, Decimal("274000"))
        self.assertEqual(zat, 9_125_000)                 # 0.09124.. rounded UP to 0.09125 ZEC
        self.assertEqual(pricing.fiat_label(Decimal("25000"), "KZT"), "25 000 ₸")
        zat, rate = asyncio.run(pricing.to_zat(Decimal("0.5"), "ZEC"))
        self.assertEqual((zat, rate), (50_000_000, None))

    def test_rate_fallback(self):
        import asyncio
        from decimal import Decimal
        from zecpay import pricing
        pricing._cache.clear()
        async def broken(cur): raise OSError("offline")
        os.environ["ZEC_KZT_RATE"] = "250000"
        try:
            self.assertEqual(asyncio.run(pricing.zec_rate("KZT", broken)), Decimal("250000"))
        finally:
            del os.environ["ZEC_KZT_RATE"]; pricing._cache.clear()


class Reports(unittest.TestCase):
    def test_report(self):
        from zecpay.report import csv_bytes, summary
        with tempfile.TemporaryDirectory() as d:
            db = DB(os.path.join(d, "z.sqlite"))
            a = db.create(1, "sneakers", 50_000_000)
            b = db.create(1, "cap", 9_125_000, fiat_amount="25000", fiat_cur="KZT")
            db.mark(a, "paid", 50_000_000, "aa")
            rows = db.by_seller(1)
            text = summary(rows, "TAZ")
            self.assertIn("Paid: <b>1</b> orders · <b>0.5 TAZ</b>", text)
            self.assertIn("Waiting: 1", text)
            out = csv_bytes(rows, "TAZ").decode()
            self.assertIn("25000 KZT", out)
            self.assertEqual(len(out.strip().splitlines()), 3)

    def test_products_and_migration(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "old.sqlite")
            c = sqlite3.connect(path)   # a database from the first version (no fiat columns)
            c.execute("CREATE TABLE invoices (id INTEGER PRIMARY KEY AUTOINCREMENT, seller_chat INTEGER NOT NULL, buyer_chat INTEGER, item TEXT NOT NULL, amount_zat INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending', paid_zat INTEGER, txid TEXT, created_at INTEGER NOT NULL, paid_at INTEGER)")
            c.execute("INSERT INTO invoices(seller_chat,item,amount_zat,created_at) VALUES (1,'old',1,0)"); c.commit(); c.close()
            db = DB(path)
            self.assertIsNone(db.get(1)["fiat_cur"])
            pid = db.add_product(7, "Nike Air", "25000", "KZT")
            p = db.product(pid)
            self.assertEqual((p["item"], p["currency"], p["price"]), ("Nike Air", "KZT", "25000"))
            i = db.create(7, p["item"], 9_125_000, fiat_amount="25000", fiat_cur="KZT", product_id=pid, buyer_chat=9)
            self.assertEqual(db.get(i)["buyer_chat"], 9)


if __name__ == "__main__":
    unittest.main()
