import os
import random
import datetime
import shutil
import sqlite3
from pathlib import Path
from typing import Dict, Any, Optional

BASE_DIR = Path(__file__).resolve().parent
INCOMING_DIR = BASE_DIR / "camera_incoming"
UPLOADS_DIR = BASE_DIR / "static" / "uploads"

# Pastikan folder penting selalu ada
INCOMING_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Scene presets untuk simulasi foto wedding & live event
SCENE_PRESETS = [
    {
        "title": "Akad Nikah - Janji Suci",
        "bg_start": "#1c1917",
        "bg_mid": "#451a03",
        "bg_end": "#78350f",
        "accent": "#f59e0b",
        "theme": "Wedding Ceremony",
        "description": "Momen sakral pengucapan ijab kabul dengan pencahayaan hangat dan khidmat.",
        "icon": "💍",
    },
    {
        "title": "Tukar Cincin - Macro Detail",
        "bg_start": "#0f172a",
        "bg_mid": "#1e1b4b",
        "bg_end": "#312e81",
        "accent": "#38bdf8",
        "theme": "Jewelry & Ring Shot",
        "description": "Detail cincin pernikahan bertabur kilau berlian di atas bantalan beludru.",
        "icon": "💎",
    },
    {
        "title": "Lempar Buket Bunga Bahagia",
        "bg_start": "#2e1065",
        "bg_mid": "#701a75",
        "bg_end": "#9d174d",
        "accent": "#ec4899",
        "theme": "Celebration & Fun",
        "description": "Buket mawar merah muda melayang di udara diiringi tawa ceria para sahabat.",
        "icon": "💐",
    },
    {
        "title": "Sesi Resepsi & Grand Ballroom",
        "bg_start": "#18181b",
        "bg_mid": "#27272a",
        "bg_end": "#3f3f46",
        "accent": "#eab308",
        "theme": "Ballroom Atmosphere",
        "description": "Lampu gantung kristal megah memantulkan cahaya keemasan di panggung pelaminan.",
        "icon": "👑",
    },
    {
        "title": "Candid Senyum Mempelai",
        "bg_start": "#042f2e",
        "bg_mid": "#115e59",
        "bg_end": "#0d9488",
        "accent": "#2dd4bf",
        "theme": "Romantic Portrait",
        "description": "Tatapan penuh cinta dan senyuman tulus mempelai pria kepada pasangannya.",
        "icon": "✨",
    },
    {
        "title": "Sunset Romantic Silhouette",
        "bg_start": "#0f172a",
        "bg_mid": "#831843",
        "bg_end": "#ea580c",
        "accent": "#fde047",
        "theme": "Golden Hour Outdoor",
        "description": "Siluet kedua mempelai berlatar lembayung senja golden hour yang dramatis.",
        "icon": "🌅",
    },
    {
        "title": "Foto Keluarga Besar di Pelaminan",
        "bg_start": "#1e293b",
        "bg_mid": "#334155",
        "bg_end": "#475569",
        "accent": "#cbd5e1",
        "theme": "Formal Group Shot",
        "description": "Komposisi keluarga besar dengan senyum kehangatan dan busana seragam adat.",
        "icon": "👨‍👩‍👧‍👦",
    },
    {
        "title": "Sparkler Exit - Pesta Kembang Api",
        "bg_start": "#09090b",
        "bg_mid": "#18181b",
        "bg_end": "#292524",
        "accent": "#f97316",
        "theme": "Night Sparks Finale",
        "description": "Lorong percikan kembang api mengantarkan pengantin menuju malam bahagia.",
        "icon": "🎇",
    },
]

AVAILABLE_MODELS = [
    {"name": "Canon EOS R6 Mark II", "lens": "RF 50mm F1.2 L USM"},
    {"name": "Canon EOS 5D Mark IV", "lens": "EF 24-70mm f/2.8L II USM"},
    {"name": "Sony Alpha A7 IV", "lens": "FE 85mm F1.4 GM"},
    {"name": "Nikon Z8", "lens": "NIKKOR Z 50mm f/1.2 S"},
    {"name": "Fujifilm X-T5", "lens": "XF 56mm f/1.2 R WR"},
]


class DSLRSimulator:
    """
    Simulasi Kamera DSLR / Mirrorless profesional yang terhubung via kabel USB Tethering.
    Mendukung shutter manual, intervalometer otomatis, pembacaan status baterai,
    eksposur EXIF, dan generasi file gambar vektor/raster autentik.
    """

    def __init__(self):
        self.is_connected: bool = True
        self.camera_model: str = "Canon EOS R6 Mark II"
        self.lens: str = "RF 50mm F1.2 L USM"
        self.battery_pct: int = 94
        self.shutter_count: int = 1042
        self.iso: int = 400
        self.shutter_speed: str = "1/250s"
        self.aperture: str = "f/1.8"
        self.white_balance: str = "AWB (5600K)"
        self.exposure_comp: str = "+0.3 EV"
        self.connection_type: str = "USB 3.2 Gen 2 Tethered"
        self.is_auto_running: bool = False
        self.auto_interval_seconds: int = 4
        self._scene_index: int = 0

    def get_status(self) -> Dict[str, Any]:
        return {
            "is_connected": self.is_connected,
            "camera_model": self.camera_model,
            "lens": self.lens,
            "battery_pct": self.battery_pct,
            "shutter_count": self.shutter_count,
            "iso": self.iso,
            "shutter_speed": self.shutter_speed,
            "aperture": self.aperture,
            "white_balance": self.white_balance,
            "exposure_comp": self.exposure_comp,
            "connection_type": self.connection_type,
            "is_auto_running": self.is_auto_running,
            "auto_interval_seconds": self.auto_interval_seconds,
            "incoming_folder": str(INCOMING_DIR),
        }

    def set_settings(
        self,
        camera_model: Optional[str] = None,
        lens: Optional[str] = None,
        iso: Optional[int] = None,
        shutter_speed: Optional[str] = None,
        aperture: Optional[str] = None,
        auto_interval_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        if camera_model:
            self.camera_model = camera_model
        if lens:
            self.lens = lens
        if iso:
            self.iso = int(iso)
        if shutter_speed:
            self.shutter_speed = shutter_speed
        if aperture:
            self.aperture = aperture
        if auto_interval_seconds and auto_interval_seconds >= 2:
            self.auto_interval_seconds = int(auto_interval_seconds)
        return self.get_status()

    def toggle_connection(self) -> bool:
        self.is_connected = not self.is_connected
        if not self.is_connected:
            self.is_auto_running = False
        return self.is_connected

    def toggle_auto(self) -> bool:
        if not self.is_connected:
            raise ValueError("Kamera DSLR belum terhubung via USB!")
        self.is_auto_running = not self.is_auto_running
        return self.is_auto_running

    def capture_to_incoming(self, event_id: str = "event-demo") -> Path:
        """
        Mensimulasikan penekanan shutter pada bodi kamera DSLR.
        Kamera menjepret gambar, menyimpan buffer ke kartu SD, dan mentransfer
        file jepretan secara instan ke folder tethering lokal (camera_incoming).
        """
        if not self.is_connected:
            raise RuntimeError("DSLR Offline: Hubungkan kamera via USB terlebih dahulu.")

        self.shutter_count += 1
        # Pengurangan baterai bertahap setiap 25 jepretan
        if self.shutter_count % 25 == 0 and self.battery_pct > 15:
            self.battery_pct -= 1

        # Pilih variasi scene secara bergantian
        scene = SCENE_PRESETS[self._scene_index % len(SCENE_PRESETS)]
        self._scene_index += 1

        # Variasi kecil nilai ISO/Shutter untuk realisme
        iso_list = [100, 200, 400, 800, 1600]
        active_iso = random.choice([self.iso, self.iso, random.choice(iso_list)])

        filename = f"IMG_{self.shutter_count:04d}.svg"
        file_path = INCOMING_DIR / filename

        svg_content = self._render_dslr_scene_svg(
            filename=filename,
            event_id=event_id,
            scene=scene,
            shutter_number=self.shutter_count,
            camera_model=self.camera_model,
            lens=self.lens,
            iso=active_iso,
            shutter_speed=self.shutter_speed,
            aperture=self.aperture,
        )

        file_path.write_text(svg_content, encoding="utf-8")
        return file_path

    def _render_dslr_scene_svg(
        self,
        filename: str,
        event_id: str,
        scene: Dict[str, str],
        shutter_number: int,
        camera_model: str,
        lens: str,
        iso: int,
        shutter_speed: str,
        aperture: str,
    ) -> str:
        """
        Menghasilkan file grafis fotografi yang kaya estetika,
        lengkap dengan bokeh orbs, efek pencahayaan, watermark, dan HUD viewfinder DSLR.
        """
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Hasilkan titik-titik bokeh cahaya fotografi secara prosedural
        random.seed(shutter_number * 17)
        bokeh_elements = []
        for i in range(16):
            cx = random.randint(100, 1100)
            cy = random.randint(100, 700)
            r = random.randint(30, 110)
            opacity = round(random.uniform(0.12, 0.38), 2)
            bokeh_elements.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{scene["accent"]}" opacity="{opacity}" />'
            )
        bokeh_markup = "\n      ".join(bokeh_elements)

        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 800" width="100%" height="100%">
  <defs>
    <!-- Background Gradient Seni Fotografi -->
    <linearGradient id="grad_{shutter_number}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{scene['bg_start']}" />
      <stop offset="50%" stop-color="{scene['bg_mid']}" />
      <stop offset="100%" stop-color="{scene['bg_end']}" />
    </linearGradient>

    <!-- Radial Glow Effect -->
    <radialGradient id="glow_{shutter_number}" cx="50%" cy="45%" r="60%">
      <stop offset="0%" stop-color="{scene['accent']}" stop-opacity="0.45" />
      <stop offset="60%" stop-color="{scene['accent']}" stop-opacity="0.08" />
      <stop offset="100%" stop-color="#000000" stop-opacity="0.8" />
    </radialGradient>

    <!-- Vignette Efek Lensa -->
    <radialGradient id="vignette" cx="50%" cy="50%" r="70%">
      <stop offset="50%" stop-color="#000000" stop-opacity="0" />
      <stop offset="100%" stop-color="#000000" stop-opacity="0.65" />
    </radialGradient>
  </defs>

  <!-- Base Photo Canvas -->
  <rect width="1200" height="800" fill="url(#grad_{shutter_number})" />
  <rect width="1200" height="800" fill="url(#glow_{shutter_number})" />

  <!-- Bokeh Orbs (Shallow Depth of Field f/1.2 - f/1.8) -->
  <g id="bokeh">
      {bokeh_markup}
  </g>

  <!-- Vignette Lensa Fotografi -->
  <rect width="1200" height="800" fill="url(#vignette)" />

  <!-- Elemen Visual Center / Komposisi -->
  <g transform="translate(600, 370)">
    <!-- Aura Lingkaran Fokus -->
    <circle r="160" fill="none" stroke="{scene['accent']}" stroke-width="2" stroke-dasharray="8 6" opacity="0.4" />
    <circle r="90" fill="{scene['accent']}" opacity="0.15" />
    
    <!-- Ikon Subjek Momen -->
    <text text-anchor="middle" dominant-baseline="central" font-size="76" y="-10">{scene['icon']}</text>
    
    <!-- Label Momen & Tema -->
    <text text-anchor="middle" y="90" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" font-weight="700" font-size="28" fill="#ffffff" letter-spacing="1">
      {scene['title']}
    </text>
    <text text-anchor="middle" y="125" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" font-weight="400" font-size="16" fill="#e2e8f0" opacity="0.85">
      {scene['description']}
    </text>
  </g>

  <!-- DSLR Viewfinder HUD: Titik Fokus AF & Grid -->
  <!-- Crosshair Focus Point -->
  <g stroke="#ffffff" stroke-width="1.5" opacity="0.45">
    <line x1="580" y1="400" x2="620" y2="400" />
    <line x1="600" y1="380" x2="600" y2="420" />
    <!-- Sudut frame fokus -->
    <path d="M 570 380 L 570 370 L 580 370" fill="none" />
    <path d="M 630 380 L 630 370 L 620 370" fill="none" />
    <path d="M 570 420 L 570 430 L 580 430" fill="none" />
    <path d="M 630 420 L 630 430 L 620 430" fill="none" />
  </g>

  <!-- Header Viewfinder Info (Autofocus & Battery) -->
  <g font-family="'SF Mono', 'Courier New', monospace" font-size="14" fill="#ffffff" opacity="0.75">
    <text x="40" y="45">● RAW [FINE] | ONE SHOT AF</text>
    <text x="1160" y="45" text-anchor="end">BATTERY: 🔋 {self.battery_pct}% | SD1: RAW</text>
  </g>

  <!-- Bottom Photographic Metadata Strip (EXIF Overlay) -->
  <rect x="0" y="730" width="1200" height="70" fill="#000000" opacity="0.8" />
  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" fill="#ffffff">
    <!-- Camera Model & Frame Number -->
    <text x="40" y="768" font-size="18" font-weight="700" fill="{scene['accent']}">
      📷 {camera_model}
    </text>
    <text x="320" y="768" font-size="15" fill="#94a3b8">
      {lens}
    </text>

    <!-- Exposure Parameters: Shutter, Aperture, ISO -->
    <g font-family="'SF Mono', monospace" font-size="14" fill="#f1f5f9" font-weight="600">
      <text x="640" y="768">SS: {shutter_speed}</text>
      <text x="760" y="768">AV: {aperture}</text>
      <text x="860" y="768">ISO {iso}</text>
    </g>

    <!-- File Info & Timestamp -->
    <text x="1160" y="768" text-anchor="end" font-size="13" fill="#cbd5e1" font-family="'SF Mono', monospace">
      {filename} • {now}
    </text>
  </g>
</svg>"""
        return svg


# Instansi global simulator
dslr_camera = DSLRSimulator()


def ingest_photo_file(
    source_file_path: Path,
    event_id: str,
    db_conn: Optional[sqlite3.Connection] = None,
    price: int = 25000,
) -> Dict[str, Any]:
    """
    Memproses file foto baru melalui photo_service:
    Membuat versi preview watermarked untuk publik dan menyimpan file master asli privat.
    """
    from services.photo_service import ingest_captured_photo
    return ingest_captured_photo(source_file_path, event_id, price)

