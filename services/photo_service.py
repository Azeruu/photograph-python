import os
import shutil
import sqlite3
import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
from fastapi import HTTPException

from camera_service import BASE_DIR, dslr_camera

DB_PATH = BASE_DIR / "photo_live.db"
PREVIEWS_DIR = BASE_DIR / "static" / "previews"
MASTERS_DIR = BASE_DIR / "storage" / "masters"

PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
MASTERS_DIR.mkdir(parents=True, exist_ok=True)


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def list_event_photos(event_id: str, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Mengambil daftar foto live untuk sebuah event,
    diperkaya dengan status personal user (is_in_cart, is_purchased, can_download).
    Sehingga pilihan/keranjang tiap pengunjung terisolasi sempurna.
    """
    with get_db() as conn:
        photos = conn.execute(
            "SELECT * FROM photos WHERE event_id = ? ORDER BY id DESC",
            (event_id,),
        ).fetchall()

        # Ambil set photo_id di keranjang user jika user_id diberikan
        cart_photo_ids = set()
        purchased_photo_ids = set()
        is_photographer = False

        if user_id:
            # Cek apakah user adalah fotografer event ini
            event = conn.execute("SELECT photographer_id FROM events WHERE id = ?", (event_id,)).fetchone()
            if event and event["photographer_id"] == user_id:
                is_photographer = True

            # Ambil foto di keranjang user
            cart_rows = conn.execute(
                "SELECT photo_id FROM cart_items WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            cart_photo_ids = {r["photo_id"] for r in cart_rows}

            # Ambil foto yang sudah dibayar (order berstatus 'paid') oleh user
            paid_rows = conn.execute(
                """
                SELECT oi.photo_id
                FROM order_items oi
                JOIN orders o ON oi.order_id = o.id
                WHERE o.user_id = ? AND o.status = 'paid' AND o.event_id = ?
                """,
                (user_id, event_id),
            ).fetchall()
            purchased_photo_ids = {r["photo_id"] for r in paid_rows}

        result = []
        for p in photos:
            pdict = dict(p)
            pid = pdict["id"]
            pdict["is_in_cart"] = pid in cart_photo_ids
            pdict["is_purchased"] = pid in purchased_photo_ids
            pdict["can_download"] = is_photographer or (pid in purchased_photo_ids)
            result.append(pdict)

        return result


def get_photo_by_id(photo_id: int) -> Optional[Dict[str, Any]]:
    """Mengambil satu data foto berdasarkan id."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        return dict(row) if row else None


def update_photo_price(photo_id: int, photographer_id: int, new_price: int) -> Dict[str, Any]:
    """
    Mengubah harga jual foto (Hanya fotografer pemilik event yang diizinkan).
    Perubahan harga di sini TIDAK AKAN mengubah pesanan lama yang sudah checkout.
    """
    with get_db() as conn:
        photo = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        if not photo:
            raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")

        event = conn.execute("SELECT * FROM events WHERE id = ?", (photo["event_id"],)).fetchone()
        if not event or event["photographer_id"] != photographer_id:
            raise HTTPException(status_code=403, detail="Hanya fotografer pemilik event yang boleh mengubah harga foto.")

        conn.execute("UPDATE photos SET price = ? WHERE id = ?", (new_price, photo_id))
        conn.commit()

        updated = dict(conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone())
        return updated


def ingest_captured_photo(
    source_file_path: Path,
    event_id: str,
    price: int = 25000,
) -> Dict[str, Any]:
    """
    Memproses foto jepretan kamera DSLR menjadi 2 versi:
    1. Master File Asli (Resolusi Penuh, Bersih) -> Disimpan di storage privat: `storage/masters/`
    2. Preview File (Web Watermarked) -> Disimpan di folder publik: `static/previews/`
    """
    source_file = Path(source_file_path)
    if not source_file.exists():
        raise FileNotFoundError(f"File sumber tidak ditemukan: {source_file}")

    timestamp_prefix = int(datetime.datetime.now().timestamp() * 1000)
    event_master_dir = MASTERS_DIR / event_id
    event_preview_dir = PREVIEWS_DIR / event_id

    event_master_dir.mkdir(parents=True, exist_ok=True)
    event_preview_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{timestamp_prefix}_{source_file.name}"
    master_path = event_master_dir / filename
    preview_path = event_preview_dir / filename

    # 1. Simpan Master File Privat (Resolusi Asli Tanpa Watermark)
    shutil.copy2(str(source_file), str(master_path))

    # 2. Buat Preview Watermarked (Publik)
    if source_file.suffix.lower() == ".svg":
        raw_svg = source_file.read_text(encoding="utf-8")
        # Sematkan watermark visual diagonal besar
        watermark_layer = """
  <!-- Watermark Diagonal Preview Galeri Publik -->
  <g opacity="0.32" transform="rotate(-28 600 400)">
    <rect x="-200" y="340" width="1600" height="110" fill="#000000" opacity="0.75" />
    <text x="600" y="415" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" font-weight="900" font-size="44" fill="#ffffff" text-anchor="middle" letter-spacing="10">
      PREVIEW WATERMARK • BELUM LUNAS
    </text>
  </g>
</svg>"""
        watermarked_svg = raw_svg.replace("</svg>", watermark_layer)
        preview_path.write_text(watermarked_svg, encoding="utf-8")
    else:
        # Untuk format raster (JPG/PNG asli dari kamera), salin ke preview
        shutil.copy2(str(source_file), str(preview_path))

    # Hapus file mentah dari folder incoming
    try:
        source_file.unlink()
    except Exception:
        pass

    preview_url = f"/static/previews/{event_id}/{filename}"
    clean_stem = source_file.stem.replace("_", " ").upper()
    title = f"Foto Live {clean_stem}"

    with get_db() as conn:
        # Pastikan event terdaftar
        conn.execute(
            "INSERT OR IGNORE INTO events (id, photographer_id, name) VALUES (?, 1, ?)",
            (event_id, f"Live Event {event_id}"),
        )

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO photos (
                event_id, title, preview_url, original_path, price,
                camera_model, lens, iso, shutter_speed, aperture,
                original_filename
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                title,
                preview_url,
                str(master_path),
                price,
                dslr_camera.camera_model,
                dslr_camera.lens,
                dslr_camera.iso,
                dslr_camera.shutter_speed,
                dslr_camera.aperture,
                source_file.name,
            ),
        )
        photo_id = cur.lastrowid
        conn.commit()

        row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        return dict(row)
