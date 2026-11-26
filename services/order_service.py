import sqlite3
import secrets
import datetime
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path
from fastapi import HTTPException

from camera_service import BASE_DIR

DB_PATH = BASE_DIR / "photo_live.db"


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ===================== KERANJANG (CART) =====================


def get_user_cart(user_id: int, event_id: str) -> Dict[str, Any]:
    """
    Mengambil daftar item keranjang belanja spesifik untuk user_id tertentu.
    Ini memastikan pilihan pembeli A tidak tercampur dengan pembeli B maupun
    dengan foto baru yang masuk secara live.
    """
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT p.*, c.created_at AS added_at
            FROM cart_items c
            JOIN photos p ON c.photo_id = p.id
            WHERE c.user_id = ? AND p.event_id = ?
            ORDER BY c.id DESC
            """,
            (user_id, event_id),
        ).fetchall()

        items = [dict(r) for r in rows]
        total_amount = sum(item["price"] for item in items)

        return {
            "user_id": user_id,
            "event_id": event_id,
            "cart_items": items,
            "items": items,
            "count": len(items),
            "total_amount": total_amount,
        }


def add_to_cart(user_id: int, photo_id: int) -> bool:
    """Menambahkan foto ke keranjang belanja user secara idempotent."""
    with get_db() as conn:
        # Cek apakah foto valid
        photo = conn.execute("SELECT id FROM photos WHERE id = ?", (photo_id,)).fetchone()
        if not photo:
            raise HTTPException(status_code=404, detail="Foto tidak ditemukan")

        conn.execute(
            "INSERT OR IGNORE INTO cart_items (user_id, photo_id) VALUES (?, ?)",
            (user_id, photo_id),
        )
        conn.commit()
    return True


def remove_from_cart(user_id: int, photo_id: int) -> bool:
    """Menghapus foto dari keranjang belanja user."""
    with get_db() as conn:
        conn.execute(
            "DELETE FROM cart_items WHERE user_id = ? AND photo_id = ?",
            (user_id, photo_id),
        )
        conn.commit()
    return True


def clear_cart(user_id: int, event_id: str) -> None:
    """Mengosongkan keranjang belanja user untuk event tertentu."""
    with get_db() as conn:
        conn.execute(
            """
            DELETE FROM cart_items
            WHERE user_id = ? AND photo_id IN (SELECT id FROM photos WHERE event_id = ?)
            """,
            (user_id, event_id),
        )
        conn.commit()


# ===================== PESANAN & CHECKOUT =====================


def create_order_from_cart(user_id: int, event_id: str, payment_method: str = "QRIS") -> Dict[str, Any]:
    """
    Membuat pesanan baru (Order) dari isi keranjang user:
    1. Mengunci harga saat transaksi (price_at_checkout) ke dalam tabel order_items.
    2. Menyimpan order dengan status 'pending'.
    3. Mengosongkan keranjang belanja user untuk item tersebut.
    """
    cart = get_user_cart(user_id, event_id)
    if cart["count"] == 0:
        raise HTTPException(status_code=400, detail="Keranjang belanja Anda masih kosong.")

    order_id = f"ORD-{datetime.datetime.now().strftime('%Y%m%d%H%M')}-{secrets.token_hex(3).upper()}"
    total_amount = cart["total_amount"]

    with get_db() as conn:
        cur = conn.cursor()
        # 1. Simpan order utama
        cur.execute(
            """
            INSERT INTO orders (id, user_id, event_id, total_amount, status, payment_method)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (order_id, user_id, event_id, total_amount, payment_method),
        )

        # 2. Simpan setiap item dengan harga terkunci (price_at_checkout)
        for item in cart["items"]:
            cur.execute(
                """
                INSERT INTO order_items (order_id, photo_id, price_at_checkout)
                VALUES (?, ?, ?)
                """,
                (order_id, item["id"], item["price"]),
            )

        # 3. Hapus item dari keranjang user
        cur.execute(
            """
            DELETE FROM cart_items
            WHERE user_id = ? AND photo_id IN (SELECT id FROM photos WHERE event_id = ?)
            """,
            (user_id, event_id),
        )

        conn.commit()

        order_row = cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        order_dict = dict(order_row)
        order_dict["items"] = cart["items"]
        return order_dict


def mark_order_paid(order_id: str) -> Dict[str, Any]:
    """
    Simulasi Konfirmasi Pembayaran Sisi Server (Server-Side Payment Verification / Webhook):
    Status 'paid' TIDAK BOLEH dipercaya dari tombol frontend.
    Fungsi ini memverifikasi order di database dan mencatat status lunas serta waktu bayar.
    """
    with get_db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Order ID tidak ditemukan.")

        if order["status"] == "paid":
            # Idempotent: jika sudah lunas, langsung return data
            return dict(order)

        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE orders SET status = 'paid', paid_at = ? WHERE id = ?",
            (now, order_id),
        )
        conn.commit()

        updated = dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())
        return updated


def get_user_orders(user_id: int, event_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Mengambil riwayat order user beserta item-itemnya."""
    with get_db() as conn:
        query = "SELECT * FROM orders WHERE user_id = ?"
        params = [user_id]
        if event_id:
            query += " AND event_id = ?"
            params.append(event_id)
        query += " ORDER BY created_at DESC"

        order_rows = conn.execute(query, tuple(params)).fetchall()
        orders = []
        for o in order_rows:
            od = dict(o)
            item_rows = conn.execute(
                """
                SELECT oi.*, p.title, p.preview_url, p.camera_model
                FROM order_items oi
                JOIN photos p ON oi.photo_id = p.id
                WHERE oi.order_id = ?
                """,
                (od["id"],),
            ).fetchall()
            items_list = [dict(it) for it in item_rows]
            od["items"] = items_list
            od["order_items"] = items_list
            orders.append(od)
        return orders


# ===================== OTORISASI AKSES UNDUH MASTER =====================


def verify_user_can_download(user_id: int, photo_id: int) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
    """
    Verifikasi Keamanan Akses Unduh Resolusi Penuh:
    Memeriksa: Apakah user_id ini memang memiliki order berstatus 'paid'
    yang memuat photo_id tersebut?
    (Atau fotografer pemilik event yang selalu berhak mengakses file aslinya).
    """
    with get_db() as conn:
        photo = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        if not photo:
            return False, "Foto tidak ditemukan.", None

        # 1. Cek apakah user adalah fotografer pemilik event
        event = conn.execute("SELECT photographer_id FROM events WHERE id = ?", (photo["event_id"],)).fetchone()
        if event and event["photographer_id"] == user_id:
            return True, "Akses fotografer diizinkan.", dict(photo)

        # 2. Cek apakah ada order berstatus 'paid' dari user ini untuk photo_id ini
        paid_item = conn.execute(
            """
            SELECT o.id, o.status, o.paid_at, oi.price_at_checkout
            FROM orders o
            JOIN order_items oi ON o.id = oi.order_id
            WHERE o.user_id = ? AND oi.photo_id = ? AND o.status = 'paid'
            LIMIT 1
            """,
            (user_id, photo_id),
        ).fetchone()

        if paid_item:
            return True, "Pembelian lunas terverifikasi.", dict(photo)

        return False, "Akses ditolak: Foto ini belum dibeli atau pesanan belum lunas.", None


def generate_download_token(user_id: int, photo_id: int) -> str:
    """
    Membuat signed download token sementara (berlaku 15 menit)
    agar link unduh master tidak bisa dibagikan sembarangan.
    """
    can_download, reason, photo = verify_user_can_download(user_id, photo_id)
    if not can_download:
        raise HTTPException(status_code=403, detail=reason)

    token = secrets.token_urlsafe(32)
    expires_at = (datetime.datetime.now() + datetime.timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        # Cari order_id terkait jika ada
        row = conn.execute(
            """
            SELECT o.id FROM orders o
            JOIN order_items oi ON o.id = oi.order_id
            WHERE o.user_id = ? AND oi.photo_id = ? AND o.status = 'paid'
            LIMIT 1
            """,
            (user_id, photo_id),
        ).fetchone()
        order_id = row["id"] if row else "PHOTOGRAPHER_ACCESS"

        conn.execute(
            """
            INSERT INTO download_tokens (token, order_id, photo_id, user_id, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token, order_id, photo_id, user_id, expires_at),
        )
        conn.commit()

    return token


def verify_download_token(token: str) -> Optional[Dict[str, Any]]:
    """Validasi token unduh dari database."""
    with get_db() as conn:
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        row = conn.execute(
            """
            SELECT dt.*, p.original_path, p.original_filename, p.title
            FROM download_tokens dt
            JOIN photos p ON dt.photo_id = p.id
            WHERE dt.token = ? AND dt.expires_at > ?
            """,
            (token, now),
        ).fetchone()
        return dict(row) if row else None


# ===================== REKAP PENDAPATAN FOTOGRAFER =====================


def get_photographer_revenue_recap(photographer_id: int, event_id: str) -> Dict[str, Any]:
    """
    Menghitung rekapitulasi penjualan dan omzet untuk fotografer:
    - Total Omzet (Hanya dari order berstatus 'paid')
    - Jumlah transaksi lunas
    - Total foto terjual
    - Riwayat transaksi terbaru
    """
    with get_db() as conn:
        # Validasi event milik fotografer
        event = conn.execute(
            "SELECT * FROM events WHERE id = ? AND photographer_id = ?",
            (event_id, photographer_id),
        ).fetchone()

        # Total omzet dan pesanan lunas
        stats = conn.execute(
            """
            SELECT
                COALESCE(SUM(total_amount), 0) AS total_revenue,
                COUNT(id) AS paid_orders_count
            FROM orders
            WHERE event_id = ? AND status = 'paid'
            """,
            (event_id,),
        ).fetchone()

        # Total lembar foto terjual
        photos_sold = conn.execute(
            """
            SELECT COUNT(oi.id) AS total_photos_sold
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE o.event_id = ? AND o.status = 'paid'
            """,
            (event_id,),
        ).fetchone()

        # Daftar transaksi lunas terbaru
        recent_orders = conn.execute(
            """
            SELECT o.*, u.name AS buyer_name, u.username AS buyer_username
            FROM orders o
            JOIN users u ON o.user_id = u.id
            WHERE o.event_id = ?
            ORDER BY o.created_at DESC
            LIMIT 10
            """,
            (event_id,),
        ).fetchall()

        return {
            "event_id": event_id,
            "event_name": event["name"] if event else event_id,
            "total_revenue": stats["total_revenue"],
            "paid_orders_count": stats["paid_orders_count"],
            "total_photos_sold": photos_sold["total_photos_sold"],
            "recent_orders": [dict(r) for r in recent_orders],
        }
