"""Sales report for the shop owner / accountant."""
import csv
import io
import time

from .zip321 import zat_to_zec


def summary(rows, unit: str = "ZEC") -> str:
    paid = [r for r in rows if r["status"] == "paid"]
    pending = [r for r in rows if r["status"] == "pending"]
    under = [r for r in rows if r["status"] == "underpaid"]
    total = sum(r["paid_zat"] or 0 for r in paid)
    lines = ["📊 <b>Sales report</b>",
             f"✅ Paid: <b>{len(paid)}</b> orders · <b>{zat_to_zec(total)} {unit}</b>",
             f"⏳ Waiting: {len(pending)}",
             ]
    if under:
        lines.append(f"⚠️ Underpaid: {len(under)}")
    if paid:
        lines.append("")
        lines.append("Latest paid:")
        for r in paid[:5]:
            lines.append(f"• #{r['id']} {r['item']} — {zat_to_zec(r['paid_zat'])} {unit}")
    lines += ["",
              "🔑 <b>For your accountant:</b> share your <i>viewing key</i> (UFVK). "
              "With it they can independently verify every payment on-chain — "
              "but they can never spend your money, and nobody else can see your sales."]
    return "\n".join(lines)


def csv_bytes(rows, unit: str = "ZEC") -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["order", "item", f"price_{unit}", "price_fiat", "status", f"paid_{unit}", "paid_at_utc", "txid"])
    for r in rows:
        fiat = f"{r['fiat_amount']} {r['fiat_cur']}" if r["fiat_cur"] else ""
        paid_at = time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["paid_at"])) if r["paid_at"] else ""
        w.writerow([r["id"], r["item"], zat_to_zec(r["amount_zat"]), fiat, r["status"],
                    zat_to_zec(r["paid_zat"]) if r["paid_zat"] else "", paid_at, r["txid"] or ""])
    return buf.getvalue().encode("utf-8")
