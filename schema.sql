-- ==============================================================
-- SCHEMA MARKETPLACE FOTOGRAFI & LIVE GALLERY BERBAYAR
-- ==============================================================

-- 1. Tabel Users & Role (Fotografer vs Pembeli / Terintegrasi Clerk)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    email TEXT DEFAULT '',
    clerk_id TEXT DEFAULT '',
    role TEXT NOT NULL CHECK(role IN ('photographer', 'buyer')),
    password_hash TEXT DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 2. Tabel Events (Dibuat & Dikelola oleh Fotografer)
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    photographer_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (photographer_id) REFERENCES users(id)
);

-- 3. Tabel Photos (Pemisahan Preview Watermarked Publik vs Master Asli Privat)
CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    title TEXT NOT NULL,
    preview_url TEXT NOT NULL,        -- File web/watermarked di static publik
    original_path TEXT NOT NULL,      -- File master resolusi tinggi di folder privat storage/masters/
    price INTEGER NOT NULL DEFAULT 25000,
    camera_model TEXT DEFAULT 'Canon EOS R6 Mark II',
    lens TEXT DEFAULT 'RF 50mm F1.2 L USM',
    iso INTEGER DEFAULT 400,
    shutter_speed TEXT DEFAULT '1/250s',
    aperture TEXT DEFAULT 'f/1.8',
    original_filename TEXT DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (event_id) REFERENCES events(id)
);

-- 4. Tabel Keranjang Belanja per User (Cart Items)
-- Memisahkan keranjang tiap pembeli agar User A dan User B tidak tercampur
CREATE TABLE IF NOT EXISTS cart_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    photo_id INTEGER NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, photo_id),
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (photo_id) REFERENCES photos(id) ON DELETE CASCADE
);

-- 5. Tabel Orders (Pesanan dengan Status Pembayaran)
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,               -- e.g. 'ORD-20261125-ABCD'
    user_id INTEGER NOT NULL,
    event_id TEXT NOT NULL,
    total_amount INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'paid', 'cancelled')),
    payment_method TEXT DEFAULT 'QRIS',
    paid_at DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (event_id) REFERENCES events(id)
);

-- 6. Tabel Order Items (Merekam price_at_checkout agar aman dari perubahan harga di kemudian hari)
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    photo_id INTEGER NOT NULL,
    price_at_checkout INTEGER NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
    FOREIGN KEY (photo_id) REFERENCES photos(id)
);

-- 7. Tabel Download Tokens (Token Sementara Akses File Master Privat)
CREATE TABLE IF NOT EXISTS download_tokens (
    token TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    photo_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    expires_at DATETIME NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id),
    FOREIGN KEY (photo_id) REFERENCES photos(id),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- Indexes untuk pencarian cepat
CREATE INDEX IF NOT EXISTS idx_photos_event_id ON photos(event_id);
CREATE INDEX IF NOT EXISTS idx_photos_created_at ON photos(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cart_user ON cart_items(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);

-- Data Awal Pengguna & Event Contoh
INSERT OR IGNORE INTO users (id, username, name, role, password_hash)
VALUES
    (1, 'fotografer', 'Budi Hartono (Official)', 'photographer', 'secret123'),
    (2, 'ani_buyer', 'Ani Yudhoyono (Tamu 01)', 'buyer', 'secret123'),
    (3, 'citra_buyer', 'Citra Kirana (Tamu 02)', 'buyer', 'secret123');

INSERT OR IGNORE INTO events (id, photographer_id, name, description)
VALUES
    ('wedding-budi-ani', 1, 'Wedding Budi & Ani 2026', 'Dokumentasi Live DSLR Wedding');
