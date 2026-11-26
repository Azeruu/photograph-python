"""
Watcher Kamera DSLR (Folder Observer Standalone)
Memantau folder lokal (misal: hasil ekspor software tethering Canon EOS Utility, Nikon Camera Control, atau Sony Imaging Edge).
Setiap ada foto baru yang masuk, watcher akan langsung mengirimkannya ke server FastAPI
menggunakan pustaka standar Python (tanpa dependensi eksternal seperti watchdog / httpx).
"""

import os
import time
import json
import base64
import urllib.request
import urllib.error
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WATCH_FOLDER = BASE_DIR / "hasil_jepretan"
BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
EVENT_ID = os.environ.get("EVENT_ID", "event-demo")

# Pastikan folder pengawasan ada
WATCH_FOLDER.mkdir(parents=True, exist_ok=True)

VALID_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".svg", ".bmp"}


def send_photo_to_server(file_path: Path):
    """Membaca file foto dan mengirimkannya ke endpoint FastAPI via base64."""
    try:
        data_bytes = file_path.read_bytes()
        encoded = base64.b64encode(data_bytes).decode("ascii")

        payload = {
            "filename": file_path.name,
            "data": encoded,
        }

        req = urllib.request.Request(
            f"{BACKEND_URL}/api/photos/upload-base64/{EVENT_ID}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=10.0) as resp:
            if resp.status in (200, 201):
                print(f"✓ Berhasil dikirim ke server: {file_path.name}")
                # Hapus atau pindahkan file yang sudah terkirim agar tidak berulang
                file_path.unlink()
            else:
                print(f"⚠️ Gagal mengirim {file_path.name}: Status HTTP {resp.status}")
    except urllib.error.URLError as err:
        print(f"❌ Server tidak dapat dihubungi di {BACKEND_URL}: {err}")
    except Exception as err:
        print(f"❌ Error memproses {file_path.name}: {err}")


def run_watcher():
    print(f"==================================================")
    print(f"📷 DSLR FOLDER WATCHER AKTIF")
    print(f"📂 Folder Dipantau : {WATCH_FOLDER}")
    print(f"🌐 Backend Server  : {BACKEND_URL}")
    print(f"🎉 Event ID        : {EVENT_ID}")
    print(f"==================================================")
    print("Menunggu file foto baru dari kamera DSLR...")

    seen_files = set(WATCH_FOLDER.iterdir())

    try:
        while True:
            current_files = [
                f for f in WATCH_FOLDER.iterdir()
                if f.is_file() and f.suffix.lower() in VALID_EXTENSIONS
            ]

            for file_path in current_files:
                if file_path not in seen_files:
                    # Tunggu sekejap agar kamera selesai menulis file
                    time.sleep(0.5)
                    print(f"📸 Foto baru terdeteksi: {file_path.name}")
                    send_photo_to_server(file_path)
                    seen_files.add(file_path)

            time.sleep(1.0)
    except KeyboardInterrupt:
        print("\nWatcher dihentikan.")


if __name__ == "__main__":
    run_watcher()
