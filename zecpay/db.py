"""Invoices and products stored in SQLite."""
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  seller_chat   INTEGER NOT NULL,
  buyer_chat    INTEGER,
  item          TEXT NOT NULL,
  amount_zat    INTEGER NOT NULL,
  status        TEXT NOT NULL DEFAULT 'pending',   -- pending | paid | underpaid
  paid_zat      INTEGER,
  txid          TEXT,
  created_at    INTEGER NOT NULL,
  paid_at       INTEGER
);
CREATE TABLE IF NOT EXISTS products (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  seller_chat   INTEGER NOT NULL,
  item          TEXT NOT NULL,
  price         TEXT NOT NULL,          -- decimal as text
  currency      TEXT NOT NULL,          -- ZEC | KZT | USD
  created_at    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_outputs (key TEXT PRIMARY KEY);
"""
# columns added after the first version (migrated in place on old databases)
NEW_INVOICE_COLS = {"fiat_amount": "TEXT", "fiat_cur": "TEXT", "product_id": "INTEGER"}


class DB:
    def __init__(self, path: str):
        self.c = sqlite3.connect(path, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)
        have = {r[1] for r in self.c.execute("PRAGMA table_info(invoices)")}
        for col, typ in NEW_INVOICE_COLS.items():
            if col not in have:
                self.c.execute(f"ALTER TABLE invoices ADD COLUMN {col} {typ}")
        # start invoice numbers at 1000 so they look like real order numbers
        if self.c.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0:
            self.c.execute("INSERT OR IGNORE INTO sqlite_sequence(name, seq) VALUES ('invoices', 1000)")
        self.c.commit()

    # ---- invoices
    def create(self, seller_chat: int, item: str, amount_zat: int, fiat_amount=None, fiat_cur=None,
               product_id=None, buyer_chat=None) -> int:
        cur = self.c.execute(
            "INSERT INTO invoices(seller_chat, buyer_chat, item, amount_zat, fiat_amount, fiat_cur, product_id, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (seller_chat, buyer_chat, item, amount_zat, None if fiat_amount is None else str(fiat_amount),
             fiat_cur, product_id, int(time.time())))
        self.c.commit()
        return cur.lastrowid

    def get(self, inv_id: int):
        return self.c.execute("SELECT * FROM invoices WHERE id=?", (inv_id,)).fetchone()

    def set_buyer(self, inv_id: int, chat: int):
        self.c.execute("UPDATE invoices SET buyer_chat=? WHERE id=?", (chat, inv_id))
        self.c.commit()

    def mark(self, inv_id: int, status: str, paid_zat: int, txid: str):
        self.c.execute("UPDATE invoices SET status=?, paid_zat=?, txid=?, paid_at=? WHERE id=?",
                       (status, paid_zat, txid, int(time.time()), inv_id))
        self.c.commit()

    def by_seller(self, chat: int, limit: int = 10):
        return self.c.execute("SELECT * FROM invoices WHERE seller_chat=? ORDER BY id DESC LIMIT ?",
                              (chat, limit)).fetchall()

    def pending(self):
        return self.c.execute("SELECT * FROM invoices WHERE status='pending'").fetchall()

    # ---- products
    def add_product(self, seller_chat: int, item: str, price, currency: str) -> int:
        cur = self.c.execute("INSERT INTO products(seller_chat, item, price, currency, created_at) VALUES (?,?,?,?,?)",
                             (seller_chat, item, str(price), currency, int(time.time())))
        self.c.commit()
        return cur.lastrowid

    def product(self, pid: int):
        return self.c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()

    # ---- watcher bookkeeping
    def seen(self, key: str) -> bool:
        return self.c.execute("SELECT 1 FROM seen_outputs WHERE key=?", (key,)).fetchone() is not None

    def mark_seen(self, key: str):
        self.c.execute("INSERT OR IGNORE INTO seen_outputs(key) VALUES (?)", (key,))
        self.c.commit()
