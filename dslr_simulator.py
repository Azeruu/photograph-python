"""
Simulasi Kamera DSLR Standalone (CLI Interface)
Meniru bodi kamera DSLR fisik yang terhubung via kabel USB Tethering.
Pengguna dapat menjepret foto manual (tekan ENTER), mengaktifkan mode interval otomatis,
mengubah setting eksposur, dan melihat respons live secara langsung di terminal.
"""

import sys
import time
import json
import urllib.request
import urllib.error
from pathlib import Path

BACKEND_URL = "http://127.0.0.1:8000"
EVENT_ID = "wedding-budi-ani"


def fetch_status():
    try:
        req = urllib.request.Request(f"{BACKEND_URL}/api/camera/status")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return None


def trigger_shutter():
    try:
        req = urllib.request.Request(
            f"{BACKEND_URL}/api/camera/trigger?event_id={EVENT_ID}&as_user=fotografer",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            photo = data.get("photo", {})
            camera = data.get("camera", {})
            print(f"\n[KLIK! 📸] Shutter dilepas!")
            print(f"  → File: {photo.get('original_filename', 'N/A')}")
            print(f"  → Judul: {photo.get('title', 'N/A')}")
            print(f"  → Info: {camera.get('camera_model')} | ISO {camera.get('iso')} | {camera.get('shutter_speed')} | {camera.get('aperture')}")
            print(f"  → Terkirim langsung ke web live gallery!\n")
            return True
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        print(f"\n❌ Gagal menjepret: {err_body}")
    except Exception as e:
        print(f"\n❌ Gagal terhubung ke server {BACKEND_URL}: {e}")
    return False


def toggle_connection():
    try:
        req = urllib.request.Request(
            f"{BACKEND_URL}/api/camera/connect?event_id={EVENT_ID}",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            state = "🟢 TERHUBUNG (USB Tethered)" if data.get("is_connected") else "🔴 TERPUTUS (USB Disconnected)"
            print(f"\nKabel USB Kamera: {state}\n")
    except Exception as e:
        print(f"\n❌ Error: {e}")


def toggle_auto():
    try:
        req = urllib.request.Request(
            f"{BACKEND_URL}/api/camera/toggle-auto?event_id={EVENT_ID}",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            state = "AKTIF (Menjepret tiap beberapa detik)" if data.get("is_auto_running") else "NONAKTIF"
            print(f"\nMode Intervalometer Auto-Shutter: {state}\n")
    except Exception as e:
        print(f"\n❌ Error: {e}")


def print_banner(status):
    if not status:
        print("\n=======================================================")
        print("⚠️  SERVER FASTAPI BELUM AKTIF ATAU TIDAK DAPAT DIAKSES")
        print(f"   Jalankan server terlebih dahulu:")
        print(f"   uvicorn main:app --reload")
        print("=======================================================\n")
        return

    conn_badge = "🟢 CONNECTED [USB 3.2 Tethered]" if status.get("is_connected") else "🔴 DISCONNECTED"
    auto_badge = "⚡ AUTO AKTIF" if status.get("is_auto_running") else "⏸️ MANUAL"

    print("\n=======================================================")
    print(f"📸 SIMULATOR KAMERA DSLR PROFESIONAL")
    print(f"   Model   : {status.get('camera_model')}")
    print(f"   Lensa   : {status.get('lens')}")
    print(f"   Status  : {conn_badge} | Baterai: 🔋 {status.get('battery_pct')}%")
    print(f"   Setting : ISO {status.get('iso')} | {status.get('shutter_speed')} | {status.get('aperture')}")
    print(f"   Shutter : #{status.get('shutter_count')} jepretan")
    print(f"   Mode    : {auto_badge}")
    print(f"   Target  : {BACKEND_URL} (Event: {EVENT_ID})")
    print("=======================================================")
    print("Perintah:")
    print("  [ENTER]      : Jepret Shutter Kamera (Take Photo)")
    print("  [a] + ENTER  : Toggle Auto-Shutter Intervalometer")
    print("  [c] + ENTER  : Pasang / Cabut Kabel USB Kamera")
    print("  [r] + ENTER  : Refresh Status Kamera")
    print("  [q] + ENTER  : Keluar")
    print("-------------------------------------------------------")


def main():
    while True:
        status = fetch_status()
        print_banner(status)
        try:
            cmd = input("DSLR-CLI >> ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            print("\nKeluar dari simulator.")
            break

        if cmd == "":
            trigger_shutter()
        elif cmd == "a":
            toggle_auto()
        elif cmd == "c":
            toggle_connection()
        elif cmd == "r":
            continue
        elif cmd == "q":
            print("Keluar dari simulator kamera.")
            break
        else:
            print(f"Perintah '{cmd}' tidak dikenali. Tekan ENTER untuk jepret.")


if __name__ == "__main__":
    main()
