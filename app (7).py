"""
WARUNG SERBA ADA - Web Toko Kelontong Online (gaya Warung Madura)
Framework : Flask + SQLite (database dibuat otomatis: toko.db)

Fitur:
- Katalog produk (makanan, minuman, alat mandi, keperluan dapur, dll) + cari + filter
- Keranjang belanja & checkout
- Pembayaran: Cash, QRIS, E-Wallet (DANA, GoPay, ShopeePay, OVO, LinkAja),
  Transfer Bank (BCA, BRI, BNI, Mandiri, BSI, CIMB Niaga, Permata, BTN)
- Pengambilan: Ambil di Tempat atau GoSend (diantar ke rumah)
- Login Pembeli & Login Admin (admin wajib memasukkan KODE ADMIN)
- Admin: kelola pesanan (ubah status) & kelola produk (tambah/ubah/hapus)

Cara jalan:
    pip install flask
    python app.py
Buka http://127.0.0.1:5000

Akun admin awal  : username  admin | password admin123 | kode admin WARUNG2026
(ganti kode admin lewat environment variable KODE_ADMIN)
"""
import os
import random
import secrets
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from jinja2 import DictLoader
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "ganti-kunci-rahasia-ini")

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "toko.db")
KODE_ADMIN = os.environ.get("KODE_ADMIN", "WARUNG2026")
ONGKIR_GOSEND = 10000  # ongkir flat (simulasi)

KATEGORI = ["Makanan", "Minuman", "Alat Mandi", "Keperluan Dapur", "Lainnya"]
STATUS = ["Menunggu Pembayaran", "Menunggu Verifikasi", "Diproses",
          "Siap Diambil", "Dikirim", "Selesai", "Dibatalkan"]

EWALLET = ["DANA", "GoPay", "ShopeePay", "OVO", "LinkAja"]
BANK = ["BCA", "BRI", "BNI", "Mandiri", "BSI", "CIMB Niaga", "Permata", "BTN"]
# Nomor rekening/akun TOKO (contoh dummy, ganti dengan milik toko sendiri)
AKUN = {
    "DANA": "0812-3456-7890", "GoPay": "0812-3456-7890",
    "ShopeePay": "0812-3456-7890", "OVO": "0812-3456-7890",
    "LinkAja": "0812-3456-7890",
    "BCA": "1234567890", "BRI": "123401001234567", "BNI": "0123456789",
    "Mandiri": "1400012345678", "BSI": "7123456789", "CIMB Niaga": "706123456789",
    "Permata": "4123456789", "BTN": "0012345678901",
}
NAMA_TOKO_REK = "Warung Serba Ada"
LABEL_METODE = {"cash": "Cash", "qris": "QRIS", "ewallet": "E-Wallet", "bank": "Transfer Bank"}

PRODUK_AWAL = [
    # nama, kategori, harga, stok, emoji
    ("Indomie Goreng", "Makanan", 3500, 100, "🍜"),
    ("Mie Sedaap Soto", "Makanan", 3300, 80, "🍜"),
    ("Roti Tawar", "Makanan", 16000, 20, "🍞"),
    ("Telur Ayam (1 butir)", "Makanan", 2500, 120, "🥚"),
    ("Beras 5 kg", "Makanan", 68000, 15, "🍚"),
    ("Biskuit Roma Kelapa", "Makanan", 9000, 40, "🍪"),
    ("Chitato", "Makanan", 11000, 30, "🥔"),
    ("Aqua 600 ml", "Minuman", 4000, 100, "💧"),
    ("Teh Botol Sosro", "Minuman", 5500, 60, "🍵"),
    ("Kopi Kapal Api Sachet", "Minuman", 1500, 150, "☕"),
    ("Susu Ultra 250 ml", "Minuman", 6500, 50, "🥛"),
    ("Coca-Cola 390 ml", "Minuman", 6000, 48, "🥤"),
    ("Sabun Lifebuoy", "Alat Mandi", 4500, 60, "🧼"),
    ("Shampoo Sunsilk Sachet", "Alat Mandi", 1000, 200, "🧴"),
    ("Pasta Gigi Pepsodent", "Alat Mandi", 12000, 35, "🪥"),
    ("Sikat Gigi", "Alat Mandi", 8000, 40, "🪥"),
    ("Minyak Goreng 1 L", "Keperluan Dapur", 18000, 40, "🛢️"),
    ("Gula Pasir 1 kg", "Keperluan Dapur", 17000, 45, "🧂"),
    ("Garam Dapur", "Keperluan Dapur", 3000, 60, "🧂"),
    ("Bawang Merah 250 g", "Keperluan Dapur", 12000, 25, "🧅"),
    ("Kecap Manis ABC", "Keperluan Dapur", 9500, 30, "🍶"),
    ("Deterjen Rinso 800 g", "Lainnya", 21000, 25, "🧺"),
    ("Rokok / Korek Api", "Lainnya", 3000, 50, "🔥"),
    ("Tisu Gulung", "Lainnya", 7000, 40, "🧻"),
]


# ----------------------------------------------------------------- DATABASE
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_=None):
    db = g.pop("db", None)
    if db:
        db.close()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def init_db():
    db = sqlite3.connect(DB)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nama TEXT NOT NULL,
        username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'pembeli');
    CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT, nama TEXT NOT NULL,
        kategori TEXT NOT NULL, harga INTEGER NOT NULL,
        stok INTEGER NOT NULL DEFAULT 0, emoji TEXT DEFAULT '📦');
    CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        subtotal INTEGER, ongkir INTEGER, total INTEGER,
        pengambilan TEXT, alamat TEXT, metode TEXT, sub_metode TEXT,
        catatan TEXT, status TEXT, dibuat TEXT);
    CREATE TABLE IF NOT EXISTS order_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER,
        product_id INTEGER, nama TEXT, harga INTEGER, qty INTEGER);
    """)
    if not db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
        db.execute("INSERT INTO users(nama,username,password,role) VALUES(?,?,?,?)",
                   ("Pemilik Toko", "admin", generate_password_hash("admin123"), "admin"))
    if not db.execute("SELECT 1 FROM products").fetchone():
        db.executemany("INSERT INTO products(nama,kategori,harga,stok,emoji) VALUES(?,?,?,?,?)",
                       PRODUK_AWAL)
    db.commit()
    db.close()


# ------------------------------------------------------------------ HELPERS
def rupiah(n):
    return "Rp " + f"{int(n or 0):,}".replace(",", ".")


app.jinja_env.filters["rupiah"] = rupiah


def qris_svg(seed):
    """QR palsu (visual simulasi). Ganti dengan QRIS asli milik toko / payment gateway."""
    rnd, n, s, out = random.Random(seed), 25, 8, []
    in_finder = lambda x, y: (x < 7 and y < 7) or (x >= n - 7 and y < 7) or (x < 7 and y >= n - 7)
    for y in range(n):
        for x in range(n):
            if not in_finder(x, y) and rnd.random() < 0.5:
                out.append(f'<rect x="{x*s}" y="{y*s}" width="{s}" height="{s}"/>')
    for fx, fy in [(0, 0), (n - 7, 0), (0, n - 7)]:
        out.append(f'<rect x="{fx*s}" y="{fy*s}" width="{7*s}" height="{7*s}"/>')
        out.append(f'<rect x="{(fx+1)*s}" y="{(fy+1)*s}" width="{5*s}" height="{5*s}" fill="#fff"/>')
        out.append(f'<rect x="{(fx+2)*s}" y="{(fy+2)*s}" width="{3*s}" height="{3*s}"/>')
    return Markup(f'<svg viewBox="0 0 {n*s} {n*s}" width="200" height="200" '
                  f'style="background:#fff;padding:8px;border:1px solid #ddd">{"".join(out)}</svg>')


app.jinja_env.globals["qris_svg"] = qris_svg


@app.context_processor
def inject():
    return dict(cart_count=sum(session.get("cart", {}).values()),
                role=session.get("role"), nama_user=session.get("nama"),
                STATUS=STATUS, KATEGORI=KATEGORI, EWALLET=EWALLET, BANK=BANK,
                AKUN=AKUN, REK_NAMA=NAMA_TOKO_REK, LABEL_METODE=LABEL_METODE,
                ONGKIR=ONGKIR_GOSEND)


def pembeli_required(f):
    @wraps(f)
    def wrap(*a, **k):
        if session.get("role") != "pembeli":
            flash("Silakan login sebagai pembeli dulu.", "warn")
            return redirect(url_for("login", next=request.path))
        return f(*a, **k)
    return wrap


def admin_required(f):
    @wraps(f)
    def wrap(*a, **k):
        if session.get("role") != "admin":
            flash("Halaman ini khusus admin.", "warn")
            return redirect(url_for("admin_login"))
        return f(*a, **k)
    return wrap


def cart_detail():
    items, subtotal = [], 0
    for pid, qty in session.get("cart", {}).items():
        p = query("SELECT * FROM products WHERE id=?", (int(pid),), one=True)
        if not p:
            continue
        sub = p["harga"] * qty
        subtotal += sub
        items.append(dict(id=p["id"], nama=p["nama"], emoji=p["emoji"], harga=p["harga"],
                          stok=p["stok"], qty=qty, sub=sub))
    return items, subtotal


# ------------------------------------------------------------------ KATALOG
@app.route("/")
def katalog():
    kat = request.args.get("kategori", "")
    q = request.args.get("q", "").strip()
    sql, args = "SELECT * FROM products WHERE 1=1", []
    if kat in KATEGORI:
        sql += " AND kategori=?"
        args.append(kat)
    if q:
        sql += " AND nama LIKE ?"
        args.append(f"%{q}%")
    produk = query(sql + " ORDER BY kategori, nama", args)
    return render_template("katalog.html", produk=produk, kat=kat, q=q)


# --------------------------------------------------------------------- AUTH
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        nama = request.form["nama"].strip()
        username = request.form["username"].strip().lower()
        pw = request.form["password"]
        if not nama or len(username) < 3 or len(pw) < 6:
            flash("Nama wajib diisi, username min. 3 karakter, password min. 6 karakter.", "err")
        elif query("SELECT 1 FROM users WHERE username=?", (username,), one=True):
            flash("Username sudah dipakai.", "err")
        else:
            execute("INSERT INTO users(nama,username,password,role) VALUES(?,?,?,'pembeli')",
                    (nama, username, generate_password_hash(pw)))
            flash("Pendaftaran berhasil, silakan login.", "ok")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = query("SELECT * FROM users WHERE username=?",
                  (request.form["username"].strip().lower(),), one=True)
        if not u or not check_password_hash(u["password"], request.form["password"]):
            flash("Username atau password salah.", "err")
        elif u["role"] == "admin":
            flash("Akun admin harus login lewat halaman Login Admin.", "err")
        else:
            cart = session.get("cart", {})
            session.clear()
            session.update(uid=u["id"], role="pembeli", nama=u["nama"], cart=cart)
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") else url_for("katalog"))
    return render_template("login.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        u = query("SELECT * FROM users WHERE username=? AND role='admin'",
                  (request.form["username"].strip().lower(),), one=True)
        kode = request.form.get("kode", "")
        ok_kode = secrets.compare_digest(kode.encode(), KODE_ADMIN.encode())
        if u and check_password_hash(u["password"], request.form["password"]) and ok_kode:
            session.clear()
            session.update(uid=u["id"], role="admin", nama=u["nama"])
            return redirect(url_for("admin_pesanan"))
        flash("Username, password, atau kode admin salah.", "err")
    return render_template("admin_login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda sudah keluar.", "ok")
    return redirect(url_for("katalog"))


# ------------------------------------------------------------------ KERANJANG
@app.route("/keranjang")
def keranjang():
    items, subtotal = cart_detail()
    return render_template("keranjang.html", items=items, subtotal=subtotal)


@app.route("/keranjang/tambah/<int:pid>", methods=["POST"])
def keranjang_tambah(pid):
    if session.get("role") == "admin":
        flash("Admin tidak bisa berbelanja.", "warn")
        return redirect(url_for("katalog"))
    p = query("SELECT * FROM products WHERE id=?", (pid,), one=True)
    if not p:
        abort(404)
    try:
        qty = max(1, int(request.form.get("qty", 1)))
    except ValueError:
        qty = 1
    cart = session.get("cart", {})
    baru = cart.get(str(pid), 0) + qty
    if baru > p["stok"]:
        flash(f"Stok {p['nama']} tinggal {p['stok']}.", "warn")
        baru = p["stok"]
    if baru > 0:
        cart[str(pid)] = baru
        flash(f"{p['nama']} masuk keranjang.", "ok")
    session["cart"] = cart
    return redirect(request.referrer or url_for("katalog"))


@app.route("/keranjang/update", methods=["POST"])
def keranjang_update():
    cart = {}
    for key, val in request.form.items():
        if key.startswith("qty_"):
            try:
                qty = int(val)
            except ValueError:
                continue
            if qty > 0:
                cart[key[4:]] = qty
    session["cart"] = cart
    flash("Keranjang diperbarui.", "ok")
    return redirect(url_for("keranjang"))


@app.route("/keranjang/hapus/<int:pid>", methods=["POST"])
def keranjang_hapus(pid):
    cart = session.get("cart", {})
    cart.pop(str(pid), None)
    session["cart"] = cart
    return redirect(url_for("keranjang"))


# ------------------------------------------------------------------ CHECKOUT
@app.route("/checkout", methods=["GET", "POST"])
@pembeli_required
def checkout():
    items, subtotal = cart_detail()
    if not items:
        flash("Keranjang masih kosong.", "warn")
        return redirect(url_for("katalog"))
    f = request.form
    if request.method == "POST":
        pengambilan, metode = f.get("pengambilan"), f.get("metode")
        alamat, catatan = f.get("alamat", "").strip(), f.get("catatan", "").strip()
        sub_metode, err = "", None
        if pengambilan not in ("ambil", "gosend"):
            err = "Pilih cara pengambilan barang."
        elif pengambilan == "gosend" and len(alamat) < 10:
            err = "Alamat pengantaran wajib diisi lengkap."
        elif metode not in LABEL_METODE:
            err = "Pilih metode pembayaran."
        elif metode == "cash" and pengambilan == "gosend":
            err = "Cash hanya untuk ambil di tempat. Untuk GoSend pilih QRIS / E-Wallet / Transfer Bank."
        elif metode == "ewallet" and f.get("ewallet") not in EWALLET:
            err = "Pilih jenis e-wallet."
        elif metode == "bank" and f.get("bank") not in BANK:
            err = "Pilih bank tujuan transfer."
        else:
            for i in items:
                if i["qty"] > i["stok"]:
                    err = f"Stok {i['nama']} tidak cukup (sisa {i['stok']})."
                    break
        if err:
            flash(err, "err")
        else:
            if metode == "ewallet":
                sub_metode = f["ewallet"]
            elif metode == "bank":
                sub_metode = f["bank"]
            ongkir = ONGKIR_GOSEND if pengambilan == "gosend" else 0
            db = get_db()
            cur = db.execute(
                """INSERT INTO orders(user_id,subtotal,ongkir,total,pengambilan,alamat,metode,
                   sub_metode,catatan,status,dibuat) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (session["uid"], subtotal, ongkir, subtotal + ongkir, pengambilan,
                 alamat if pengambilan == "gosend" else "", metode, sub_metode, catatan,
                 "Menunggu Pembayaran", datetime.now().strftime("%d-%m-%Y %H:%M")))
            oid = cur.lastrowid
            for i in items:
                db.execute("INSERT INTO order_items(order_id,product_id,nama,harga,qty) VALUES(?,?,?,?,?)",
                           (oid, i["id"], i["nama"], i["harga"], i["qty"]))
                db.execute("UPDATE products SET stok=stok-? WHERE id=?", (i["qty"], i["id"]))
            db.commit()
            session["cart"] = {}
            flash("Pesanan berhasil dibuat! Silakan selesaikan pembayaran.", "ok")
            return redirect(url_for("pesanan_detail", oid=oid))
    return render_template("checkout.html", items=items, subtotal=subtotal, f=f)


# ------------------------------------------------------------------- PESANAN
def get_order(oid):
    o = query("SELECT o.*, u.nama AS pembeli FROM orders o JOIN users u ON u.id=o.user_id "
              "WHERE o.id=?", (oid,), one=True)
    if not o:
        abort(404)
    if session.get("role") != "admin" and o["user_id"] != session.get("uid"):
        abort(403)
    return o


@app.route("/pesanan")
@pembeli_required
def pesanan():
    rows = query("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (session["uid"],))
    return render_template("pesanan.html", rows=rows)


@app.route("/pesanan/<int:oid>")
def pesanan_detail(oid):
    if not session.get("role"):
        return redirect(url_for("login"))
    o = get_order(oid)
    items = query("SELECT * FROM order_items WHERE order_id=?", (oid,))
    return render_template("pesanan_detail.html", o=o, items=items)


@app.route("/pesanan/<int:oid>/bayar", methods=["POST"])
@pembeli_required
def pesanan_bayar(oid):
    o = get_order(oid)
    if o["status"] == "Menunggu Pembayaran" and o["metode"] != "cash":
        execute("UPDATE orders SET status='Menunggu Verifikasi' WHERE id=?", (oid,))
        flash("Terima kasih! Pembayaran Anda akan diverifikasi admin.", "ok")
    return redirect(url_for("pesanan_detail", oid=oid))


def batalkan(oid):
    db = get_db()
    for it in db.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall():
        db.execute("UPDATE products SET stok=stok+? WHERE id=?", (it["qty"], it["product_id"]))
    db.execute("UPDATE orders SET status='Dibatalkan' WHERE id=?", (oid,))
    db.commit()


@app.route("/pesanan/<int:oid>/batal", methods=["POST"])
@pembeli_required
def pesanan_batal(oid):
    o = get_order(oid)
    if o["status"] == "Menunggu Pembayaran":
        batalkan(oid)
        flash("Pesanan dibatalkan.", "ok")
    return redirect(url_for("pesanan_detail", oid=oid))


# -------------------------------------------------------------------- ADMIN
@app.route("/admin")
@admin_required
def admin_pesanan():
    filt = request.args.get("status", "")
    sql = "SELECT o.*, u.nama AS pembeli FROM orders o JOIN users u ON u.id=o.user_id"
    args = []
    if filt in STATUS:
        sql += " WHERE o.status=?"
        args.append(filt)
    orders = []
    for o in query(sql + " ORDER BY o.id DESC", args):
        its = query("SELECT nama, qty FROM order_items WHERE order_id=?", (o["id"],))
        orders.append(dict(o, ringkas=", ".join(f"{i['nama']} x{i['qty']}" for i in its)))
    stat = dict(
        baru=query("SELECT COUNT(*) c FROM orders WHERE status IN "
                   "('Menunggu Pembayaran','Menunggu Verifikasi')", one=True)["c"],
        proses=query("SELECT COUNT(*) c FROM orders WHERE status IN "
                     "('Diproses','Siap Diambil','Dikirim')", one=True)["c"],
        omzet=query("SELECT COALESCE(SUM(total),0) c FROM orders WHERE status='Selesai'",
                    one=True)["c"],
    )
    return render_template("admin_pesanan.html", orders=orders, stat=stat, filt=filt)


@app.route("/admin/pesanan/<int:oid>/status", methods=["POST"])
@admin_required
def admin_status(oid):
    o = get_order(oid)
    baru = request.form.get("status")
    if baru in STATUS and baru != o["status"]:
        if o["status"] == "Dibatalkan":
            flash("Pesanan yang sudah dibatalkan tidak bisa diubah.", "warn")
        elif baru == "Dibatalkan":
            batalkan(oid)
            flash(f"Pesanan #{oid} dibatalkan, stok dikembalikan.", "ok")
        else:
            execute("UPDATE orders SET status=? WHERE id=?", (baru, oid))
            flash(f"Status pesanan #{oid} -> {baru}.", "ok")
    return redirect(request.referrer or url_for("admin_pesanan"))


@app.route("/admin/produk")
@admin_required
def admin_produk():
    return render_template("admin_produk.html",
                           produk=query("SELECT * FROM products ORDER BY kategori, nama"))


def baca_produk():
    try:
        nama = request.form["nama"].strip()
        harga, stok = int(request.form["harga"]), int(request.form["stok"])
        kategori = request.form["kategori"]
        if not nama or harga < 0 or stok < 0 or kategori not in KATEGORI:
            return None
        return (nama, kategori, harga, stok, request.form.get("emoji", "📦").strip() or "📦")
    except (ValueError, KeyError):
        return None


@app.route("/admin/produk/baru", methods=["GET", "POST"])
@admin_required
def admin_produk_baru():
    if request.method == "POST":
        d = baca_produk()
        if d:
            execute("INSERT INTO products(nama,kategori,harga,stok,emoji) VALUES(?,?,?,?,?)", d)
            flash("Produk ditambahkan.", "ok")
            return redirect(url_for("admin_produk"))
        flash("Data produk tidak valid.", "err")
    return render_template("admin_produk_form.html", p=None)


@app.route("/admin/produk/<int:pid>/ubah", methods=["GET", "POST"])
@admin_required
def admin_produk_ubah(pid):
    p = query("SELECT * FROM products WHERE id=?", (pid,), one=True)
    if not p:
        abort(404)
    if request.method == "POST":
        d = baca_produk()
        if d:
            execute("UPDATE products SET nama=?,kategori=?,harga=?,stok=?,emoji=? WHERE id=?",
                    d + (pid,))
            flash("Produk diperbarui.", "ok")
            return redirect(url_for("admin_produk"))
        flash("Data produk tidak valid.", "err")
    return render_template("admin_produk_form.html", p=p)


@app.route("/admin/produk/<int:pid>/hapus", methods=["POST"])
@admin_required
def admin_produk_hapus(pid):
    execute("DELETE FROM products WHERE id=?", (pid,))
    flash("Produk dihapus.", "ok")
    return redirect(url_for("admin_produk"))


# ---------------------------------------------------------------- TEMPLATES
TEMPLATES = {}

TEMPLATES["base.html"] = """<!doctype html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{% block title %}Warung Serba Ada{% endblock %}</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:#f4f6f3;color:#1f2a1f}
header{background:#1b7a3d;color:#fff;padding:12px 20px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
header a{color:#fff;text-decoration:none}.brand{font-weight:700;font-size:1.25rem}
nav a{margin-left:14px;font-size:.95rem}nav a:hover{text-decoration:underline}
main{max-width:1050px;margin:20px auto;padding:0 16px}
.flash{padding:10px 14px;border-radius:8px;margin-bottom:10px}
.ok{background:#d9f3e0;color:#14532d}.err{background:#fde2e2;color:#7f1d1d}.warn{background:#fff3cd;color:#664d03}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:14px}
.card{background:#fff;border-radius:12px;padding:14px;box-shadow:0 1px 4px #0001}
.emoji{font-size:3rem;text-align:center}.harga{color:#1b7a3d;font-weight:700}
.muted{color:#6b7280;font-size:.85rem}
button,.btn{background:#1b7a3d;color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer;text-decoration:none;font-size:.9rem;display:inline-block}
button:hover,.btn:hover{background:#15612f}.btn.red,button.red{background:#c0392b}.btn.gray,button.gray{background:#6b7280}
button:disabled{background:#aaa;cursor:not-allowed}
input,select,textarea{padding:8px;border:1px solid #cbd5c8;border-radius:8px;font:inherit;width:100%}
input[type=radio]{width:auto}label{display:block;margin:10px 0 4px;font-weight:600}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden}
th,td{padding:10px;border-bottom:1px solid #eee;text-align:left;vertical-align:top;font-size:.92rem}th{background:#e8efe6}
.chips a{display:inline-block;padding:6px 12px;border-radius:20px;background:#fff;color:#1b7a3d;text-decoration:none;margin:0 6px 6px 0;border:1px solid #1b7a3d}
.chips a.on{background:#1b7a3d;color:#fff}
.box{background:#fff;border-radius:12px;padding:18px;margin-bottom:16px;box-shadow:0 1px 4px #0001}
.narrow{max-width:420px;margin:30px auto}.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.badge{padding:3px 10px;border-radius:20px;background:#e8efe6;font-size:.8rem;font-weight:600}
.opt{border:1px solid #cbd5c8;border-radius:10px;padding:10px;margin:6px 0;background:#fff}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:16px}
.stats div{background:#fff;border-radius:12px;padding:14px}.stats b{font-size:1.4rem;display:block}
.inline{display:inline}.right{text-align:right}
</style></head><body>
<header><a class="brand" href="{{ url_for('katalog') }}">🏪 Warung Serba Ada</a>
<nav>
{% if role == 'admin' %}
 <a href="{{ url_for('admin_pesanan') }}">Pesanan</a><a href="{{ url_for('admin_produk') }}">Produk</a>
 <a href="{{ url_for('logout') }}">Keluar ({{ nama_user }})</a>
{% else %}
 <a href="{{ url_for('katalog') }}">Belanja</a>
 <a href="{{ url_for('keranjang') }}">🛒 Keranjang ({{ cart_count }})</a>
 {% if role == 'pembeli' %}<a href="{{ url_for('pesanan') }}">Pesanan Saya</a>
 <a href="{{ url_for('logout') }}">Keluar ({{ nama_user }})</a>
 {% else %}<a href="{{ url_for('login') }}">Masuk</a><a href="{{ url_for('register') }}">Daftar</a>
 <a href="{{ url_for('admin_login') }}">Admin</a>{% endif %}
{% endif %}
</nav></header>
<main>
{% with msgs = get_flashed_messages(with_categories=true) %}{% for c, m in msgs %}<div class="flash {{ c }}">{{ m }}</div>{% endfor %}{% endwith %}
{% block content %}{% endblock %}
</main></body></html>"""

TEMPLATES["katalog.html"] = """{% extends 'base.html' %}{% block content %}
<form class="row" method="get" style="margin-bottom:12px">
 <input name="q" value="{{ q }}" placeholder="Cari barang..." style="max-width:320px">
 {% if kat %}<input type="hidden" name="kategori" value="{{ kat }}">{% endif %}
 <button>Cari</button></form>
<div class="chips"><a href="{{ url_for('katalog') }}" class="{{ 'on' if not kat }}">Semua</a>
{% for k in KATEGORI %}<a href="{{ url_for('katalog', kategori=k) }}" class="{{ 'on' if kat == k }}">{{ k }}</a>{% endfor %}</div>
<div class="grid">
{% for p in produk %}
 <div class="card"><div class="emoji">{{ p.emoji }}</div><b>{{ p.nama }}</b>
 <div class="muted">{{ p.kategori }} • stok {{ p.stok }}</div>
 <div class="harga">{{ p.harga|rupiah }}</div>
 {% if p.stok > 0 and role != 'admin' %}
 <form method="post" action="{{ url_for('keranjang_tambah', pid=p.id) }}" class="row" style="margin-top:8px">
  <input type="number" name="qty" value="1" min="1" max="{{ p.stok }}" style="width:70px"><button>+ Keranjang</button></form>
 {% elif p.stok <= 0 %}<button disabled style="margin-top:8px">Stok habis</button>{% endif %}
 </div>
{% else %}<p>Barang tidak ditemukan.</p>{% endfor %}
</div>{% endblock %}"""

TEMPLATES["register.html"] = """{% extends 'base.html' %}{% block content %}
<div class="box narrow"><h2>Daftar Pembeli</h2>
<form method="post"><label>Nama lengkap</label><input name="nama" required>
<label>Username</label><input name="username" required minlength="3">
<label>Password (min. 6 karakter)</label><input type="password" name="password" required minlength="6">
<p><button>Daftar</button> <a href="{{ url_for('login') }}">Sudah punya akun?</a></p></form></div>{% endblock %}"""

TEMPLATES["login.html"] = """{% extends 'base.html' %}{% block content %}
<div class="box narrow"><h2>Login Pembeli</h2>
<form method="post"><label>Username</label><input name="username" required>
<label>Password</label><input type="password" name="password" required>
<p><button>Masuk</button> <a href="{{ url_for('register') }}">Daftar akun baru</a></p></form>
<p class="muted">Pemilik toko? <a href="{{ url_for('admin_login') }}">Login Admin</a></p></div>{% endblock %}"""

TEMPLATES["admin_login.html"] = """{% extends 'base.html' %}{% block content %}
<div class="box narrow"><h2>🔐 Login Admin</h2>
<form method="post"><label>Username</label><input name="username" required>
<label>Password</label><input type="password" name="password" required>
<label>Kode Admin</label><input type="password" name="kode" required placeholder="Kode rahasia khusus admin">
<p><button>Masuk Admin</button></p></form>
<p class="muted">Pembeli tidak bisa masuk tanpa kode admin yang benar.</p></div>{% endblock %}"""

TEMPLATES["keranjang.html"] = """{% extends 'base.html' %}{% block content %}
<h2>🛒 Keranjang Belanja</h2>
{% if items %}
<form method="post" action="{{ url_for('keranjang_update') }}">
<table><tr><th>Barang</th><th>Harga</th><th>Jumlah</th><th>Subtotal</th><th></th></tr>
{% for i in items %}<tr><td>{{ i.emoji }} {{ i.nama }}<div class="muted">stok {{ i.stok }}</div></td>
<td>{{ i.harga|rupiah }}</td>
<td><input type="number" name="qty_{{ i.id }}" value="{{ i.qty }}" min="0" max="{{ i.stok }}" style="width:80px"></td>
<td>{{ i.sub|rupiah }}</td>
<td><button class="red" formaction="{{ url_for('keranjang_hapus', pid=i.id) }}">✕</button></td></tr>{% endfor %}
<tr><td colspan="3" class="right"><b>Subtotal</b></td><td colspan="2"><b>{{ subtotal|rupiah }}</b></td></tr></table>
<p class="row"><button class="gray">Perbarui Jumlah</button>
<a class="btn" href="{{ url_for('checkout') }}">Checkout →</a></p></form>
{% else %}<div class="box">Keranjang kosong. <a href="{{ url_for('katalog') }}">Yuk belanja!</a></div>{% endif %}
{% endblock %}"""

TEMPLATES["checkout.html"] = """{% extends 'base.html' %}{% block content %}
<h2>Checkout</h2>
<form method="post">
<div class="box"><h3>Ringkasan Pesanan</h3>
{% for i in items %}<div class="row" style="justify-content:space-between"><span>{{ i.emoji }} {{ i.nama }} x{{ i.qty }}</span><span>{{ i.sub|rupiah }}</span></div>{% endfor %}
<hr><div class="row" style="justify-content:space-between"><span>Subtotal</span><b>{{ subtotal|rupiah }}</b></div>
<div class="row" style="justify-content:space-between"><span>Ongkir GoSend</span><b id="ongkir">Rp 0</b></div>
<div class="row" style="justify-content:space-between"><span>Total</span><b id="total" class="harga">{{ subtotal|rupiah }}</b></div></div>

<div class="box"><h3>1. Pengambilan Barang</h3>
<div class="opt"><label style="margin:0"><input type="radio" name="pengambilan" value="ambil" {{ 'checked' if f.get('pengambilan','ambil')=='ambil' }} onchange="upd()"> 🏬 Ambil di tempat (gratis)</label></div>
<div class="opt"><label style="margin:0"><input type="radio" name="pengambilan" value="gosend" {{ 'checked' if f.get('pengambilan')=='gosend' }} onchange="upd()"> 🛵 GoSend - diantar ke rumah (ongkir {{ ONGKIR|rupiah }})</label></div>
<div id="alamatBox" style="display:none"><label>Alamat pengantaran lengkap</label>
<textarea name="alamat" rows="3" placeholder="Jalan, RT/RW, kelurahan, kecamatan, patokan...">{{ f.get('alamat','') }}</textarea></div>
<label>Catatan (opsional)</label><input name="catatan" value="{{ f.get('catatan','') }}"></div>

<div class="box"><h3>2. Metode Pembayaran</h3>
<div class="opt"><label style="margin:0"><input type="radio" id="bayar_cash" name="metode" value="cash" {{ 'checked' if f.get('metode')=='cash' }} onchange="upd()"> 💵 Cash (bayar di kasir saat ambil di tempat)</label></div>
<div class="opt"><label style="margin:0"><input type="radio" id="bayar_qris" name="metode" value="qris" {{ 'checked' if f.get('metode')=='qris' }} onchange="upd()"> 📱 QRIS</label></div>
<div class="opt"><label style="margin:0"><input type="radio" name="metode" value="ewallet" {{ 'checked' if f.get('metode')=='ewallet' }} onchange="upd()"> 👛 Transfer E-Wallet</label>
<div id="ewBox" style="display:none"><select name="ewallet">{% for e in EWALLET %}<option {{ 'selected' if f.get('ewallet')==e }}>{{ e }}</option>{% endfor %}</select></div></div>
<div class="opt"><label style="margin:0"><input type="radio" name="metode" value="bank" {{ 'checked' if f.get('metode')=='bank' }} onchange="upd()"> 🏦 Transfer Bank</label>
<div id="bankBox" style="display:none"><select name="bank">{% for b in BANK %}<option {{ 'selected' if f.get('bank')==b }}>{{ b }}</option>{% endfor %}</select></div></div>
</div>
<button style="font-size:1.05rem;padding:12px 22px">Buat Pesanan</button></form>
<script>
const SUB={{ subtotal }}, ONG={{ ONGKIR }};
const rp=n=>'Rp '+n.toString().replace(/\\B(?=(\\d{3})+(?!\\d))/g,'.');
function upd(){
 const ant=document.querySelector('input[name=pengambilan]:checked').value;
 document.getElementById('alamatBox').style.display=ant==='gosend'?'block':'none';
 const cash=document.getElementById('bayar_cash');
 cash.disabled=(ant==='gosend');
 if(cash.disabled&&cash.checked){document.getElementById('bayar_qris').checked=true;}
 const m=document.querySelector('input[name=metode]:checked');
 document.getElementById('ewBox').style.display=(m&&m.value==='ewallet')?'block':'none';
 document.getElementById('bankBox').style.display=(m&&m.value==='bank')?'block':'none';
 const o=ant==='gosend'?ONG:0;
 document.getElementById('ongkir').textContent=rp(o);
 document.getElementById('total').textContent=rp(SUB+o);
}
upd();
</script>{% endblock %}"""

TEMPLATES["pesanan.html"] = """{% extends 'base.html' %}{% block content %}
<h2>Pesanan Saya</h2>
{% if rows %}<table><tr><th>No</th><th>Tanggal</th><th>Total</th><th>Pembayaran</th><th>Pengambilan</th><th>Status</th><th></th></tr>
{% for o in rows %}<tr><td>#{{ o.id }}</td><td>{{ o.dibuat }}</td><td>{{ o.total|rupiah }}</td>
<td>{{ LABEL_METODE[o.metode] }}{% if o.sub_metode %} ({{ o.sub_metode }}){% endif %}</td>
<td>{{ 'GoSend' if o.pengambilan=='gosend' else 'Ambil di tempat' }}</td>
<td><span class="badge">{{ o.status }}</span></td>
<td><a class="btn" href="{{ url_for('pesanan_detail', oid=o.id) }}">Detail</a></td></tr>{% endfor %}</table>
{% else %}<div class="box">Belum ada pesanan.</div>{% endif %}{% endblock %}"""

TEMPLATES["pesanan_detail.html"] = """{% extends 'base.html' %}{% block content %}
<h2>Pesanan #{{ o.id }} <span class="badge">{{ o.status }}</span></h2>
<div class="box"><div class="muted">{{ o.dibuat }} • Pembeli: {{ o.pembeli }}</div>
<table style="margin-top:10px"><tr><th>Barang</th><th>Harga</th><th>Qty</th><th>Subtotal</th></tr>
{% for i in items %}<tr><td>{{ i.nama }}</td><td>{{ i.harga|rupiah }}</td><td>{{ i.qty }}</td><td>{{ (i.harga*i.qty)|rupiah }}</td></tr>{% endfor %}
<tr><td colspan="3" class="right">Subtotal</td><td>{{ o.subtotal|rupiah }}</td></tr>
<tr><td colspan="3" class="right">Ongkir</td><td>{{ o.ongkir|rupiah }}</td></tr>
<tr><td colspan="3" class="right"><b>Total</b></td><td><b>{{ o.total|rupiah }}</b></td></tr></table></div>

<div class="box"><h3>Pengambilan</h3>
{% if o.pengambilan == 'gosend' %}🛵 <b>GoSend</b> ke: {{ o.alamat }}{% else %}🏬 <b>Ambil di tempat</b> - tunjukkan nomor pesanan #{{ o.id }} ke kasir.{% endif %}
{% if o.catatan %}<div class="muted">Catatan: {{ o.catatan }}</div>{% endif %}</div>

<div class="box"><h3>Pembayaran - {{ LABEL_METODE[o.metode] }}{% if o.sub_metode %} ({{ o.sub_metode }}){% endif %}</h3>
{% if o.status == 'Dibatalkan' %}<p>Pesanan dibatalkan.</p>
{% elif o.metode == 'cash' %}<p>Bayar tunai <b>{{ o.total|rupiah }}</b> di kasir saat mengambil barang.</p>
{% elif o.metode == 'qris' %}<p>Scan QRIS berikut lalu bayar <b>{{ o.total|rupiah }}</b>:</p>{{ qris_svg(o.id) }}
 <p class="muted">(Simulasi - ganti dengan QRIS asli toko)</p>
{% elif o.metode == 'ewallet' %}<p>Transfer <b>{{ o.total|rupiah }}</b> ke {{ o.sub_metode }}:</p>
 <p style="font-size:1.3rem"><b>{{ AKUN[o.sub_metode] }}</b> <span class="muted">a.n. {{ REK_NAMA }}</span></p>
{% elif o.metode == 'bank' %}<p>Transfer <b>{{ o.total|rupiah }}</b> ke Bank {{ o.sub_metode }}:</p>
 <p style="font-size:1.3rem"><b>{{ AKUN[o.sub_metode] }}</b> <span class="muted">a.n. {{ REK_NAMA }}</span></p>{% endif %}
{% if role == 'pembeli' and o.status == 'Menunggu Pembayaran' %}
<div class="row">
{% if o.metode != 'cash' %}<form method="post" action="{{ url_for('pesanan_bayar', oid=o.id) }}"><button>✅ Saya sudah bayar</button></form>{% endif %}
<form method="post" action="{{ url_for('pesanan_batal', oid=o.id) }}" onsubmit="return confirm('Batalkan pesanan ini?')"><button class="red">Batalkan Pesanan</button></form></div>
{% endif %}</div>
<a class="btn gray" href="{{ url_for('admin_pesanan') if role=='admin' else url_for('pesanan') }}">← Kembali</a>{% endblock %}"""

TEMPLATES["admin_pesanan.html"] = """{% extends 'base.html' %}{% block content %}
<h2>Dashboard Admin - Pesanan</h2>
<div class="stats"><div><span class="muted">Perlu dibayar/diverifikasi</span><b>{{ stat.baru }}</b></div>
<div><span class="muted">Sedang diproses/dikirim</span><b>{{ stat.proses }}</b></div>
<div><span class="muted">Omzet (pesanan selesai)</span><b>{{ stat.omzet|rupiah }}</b></div></div>
<div class="chips"><a href="{{ url_for('admin_pesanan') }}" class="{{ 'on' if not filt }}">Semua</a>
{% for s in STATUS %}<a href="{{ url_for('admin_pesanan', status=s) }}" class="{{ 'on' if filt==s }}">{{ s }}</a>{% endfor %}</div>
<table><tr><th>No</th><th>Pembeli / Waktu</th><th>Barang</th><th>Total</th><th>Bayar & Ambil</th><th>Status</th></tr>
{% for o in orders %}<tr><td><a href="{{ url_for('pesanan_detail', oid=o.id) }}">#{{ o.id }}</a></td>
<td>{{ o.pembeli }}<div class="muted">{{ o.dibuat }}</div></td><td>{{ o.ringkas }}</td><td>{{ o.total|rupiah }}</td>
<td>{{ LABEL_METODE[o.metode] }}{% if o.sub_metode %} ({{ o.sub_metode }}){% endif %}<br>
{% if o.pengambilan=='gosend' %}🛵 GoSend<div class="muted">{{ o.alamat }}</div>{% else %}🏬 Ambil di tempat{% endif %}</td>
<td><form method="post" action="{{ url_for('admin_status', oid=o.id) }}" class="row">
<select name="status" style="width:auto">{% for s in STATUS %}<option {{ 'selected' if s==o.status }}>{{ s }}</option>{% endfor %}</select>
<button>Simpan</button></form></td></tr>
{% else %}<tr><td colspan="6">Belum ada pesanan.</td></tr>{% endfor %}</table>{% endblock %}"""

TEMPLATES["admin_produk.html"] = """{% extends 'base.html' %}{% block content %}
<div class="row" style="justify-content:space-between"><h2>Kelola Produk</h2>
<a class="btn" href="{{ url_for('admin_produk_baru') }}">+ Tambah Produk</a></div>
<table><tr><th></th><th>Nama</th><th>Kategori</th><th>Harga</th><th>Stok</th><th></th></tr>
{% for p in produk %}<tr><td>{{ p.emoji }}</td><td>{{ p.nama }}</td><td>{{ p.kategori }}</td><td>{{ p.harga|rupiah }}</td>
<td>{{ p.stok }}</td><td class="row">
<a class="btn gray" href="{{ url_for('admin_produk_ubah', pid=p.id) }}">Ubah</a>
<form method="post" action="{{ url_for('admin_produk_hapus', pid=p.id) }}" onsubmit="return confirm('Hapus produk ini?')"><button class="red">Hapus</button></form></td></tr>{% endfor %}</table>{% endblock %}"""

TEMPLATES["admin_produk_form.html"] = """{% extends 'base.html' %}{% block content %}
<div class="box narrow"><h2>{{ 'Ubah' if p else 'Tambah' }} Produk</h2>
<form method="post"><label>Nama barang</label><input name="nama" required value="{{ p.nama if p else '' }}">
<label>Kategori</label><select name="kategori">{% for k in KATEGORI %}<option {{ 'selected' if p and p.kategori==k }}>{{ k }}</option>{% endfor %}</select>
<label>Harga (Rp)</label><input type="number" name="harga" min="0" required value="{{ p.harga if p else '' }}">
<label>Stok</label><input type="number" name="stok" min="0" required value="{{ p.stok if p else '' }}">
<label>Emoji</label><input name="emoji" value="{{ p.emoji if p else '📦' }}">
<p class="row"><button>Simpan</button><a class="btn gray" href="{{ url_for('admin_produk') }}">Batal</a></p></form></div>{% endblock %}"""

app.jinja_env.loader = DictLoader(TEMPLATES)

init_db()

if __name__ == "__main__":
    app.run(debug=True)
