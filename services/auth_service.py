import os
import sqlite3
from typing import Optional, Dict, Any, List
from fastapi import Request, HTTPException
from dotenv import load_dotenv

from camera_service import BASE_DIR

load_dotenv(BASE_DIR / ".env")

DB_PATH = BASE_DIR / "photo_live.db"

CLERK_PUBLISHABLE_KEY = os.environ.get("CLERK_PUBLISHABLE_KEY", "").strip()
CLERK_SECRET_KEY = os.environ.get("CLERK_SECRET_KEY", "").strip()
PHOTOGRAPHER_EMAILS_RAW = os.environ.get("PHOTOGRAPHER_EMAILS", "")
PHOTOGRAPHER_EMAILS = [e.strip().lower() for e in PHOTOGRAPHER_EMAILS_RAW.split(",") if e.strip()]


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_clerk_config() -> Dict[str, Any]:
    """Mengembalikan konfigurasi Clerk untuk disematkan di frontend."""
    is_live = bool(CLERK_PUBLISHABLE_KEY and not CLERK_PUBLISHABLE_KEY.startswith("pk_test_placeholder"))
    return {
        "publishable_key": CLERK_PUBLISHABLE_KEY,
        "is_configured": is_live,
        "photographer_emails": PHOTOGRAPHER_EMAILS,
    }


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    if not email:
        return None
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),)).fetchone()
        return dict(row) if row else None


def get_user_by_clerk_id(clerk_id: str) -> Optional[Dict[str, Any]]:
    if not clerk_id:
        return None
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE clerk_id = ?", (clerk_id.strip(),)).fetchone()
        return dict(row) if row else None


def list_users() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("SELECT id, username, name, email, role FROM users ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def get_photographers_list() -> List[Dict[str, Any]]:
    """Mengambil daftar fotografer beserta event yang sedang mereka kelola."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.name, u.username, u.email, u.role,
                   e.id AS event_id, e.name AS event_name, e.description AS event_description,
                   (SELECT COUNT(*) FROM photos WHERE event_id = e.id) AS photo_count
            FROM users u
            LEFT JOIN events e ON u.id = e.photographer_id
            WHERE u.role = 'photographer'
            ORDER BY u.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def sync_clerk_user(
    clerk_id: str,
    email: Optional[str] = None,
    name: Optional[str] = None,
    intended_role: str = "buyer",
) -> Dict[str, Any]:
    """
    Sinkronisasi akun Clerk (Google Login / Email) ke database lokal SQLite:
    - Jika email terdaftar dalam PHOTOGRAPHER_EMAILS (.env), otomatis mendapat role 'photographer'.
    - Jika intended_role saat pendaftaran adalah 'photographer', diset sebagai 'photographer'.
    - Pengunjung umum/pembeli yang login via Google otomatis diset sebagai 'buyer'.
    """
    clean_email = (email or "").strip().lower()
    clean_name = (name or "Pengguna Baru").strip()

    # Tentukan role
    if clean_email and clean_email in PHOTOGRAPHER_EMAILS:
        role = "photographer"
    elif intended_role == "photographer":
        role = "photographer"
    else:
        role = "buyer"

    with get_db() as conn:
        # Cek apakah sudah ada berdasarkan clerk_id
        user = None
        if clerk_id:
            row = conn.execute("SELECT * FROM users WHERE clerk_id = ?", (clerk_id,)).fetchone()
            if row:
                user = dict(row)

        # Cek berdasarkan email jika belum ketemu
        if not user and clean_email:
            row = conn.execute("SELECT * FROM users WHERE LOWER(email) = ?", (clean_email,)).fetchone()
            if row:
                user = dict(row)

        cur = conn.cursor()
        if user:
            # Update data user yang ada
            cur.execute(
                """
                UPDATE users
                SET name = COALESCE(?, name),
                    email = COALESCE(?, email),
                    clerk_id = COALESCE(?, clerk_id),
                    role = CASE WHEN role = 'photographer' THEN 'photographer' ELSE ? END
                WHERE id = ?
                """,
                (clean_name, clean_email, clerk_id, role, user["id"]),
            )
            conn.commit()
            return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())
        else:
            # Buat user baru
            base_username = clean_email.split("@")[0] if clean_email else f"user_{clerk_id[-6:]}"
            username = base_username
            # Cegah collision username
            counter = 1
            while conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
                username = f"{base_username}_{counter}"
                counter += 1

            cur.execute(
                """
                INSERT INTO users (username, name, email, clerk_id, role, password_hash)
                VALUES (?, ?, ?, ?, ?, 'CLERK_OAUTH')
                """,
                (username, clean_name, clean_email, clerk_id, role),
            )
            user_id = cur.lastrowid

            # Jika role adalah photographer, buatkan default event jika belum punya
            if role == "photographer":
                event_slug = f"event-{username}"
                conn.execute(
                    "INSERT OR IGNORE INTO events (id, photographer_id, name, description) VALUES (?, ?, ?, ?)",
                    (event_slug, user_id, f"Galeri Resmi {clean_name}", "Dokumentasi Acara & Live Photography"),
                )

            conn.commit()
            return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def get_current_user(request: Request) -> Dict[str, Any]:
    """
    Mengambil user aktif dari cookie 'fotoweb_user_id' atau query param 'as_user'.
    Default: 'ani_buyer' (pembeli/tamu) untuk pengunjung umum, atau 'fotografer' untuk admin.
    """
    user_id_param = request.query_params.get("as_user")
    cookie_user_id = request.cookies.get("fotoweb_user_id")

    target_id = None
    if user_id_param:
        try:
            target_id = int(user_id_param)
        except ValueError:
            user = get_user_by_username(user_id_param)
            if user:
                return user
    elif cookie_user_id:
        try:
            target_id = int(cookie_user_id)
        except ValueError:
            pass

    if target_id:
        user = get_user_by_id(target_id)
        if user:
            return user

    # Fallback default: ani_buyer (id: 2)
    default_user = get_user_by_id(2)
    if default_user:
        return default_user

    return {
        "id": 2,
        "username": "ani_buyer",
        "name": "Ani Yudhoyono (Tamu 01)",
        "role": "buyer",
    }


def require_role(user: Dict[str, Any], allowed_roles: List[str]) -> None:
    if user.get("role") not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail=f"Akses ditolak. Fitur ini hanya untuk role: {', '.join(allowed_roles)} (Role Anda: {user.get('role')})",
        )
