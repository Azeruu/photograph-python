import asyncio
import json
import os
import sqlite3
import base64
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Optional, Any

from fastapi import (
    FastAPI,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    HTTPException,
    Query,
)
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from camera_service import (
    BASE_DIR,
    dslr_camera,
    INCOMING_DIR,
    UPLOADS_DIR,
    AVAILABLE_MODELS,
    SCENE_PRESETS,
)
from services import auth_service, order_service, photo_service

DB_PATH = BASE_DIR / "photo_live.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"
PREVIEWS_DIR = BASE_DIR / "static" / "previews"
MASTERS_DIR = BASE_DIR / "storage" / "masters"

# Setup folder
INCOMING_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
MASTERS_DIR.mkdir(parents=True, exist_ok=True)
(BASE_DIR / "static").mkdir(parents=True, exist_ok=True)


def init_db() -> None:
    """Inisialisasi dan migrasi skema database SQLite."""
    with auth_service.get_db() as conn:
        if SCHEMA_PATH.exists():
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        cur = conn.cursor()
        # Migrasi kolom tambahan pada events jika ada database lama
        cur.execute("PRAGMA table_info(events)")
        event_cols = [r["name"] for r in cur.fetchall()]
        if "photographer_id" not in event_cols:
            cur.execute("ALTER TABLE events ADD COLUMN photographer_id INTEGER DEFAULT 1")
        if "description" not in event_cols:
            cur.execute("ALTER TABLE events ADD COLUMN description TEXT DEFAULT ''")

        # Migrasi kolom tambahan pada photos
        cur.execute("PRAGMA table_info(photos)")
        photo_cols = [r["name"] for r in cur.fetchall()]
        if "original_path" not in photo_cols:
            cur.execute("ALTER TABLE photos ADD COLUMN original_path TEXT DEFAULT ''")

        conn.commit()


class ConnectionManager:
    """Manajer WebSocket untuk siaran foto langsung (Live Broadcast)"""

    def __init__(self) -> None:
        self.rooms: Dict[str, List[WebSocket]] = {}

    async def connect(self, event_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self.rooms.setdefault(event_id, []).append(websocket)

    def disconnect(self, event_id: str, websocket: WebSocket) -> None:
        if event_id in self.rooms and websocket in self.rooms[event_id]:
            self.rooms[event_id].remove(websocket)

    async def broadcast(self, event_id: str, message: dict) -> None:
        if event_id not in self.rooms:
            return
        dead_sockets = []
        for ws in self.rooms[event_id]:
            try:
                await ws.send_json(message)
            except Exception:
                dead_sockets.append(ws)

        for ws in dead_sockets:
            self.disconnect(event_id, ws)


manager = ConnectionManager()


# Background Worker: Memantau folder tethering `camera_incoming`
async def incoming_watcher_task():
    """
    Memantau folder `camera_incoming/` secara real-time.
    Bila kamera DSLR menjepret atau fotografer menyalin foto langsung dari memori kamera,
    file diproses menjadi 2 versi (Master privat + Preview watermarked) dan disiarkan live.
    """
    valid_exts = {".jpg", ".jpeg", ".png", ".webp", ".svg", ".bmp"}
    while True:
        try:
            if INCOMING_DIR.exists():
                files = [
                    f
                    for f in INCOMING_DIR.iterdir()
                    if f.is_file() and f.suffix.lower() in valid_exts
                ]
                for file_path in files:
                    await asyncio.sleep(0.3)
                    if not file_path.exists():
                        continue

                    event_id = "wedding-budi-ani"
                    photo = photo_service.ingest_captured_photo(file_path, event_id)

                    # Siarkan ke semua tamu/layar live
                    await manager.broadcast(
                        event_id,
                        {
                            "type": "NEW_PHOTO",
                            "photo": photo,
                            "camera": dslr_camera.get_status(),
                        },
                    )
        except asyncio.CancelledError:
            break
        except Exception as err:
            print(f"[Watcher Error] {err}")
        await asyncio.sleep(0.6)


# Background Worker: Intervalometer Otomatis DSLR
async def auto_intervalometer_task():
    while True:
        try:
            if dslr_camera.is_connected and dslr_camera.is_auto_running:
                event_id = "wedding-budi-ani"
                file_path = dslr_camera.capture_to_incoming(event_id)
        except asyncio.CancelledError:
            break
        except Exception as err:
            print(f"[Intervalometer Error] {err}")

        interval = max(2, dslr_camera.auto_interval_seconds)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    watcher_worker = asyncio.create_task(incoming_watcher_task())
    interval_worker = asyncio.create_task(auto_intervalometer_task())
    yield
    watcher_worker.cancel()
    interval_worker.cancel()
    try:
        await watcher_worker
        await interval_worker
    except asyncio.CancelledError:
        pass


app = FastAPI(title="FotoWeb Live DSLR Studio & Marketplace", lifespan=lifespan)

# Mount folder static (Preview watermarked publik ada di /static/previews/)
# Catatan: Folder storage/masters/ TIDAK dimount agar master asli tetap privat!
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# ===================== WEB PAGES =====================


@app.get("/", response_class=HTMLResponse)
def landing_page(request: Request):
    """Halaman Landing Page Utama (Sederhana, Nyaman Dipandang, Vercel-Style)."""
    current_user = auth_service.get_current_user(request)
    photographers = auth_service.get_photographers_list()
    clerk_config = auth_service.get_clerk_config()

    return templates.TemplateResponse(
        "landing.html",
        {
            "request": request,
            "current_user": current_user,
            "photographers": photographers,
            "clerk_config": clerk_config,
        },
    )


@app.get("/gallery", response_class=HTMLResponse)
def gallery_page(request: Request, event_id: str = "wedding-budi-ani"):
    """Halaman Live Gallery & Studio DSLR (Marketplace Foto)."""
    current_user = auth_service.get_current_user(request)
    all_users = auth_service.list_users()

    with auth_service.get_db() as conn:
        event = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not event:
            conn.execute(
                "INSERT OR IGNORE INTO events (id, photographer_id, name) VALUES (?, 1, ?)",
                (event_id, f"Event {event_id}"),
            )
            conn.commit()
            event = {"id": event_id, "name": f"Event {event_id}", "photographer_id": 1}

    # Ambil foto dengan status terisolasi untuk user aktif saat ini
    photos = photo_service.list_event_photos(event_id, user_id=current_user["id"])

    # Ambil keranjang & riwayat pesanan milik user aktif
    cart = order_service.get_user_cart(current_user["id"], event_id)
    orders = order_service.get_user_orders(current_user["id"], event_id)

    # Jika fotografer yang login, ambil rekap omzet & penjualan event
    revenue_recap = None
    if current_user["role"] == "photographer":
        revenue_recap = order_service.get_photographer_revenue_recap(current_user["id"], event_id)

    response = templates.TemplateResponse(
        "gallery.html",
        {
            "request": request,
            "event": dict(event),
            "photos": photos,
            "cart": cart,
            "orders": orders,
            "current_user": current_user,
            "all_users": all_users,
            "revenue_recap": revenue_recap,
            "camera": dslr_camera.get_status(),
            "available_models": AVAILABLE_MODELS,
            "scene_presets": SCENE_PRESETS,
        },
    )
    # Pastikan cookie tersimpan di browser agar perpindahan user selalu konsisten
    response.set_cookie(
        key="fotoweb_user_id",
        value=str(current_user["id"]),
        max_age=86400 * 7,
        path="/",
        samesite="lax",
    )
    return response


# ===================== AUTH & USER SWITCHING & CLERK =====================


@app.post("/api/auth/clerk-sync")
async def clerk_sync(request: Request):
    """
    Endpoint sinkronisasi data login Clerk ke database lokal SQLite.
    Menerima data user Clerk (ID, Email, Nama) dan mengarahkan ke dashboard
    yang sesuai (Fotografer vs Pembeli).
    """
    body = await request.json()
    clerk_id = body.get("clerk_id", "")
    email = body.get("email", "")
    name = body.get("name", "")
    intended_role = body.get("intended_role", "buyer")

    user = auth_service.sync_clerk_user(
        clerk_id=clerk_id,
        email=email,
        name=name,
        intended_role=intended_role,
    )

    # Tentukan redirect URL sesuai peran
    if user["role"] == "photographer":
        target_url = "/gallery?event_id=wedding-budi-ani&as_user=fotografer"
    else:
        target_url = f"/gallery?event_id=wedding-budi-ani&as_user={user['id']}"

    resp = JSONResponse({
        "status": "SUCCESS",
        "user": user,
        "redirect_url": target_url,
    })
    resp.set_cookie(
        key="fotoweb_user_id",
        value=str(user["id"]),
        max_age=86400 * 7,
        path="/",
        samesite="lax",
    )
    return resp


@app.get("/api/auth/clerk-callback")
def clerk_callback(request: Request, role: str = "buyer"):
    """
    Halaman jembatan saat Clerk menyelesaikan redirect OAuth Google.
    Membaca data user Clerk via JavaScript dan meneruskannya ke clerk-sync.
    """
    clerk_config = auth_service.get_clerk_config()
    html_content = f"""
    <!doctype html>
    <html>
      <head>
        <meta charset="utf-8">
        <title>Menghubungkan Akun...</title>
        <script async crossorigin="anonymous" data-clerk-publishable-key="{clerk_config['publishable_key']}" src="https://cdn.jsdelivr.net/npm/@clerk/clerk-js@latest/dist/clerk.browser.js"></script>
        <style>
          body {{ background:#07101C; color:#F8FAFC; font-family:sans-serif; display:flex; align-items:center; justify-content:center; height:100vh; margin:0; }}
        </style>
      </head>
      <body>
        <div style="text-align:center;">
          <div style="font-size:32px; margin-bottom:12px;">📸</div>
          <h2>Menghubungkan Akun Clerk Anda...</h2>
          <p style="color:#9DA9B9; font-size:14px;">Mohon tunggu sejenak, mengarahkan ke dashboard...</p>
        </div>
        <script>
          window.addEventListener("load", async () => {{
            if (window.Clerk) {{
              await window.Clerk.load();
              if (window.Clerk.user) {{
                const user = window.Clerk.user;
                const email = user.primaryEmailAddress ? user.primaryEmailAddress.emailAddress : "";
                const name = user.fullName || user.firstName || email.split("@")[0];
                const res = await fetch("/api/auth/clerk-sync", {{
                  method: "POST",
                  headers: {{ "Content-Type": "application/json" }},
                  body: JSON.stringify({{
                    clerk_id: user.id,
                    email: email,
                    name: name,
                    intended_role: "{role}",
                  }})
                }});
                const data = await res.json();
                window.location.href = data.redirect_url || "/gallery";
                return;
              }}
            }}
            window.location.href = "/gallery";
          }});
        </script>
      </body>
    </html>
    """
    return HTMLResponse(html_content)


@app.post("/api/auth/switch-user/{user_id}")
def switch_user(user_id: int):
    """
    Memungkinkan tester/pengguna beralih role secara instan
    antara Fotografer (Budi) dan Pembeli (Ani / Citra).
    """
    user = auth_service.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan")

    resp = JSONResponse({"status": "SUCCESS", "user": user})
    resp.set_cookie(
        key="fotoweb_user_id",
        value=str(user["id"]),
        max_age=86400 * 7,
        path="/",
        samesite="lax",
    )
    return resp


@app.get("/switch-user/{user_id}")
def switch_user_redirect(user_id: int, event_id: str = "wedding-budi-ani"):
    """
    Endpoint navigasi langsung (HTTP 303 Redirect) untuk beralih user.
    Menetapkan cookie dan mengarahkan kembali ke halaman galeri.
    """
    user = auth_service.get_user_by_id(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan")

    resp = RedirectResponse(
        url=f"/gallery?event_id={event_id}&as_user={user['id']}", status_code=303
    )
    resp.set_cookie(
        key="fotoweb_user_id",
        value=str(user["id"]),
        max_age=86400 * 7,
        path="/",
        samesite="lax",
    )
    return resp


@app.get("/api/auth/me")
def get_me(request: Request):
    return JSONResponse(auth_service.get_current_user(request))


# ===================== CART APIS (PEMBELI) =====================


@app.get("/api/cart")
def view_cart(request: Request, event_id: str = "wedding-budi-ani"):
    user = auth_service.get_current_user(request)
    cart = order_service.get_user_cart(user["id"], event_id)
    return JSONResponse(cart)


@app.post("/api/cart/add/{photo_id}")
def add_to_cart_api(photo_id: int, request: Request):
    user = auth_service.get_current_user(request)
    order_service.add_to_cart(user["id"], photo_id)
    return JSONResponse({"status": "ADDED", "photo_id": photo_id, "user_id": user["id"]})


@app.post("/api/cart/remove/{photo_id}")
def remove_from_cart_api(photo_id: int, request: Request):
    user = auth_service.get_current_user(request)
    order_service.remove_from_cart(user["id"], photo_id)
    return JSONResponse({"status": "REMOVED", "photo_id": photo_id, "user_id": user["id"]})


# ===================== ORDER & PAYMENT CONFIRMATION APIS =====================


@app.post("/api/orders/checkout")
def checkout_order(request: Request, event_id: str = "wedding-budi-ani"):
    """
    Membuat order baru dari keranjang belanja user.
    Harga foto dikunci ke 'price_at_checkout' dan status awal adalah 'pending'.
    """
    user = auth_service.get_current_user(request)
    order = order_service.create_order_from_cart(user["id"], event_id, payment_method="QRIS")
    return JSONResponse({"status": "CREATED", "order": order})


@app.post("/api/orders/{order_id}/pay-simulation")
async def pay_simulation(order_id: str, request: Request):
    """
    Simulasi Verifikasi Pembayaran Sisi Server (Server-Side Payment / Webhook):
    Status 'paid' diperbarui lewat logika server terpercaya, bukan dari flag client.
    Setelah lunas, server menyiarkan event agar download foto master terbuka.
    """
    updated_order = order_service.mark_order_paid(order_id)
    event_id = updated_order["event_id"]

    # Siarkan pembaruan order lunas ke client via WebSocket
    await manager.broadcast(
        event_id,
        {
            "type": "ORDER_PAID",
            "order": updated_order,
            "user_id": updated_order["user_id"],
        },
    )

    return JSONResponse({"status": "PAID", "order": updated_order})


# ===================== SECURE DOWNLOAD (MASTER RESOLUSI PENUH) =====================


@app.get("/api/photos/{photo_id}/download")
def download_master_photo(photo_id: int, request: Request):
    """
    Akses Unduh File Master Resolusi Tinggi (Tanpa Watermark):
    Sistem memeriksa otorisasi:
    1. Apakah user adalah fotografer pemilik event? (Boleh)
    2. Atau apakah user memiliki order berstatus 'paid' untuk foto ini? (Boleh)
    Bila belum lunas, akses ditolak mutlak (HTTP 403 Forbidden).
    """
    user = auth_service.get_current_user(request)
    can_download, reason, photo = order_service.verify_user_can_download(user["id"], photo_id)

    if not can_download:
        raise HTTPException(status_code=403, detail=reason)

    original_path_str = photo.get("original_path")
    if not original_path_str or not Path(original_path_str).exists():
        raise HTTPException(status_code=404, detail="File master asli tidak ditemukan di storage privat.")

    master_file = Path(original_path_str)
    media_type = "image/svg+xml" if master_file.suffix == ".svg" else "image/jpeg"

    # Streaming file privat langsung ke pembeli
    return FileResponse(
        path=master_file,
        filename=f"MASTER_{photo['id']}_{master_file.name}",
        media_type=media_type,
    )


# ===================== FOTOGRAFER APIS =====================


@app.get("/api/photographer/recap")
def get_revenue_recap(request: Request, event_id: str = "wedding-budi-ani"):
    user = auth_service.get_current_user(request)
    auth_service.require_role(user, ["photographer"])
    recap = order_service.get_photographer_revenue_recap(user["id"], event_id)
    return JSONResponse(recap)


@app.post("/api/photos/{photo_id}/set-price")
def set_photo_price(photo_id: int, request: Request, price: int = Query(...)):
    user = auth_service.get_current_user(request)
    auth_service.require_role(user, ["photographer"])
    updated = photo_service.update_photo_price(photo_id, user["id"], price)
    return JSONResponse(updated)


# ===================== DSLR CAMERA APIS =====================


@app.get("/api/camera/status")
def get_camera_status():
    return JSONResponse(dslr_camera.get_status())


@app.post("/api/camera/connect")
async def toggle_camera_connection(event_id: str = "wedding-budi-ani"):
    connected = dslr_camera.toggle_connection()
    status = dslr_camera.get_status()
    await manager.broadcast(event_id, {"type": "CAMERA_STATUS", "status": status})
    return JSONResponse(status)


@app.post("/api/camera/trigger")
async def trigger_camera_shutter(request: Request, event_id: str = "wedding-budi-ani"):
    """Menjepret foto baru dari kamera DSLR (hanya untuk Fotografer)."""
    user = auth_service.get_current_user(request)
    auth_service.require_role(user, ["photographer"])

    if not dslr_camera.is_connected:
        return JSONResponse(
            {"error": "Kamera DSLR offline. Hubungkan USB terlebih dahulu."},
            status_code=400,
        )

    file_path = dslr_camera.capture_to_incoming(event_id)
    photo = photo_service.ingest_captured_photo(file_path, event_id)
    camera_status = dslr_camera.get_status()

    await manager.broadcast(
        event_id,
        {
            "type": "NEW_PHOTO",
            "photo": photo,
            "camera": camera_status,
        },
    )

    return JSONResponse({"status": "SUCCESS", "photo": photo, "camera": camera_status})


@app.post("/api/camera/toggle-auto")
async def toggle_auto_shutter(request: Request, event_id: str = "wedding-budi-ani"):
    user = auth_service.get_current_user(request)
    auth_service.require_role(user, ["photographer"])

    try:
        dslr_camera.toggle_auto()
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)

    status = dslr_camera.get_status()
    await manager.broadcast(event_id, {"type": "CAMERA_STATUS", "status": status})
    return JSONResponse(status)


@app.post("/api/camera/settings")
async def update_camera_settings(request: Request, event_id: str = "wedding-budi-ani"):
    user = auth_service.get_current_user(request)
    auth_service.require_role(user, ["photographer"])

    body = await request.json()
    status = dslr_camera.set_settings(
        camera_model=body.get("camera_model"),
        lens=body.get("lens"),
        iso=body.get("iso"),
        shutter_speed=body.get("shutter_speed"),
        aperture=body.get("aperture"),
        auto_interval_seconds=body.get("auto_interval_seconds"),
    )
    await manager.broadcast(event_id, {"type": "CAMERA_STATUS", "status": status})
    return JSONResponse(status)


@app.post("/api/photos/upload-base64/{event_id}")
async def upload_photo_base64(event_id: str, request: Request):
    data = await request.json()
    filename = data.get("filename", "camera_drop.jpg")
    base64_data = data.get("data", "")

    if "," in base64_data:
        base64_data = base64_data.split(",", 1)[1]

    file_bytes = base64.b64decode(base64_data)
    save_path = INCOMING_DIR / filename
    save_path.write_bytes(file_bytes)

    photo = photo_service.ingest_captured_photo(save_path, event_id)

    await manager.broadcast(
        event_id,
        {
            "type": "NEW_PHOTO",
            "photo": photo,
            "camera": dslr_camera.get_status(),
        },
    )
    return JSONResponse(photo, status_code=201)


# ===================== WEBSOCKET =====================


@app.websocket("/ws/{event_id}")
async def websocket_endpoint(websocket: WebSocket, event_id: str):
    await manager.connect(event_id, websocket)
    try:
        await websocket.send_json(
            {"type": "CAMERA_STATUS", "status": dslr_camera.get_status()}
        )
    except Exception:
        pass

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(event_id, websocket)
