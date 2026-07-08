import os
import json
import random
import re
import sqlite3
import string
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from jinja2 import DictLoader
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

# =========================================
# NEXUS STORE (NXS) - Single File Flask App
# =========================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "nexus_store.db"
UPLOAD_DIR = BASE_DIR / "uploads"

# =========================================
# SALDO & DEPOSIT (JSON files)
# =========================================
SALDO_PATH = BASE_DIR / "data_saldo.json"
DEPOSIT_PATH = BASE_DIR / "data_deposit.json"

QRIS_MERCHANT_NAME = "OOM KOMARIYAH, Elektronik"
QRIS_NMID = "ID1026532337213"
QRIS_IMAGE_URL = "https://i.imgur.com/lOba6Lf.jpeg"
DEPOSIT_ADMIN_FEE_PERCENT = 2
PROMO_MAX_DISCOUNT_AMOUNT = 100_000

_saldo_lock = threading.Lock()
_deposit_lock = threading.Lock()
_settings_cache_lock = threading.Lock()
_order_autocomplete_lock = threading.Lock()
_settings_cache: dict[str, tuple[str | None, float]] = {}
_last_order_autocomplete_at = 0.0
SETTINGS_CACHE_TTL_SECONDS = 1.5
ORDER_AUTOCOMPLETE_INTERVAL_SECONDS = 5.0

SPIN_TOKEN_NAME = "Token Spinnexxus"
SPIN_COST_PER_ROLL = 1
ADMIN_FIXED_SPIN_TOKENS = 999
SPIN_WHEEL_SEGMENTS = [
    {"name": "S+10", "type": "balance", "value": 10, "weight": 50.0, "color": "#8b5cf6"},
    {"name": "S+20", "type": "balance", "value": 20, "weight": 30.0, "color": "#ec4899"},
    {"name": "Voucher 2%", "type": "discount", "value": 2, "weight": 28.0, "color": "#06b6d4"},
    {"name": "S+500", "type": "balance", "value": 500, "weight": 2.0, "color": "#22c55e"},
    {"name": "S+1000", "type": "balance", "value": 1000, "weight": 0.1, "color": "#f59e0b"},
]
SPIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

ADMIN_DEFAULT_SALDO = 999_999_999  # saldo admin dibuat "banyak banget"

BRAND_NAME = "NEXUS STORE"
BRAND_SHORT = "NXS"

# Bisa punya lebih dari 1 akun admin (tanpa daftar via halaman user)
ADMIN_ACCOUNTS: dict[str, str] = {
    "rendy": "Berkah123",
    "nexusid": "store123",
}

# =========================================
# KONFIGURASI TELEGRAM BOT
# =========================================
# Notifikasi dikirim langsung ke Telegram, tetapi dijalankan di thread
# background agar tidak menghambat proses halaman.
TOKEN = "8973017024:AAF_gRrwmjTP5hI0FttnI8zDsssRIul-T4w"
CHAT_ID = "7616674575,7797473579"
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", TOKEN).strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", CHAT_ID).strip()
TELEGRAM_CHAT_IDS = [cid.strip() for cid in TELEGRAM_CHAT_ID.split(",") if cid.strip()]
# Aktifkan polling bot untuk command admin.
# Jika hosting multi-worker/multi-replica dan muncul conflict 409,
# set TELEGRAM_POLLING_ENABLED=0 pada instance tambahan.
TELEGRAM_POLLING_ENABLED = os.environ.get("TELEGRAM_POLLING_ENABLED", "1").strip() == "1"

# =========================================
# PROMO BOT INTEGRATION
# =========================================
# Isi dengan base URL API bot promo (contoh: http://localhost:7000)
PROMO_API_BASE = os.environ.get("PROMO_API_BASE", "").strip().rstrip("/")

WA_LINKS = [
    "https://wa.me/6283175295081",
    "https://wa.me/6282319837241",
]
CS_LINK = WA_LINKS[1]
ADMIN_CONTACTS = [
    {"label": "Admin 1", "number": "6283175295081", "link": "https://wa.me/6283175295081"},
    {"label": "Admin 2", "number": "6285220281878", "link": "https://wa.me/6285220281878"},
]

STATUSES = [
    ("waiting", "⏳ Menunggu Konfirmasi"),
    ("ready", "🟡 Siap Dikirim"),
    ("sent", "🚀 Dikirim"),
    ("done_wait", "✅ Menunggu Konfirmasi Buyer"),
    ("done", "✅ Selesai"),
    ("canceled", "❌ Dibatalkan"),
]

AUTO_DONE_MINUTES = 15
AUTO_CONFIRM_DONE_MINUTES = 10

PRICE_CATALOG = {
    "RENDAH": [
        {"code": "freefire-1", "nominal": "5 DM", "price": "Rp 901", "profit_amount": 400},
        {"code": "freefire-2", "nominal": "12 DM", "price": "Rp 1.802", "profit_amount": 400},
        {"code": "freefire-3", "nominal": "50 DM", "price": "Rp 7.207", "profit_amount": 400},
        {"code": "freefire-4", "nominal": "70 DM", "price": "Rp 9.009", "profit_amount": 400},
    ],
    "MENENGAH": [
        {"code": "freefire-5", "nominal": "140 DM", "price": "Rp 18.018", "profit_amount": 600},
        {"code": "freefire-6", "nominal": "355 DM ⭐ BEST SELLER", "price": "Rp 45.045", "profit_amount": 600},
        {"code": "freefire-7", "nominal": "720 DM 🔥 TERMURAH", "price": "Rp 90.090", "profit_amount": 600},
        {"code": "freefire-8", "nominal": "1450 DM", "price": "Rp 180.180", "profit_amount": 600},
    ],
    "TINGGI": [
        {"code": "freefire-9", "nominal": "2180 DM", "price": "Rp 270.270", "profit_amount": 2000},
        {"code": "freefire-10", "nominal": "3640 DM", "price": "Rp 450.450", "profit_amount": 2000},
        {"code": "freefire-11", "nominal": "7290 DM", "price": "Rp 900.901", "profit_amount": 2000},
        {"code": "freefire-12", "nominal": "Membership Mingguan", "price": "Rp 30.303", "profit_amount": 2000},
        {"code": "freefire-13", "nominal": "Membership Bulanan", "price": "Rp 83.000", "profit_amount": 2000},
    ],
}

TOPUP_GAMES = [
    ("freefire", "Free Fire", True),
    ("mlbb", "Mobile Legends: Bang Bang", True),
    ("pubgm", "PUBG Mobile", False),
    ("genshin", "Genshin Impact", False),
    ("hsr", "Honkai: Star Rail", False),
    ("valorant", "Valorant", False),
    ("roblox", "Roblox", True),
    ("codm", "Call of Duty Mobile", False),
    ("farlight84", "Farlight 84", False),
    ("rok", "Rise of Kingdoms", False),
    ("coc", "Clash of Clans", False),
    ("aov", "Arena of Valor", False),
    ("pb", "Point Blank", False),
    ("lostsaga", "Lost Saga", False),
    ("ro", "Ragnarok Online", False),
    ("dragonnest", "Dragon Nest", False),
    ("steamwallet", "Steam Wallet", False),
    ("epicgames", "Epic Games", False),
    ("garenashells", "Garena Shells", False),
    ("unipin", "UniPin Voucher", False),
]

MLBB_PRICE_CATALOG = [
    {
        "title": "Kategori Rendah (+Rp400)",
        "items": [
            {"code": "mlbb-3", "nominal": "3 Diamonds", "price": "Rp 1.456", "profit_amount": 400},
            {"code": "mlbb-5", "nominal": "5 Diamonds", "price": "Rp 1.868", "profit_amount": 400},
            {"code": "mlbb-10", "nominal": "10 Diamonds", "price": "Rp 3.291", "profit_amount": 400},
            {"code": "mlbb-12", "nominal": "12 Diamonds", "price": "Rp 3.838", "profit_amount": 400},
            {"code": "mlbb-14", "nominal": "14 Diamonds", "price": "Rp 4.400", "profit_amount": 400},
            {"code": "mlbb-18", "nominal": "18 Diamonds", "price": "Rp 5.394", "profit_amount": 400},
            {"code": "mlbb-19", "nominal": "19 Diamonds", "price": "Rp 5.410", "profit_amount": 400},
            {"code": "mlbb-28", "nominal": "28 Diamonds", "price": "Rp 7.805", "profit_amount": 400},
            {"code": "mlbb-36", "nominal": "36 Diamonds", "price": "Rp 9.926", "profit_amount": 400},
            {"code": "mlbb-44", "nominal": "44 Diamonds", "price": "Rp 10.904", "profit_amount": 400},
            {"code": "mlbb-59", "nominal": "59 Diamonds", "price": "Rp 15.332", "profit_amount": 400},
            {"code": "mlbb-74", "nominal": "74 Diamonds", "price": "Rp 17.359", "profit_amount": 400},
            {"code": "mlbb-85", "nominal": "85 Diamonds", "price": "Rp 19.288", "profit_amount": 400},
            {"code": "mlbb-170", "nominal": "170 Diamonds", "price": "Rp 40.393", "profit_amount": 400},
        ],
    },
    {
        "title": "Kategori Menengah (+Rp600)",
        "items": [
            {"code": "mlbb-222", "nominal": "222 Diamonds", "price": "Rp 53.680", "profit_amount": 600},
            {"code": "mlbb-240", "nominal": "240 Diamonds", "price": "Rp 55.856", "profit_amount": 600},
            {"code": "mlbb-296", "nominal": "296 Diamonds", "price": "Rp 72.344", "profit_amount": 600},
            {"code": "mlbb-370", "nominal": "370 Diamonds", "price": "Rp 89.975", "profit_amount": 600},
            {"code": "mlbb-408", "nominal": "408 Diamonds", "price": "Rp 99.056", "profit_amount": 600},
            {"code": "mlbb-568", "nominal": "568 Diamonds", "price": "Rp 138.293", "profit_amount": 600},
            {"code": "mlbb-875", "nominal": "875 Diamonds", "price": "Rp 212.312", "profit_amount": 600},
            {"code": "mlbb-966", "nominal": "966 Diamonds", "price": "Rp 239.038", "profit_amount": 600},
        ],
    },
    {
        "title": "Kategori Tinggi (+Rp2.000)",
        "items": [
            {"code": "mlbb-2010", "nominal": "2010 Diamonds", "price": "Rp 489.819", "profit_amount": 2000},
            {"code": "mlbb-4830", "nominal": "4830 Diamonds", "price": "Rp 1.173.628", "profit_amount": 2000},
        ],
    },
    {
        "title": "Bonus",
        "items": [
            {"code": "mlbb-wdp", "nominal": "Weekly Diamond Pass", "price": "Rp 29.037", "profit_amount": 400},
        ],
    },
]

ROBLOX_FIXED_PRICE_CATALOG = [
    {
        "title": "Kategori Kecil",
        "items": [
            {"code": "roblox-100", "nominal": "100 Robux", "price": "Rp 13.400", "profit_amount": 400},
        ],
    },
    {
        "title": "Kategori Menengah",
        "items": [
            {"code": "roblox-500", "nominal": "500 Robux", "price": "Rp 65.600", "profit_amount": 600},
            {"code": "roblox-1000", "nominal": "1000 Robux", "price": "Rp 130.600", "profit_amount": 600},
            {"code": "roblox-1500", "nominal": "1500 Robux", "price": "Rp 190.600", "profit_amount": 600},
            {"code": "roblox-2000", "nominal": "2000 Robux", "price": "Rp 260.000", "profit_amount": 600},
            {"code": "roblox-3000", "nominal": "3000 Robux", "price": "Rp 365.600", "profit_amount": 600},
            {"code": "roblox-4000", "nominal": "4000 Robux", "price": "Rp 487.600", "profit_amount": 600},
            {"code": "roblox-5000", "nominal": "5000 Robux", "price": "Rp 608.600", "profit_amount": 600},
        ],
    },
    {
        "title": "Kategori Besar",
        "items": [
            {"code": "roblox-6000", "nominal": "6000 Robux", "price": "Rp 732.000", "profit_amount": 2000},
            {"code": "roblox-7000", "nominal": "7000 Robux", "price": "Rp 854.000", "profit_amount": 2000},
            {"code": "roblox-8000", "nominal": "8000 Robux", "price": "Rp 975.000", "profit_amount": 2000},
            {"code": "roblox-9000", "nominal": "9000 Robux", "price": "Rp 1.148.600", "profit_amount": 2000},
            {"code": "roblox-10000", "nominal": "10000 Robux", "price": "Rp 1.222.000", "profit_amount": 2000},
        ],
    },
]

TOPUP_GAME_SETTINGS = {
    "freefire": {
        "name": "Free Fire",
        "display_name": "Free Fire (EP EP)",
        "icon_url": "https://logo.clearbit.com/garena.com",
        "hero_title": "💎 DIAMOND FREE FIRE 💎",
        "hero_lines": [
            "<b>HARGA RESMI SETARA CODASHOP</b>",
            "✅ Harga sama persis Codashop",
            "✅ Legal & aman 100%",
            "✅ Proses instan via ID",
        ],
        "catalog_intro": "Klik salah satu nominal untuk memesan.",
        "item_meta": "Free Fire (EP EP)",
        "account_id_label": "ID Game Free Fire",
        "account_id_placeholder": "Contoh: 123456789",
        "account_id_hint": "!!KESALAHAN ID YANG MEMBUAT DIAMOND TIDAK MASUK TIDAK DITANGGUNG ADMIN",
        "account_name_label": "Nama Akun",
        "account_name_placeholder": "Contoh: NXS_Player",
        "service_lines": [
            "✅ Harga final langsung tampil",
            "✅ Bisa pakai promo diskon persen",
            "✅ Saldo otomatis terpotong saat transaksi sukses",
        ],
    },
    "mlbb": {
        "name": "Mobile Legends: Bang Bang",
        "display_name": "Mobile Legends: Bang Bang",
        "icon_url": "https://logo.clearbit.com/mobilelegends.com",
        "hero_title": "🎮 MENU TOP UP - MOBILE LEGENDS: BANG BANG",
        "hero_lines": [
            "✅ Harga final sudah termasuk biaya layanan",
            "✅ Urutan nominal dari kecil ke besar",
            "✅ Bisa pakai promo diskon persen dari harga final",
            "✅ Transaksi sukses langsung masuk riwayat dan Telegram",
        ],
        "catalog_intro": "Pilih jumlah Diamonds atau Weekly Diamond Pass yang ingin dibeli.",
        "item_meta": "Mobile Legends • Harga final",
        "account_id_label": "ID MOBILE LEGENDS",
        "account_id_placeholder": "Contoh: 12345678 (1234)",
        "account_id_hint": "❗❗KESALAHAN ID YANG MEMBUAT DIAMOND TIDAK MASUK TIDAK DITANGGUNG ADMIN",
        "account_name_label": "Nama Akun",
        "account_name_placeholder": "Contoh: NXS_MLBB",
        "show_account_name": True,
        "service_lines": [
            "Kategori rendah sudah termasuk biaya layanan Rp400",
            "Kategori menengah sudah termasuk biaya layanan Rp600",
            "Kategori tinggi sudah termasuk biaya layanan Rp2.000",
        ],
    },
    "roblox": {
        "name": "Roblox",
        "display_name": "Roblox",
        "icon_url": "https://logo.clearbit.com/roblox.com",
        "hero_title": "🎮 MENU TOP UP - ROBLOX",
        "hero_lines": [
            "Tersedia 2 metode: <b>Via Login</b> / <b>Robux 5 Hari</b>",
            "✅ Sistem resmi via GamePass (tanpa sandi)",
            "⏳ Estimasi masuk: 5 hari kerja (sesuai sistem Roblox)",
            "Bisa pakai promo diskon persen dari harga final",
        ],
        "catalog_intro": "Pilih paket Roblox atau gunakan 1 Robux fleksibel dengan jumlah custom.",
        "item_meta": "Roblox • Harga final",
        "account_id_label": "Username Game",
        "account_id_placeholder": "Contoh: NXS_Roblox",
        "account_id_hint": "Pastikan username benar. Jika salah isi, admin tidak tanggung jawab.",
        "account_name_label": "Link GamePass",
        "account_name_placeholder": "Tempel link GamePass Roblox kamu di sini",
        "show_account_name": True,
        "service_lines": [
            "Kategori kecil sudah termasuk biaya layanan Rp400",
            "Kategori menengah sudah termasuk biaya layanan Rp600",
            "Kategori besar sudah termasuk biaya layanan Rp2.000",
        ],
        "custom_pricing": {
            "code": "roblox-custom-1",
            "label": "1 Robux Fleksibel",
            "unit_price": 180,
            "service_fee": 0,
            "default_qty": 1,
            "description": "Harga otomatis: jumlah × Rp180",
        },
    },
}

HOME_MENUS = [
    ("topup", "Top Up", True),
    ("spin", "Spin & Voucher", True),
    ("joki", "Joki", False),
    ("jasa", "Jasa", False),
    ("premium", "Premium Account", True),
    ("nokos", "Nokos", False),
]

PREMIUM_CATALOG = [
    {
        "code": "viu-premium-lifetime",
        "name": "Viu Premium Lifetime",
        "app_name": "Viu",
        "icon_url": "https://logo.clearbit.com/viu.com",
        "price": 6580,
        "stock_text": "45 ✅",
        "available": True,
    },
    {
        "code": "prime-video-1-bulan",
        "name": "Prime Video 1 Bulan",
        "app_name": "Amazon Prime Video",
        "icon_url": "https://logo.clearbit.com/primevideo.com",
        "price": 16300,
        "stock_text": "1 ✅",
        "available": True,
    },
    {
        "code": "am-exp-mei-2027",
        "name": "AM Exp Mei 2027",
        "app_name": "AM",
        "icon_url": "https://logo.clearbit.com/alightmotion.com",
        "price": 6280,
        "stock_text": "111 ✅",
        "available": True,
    },
    {
        "code": "10-akun-am-exp-mei-2027",
        "name": "10 Akun AM Exp Mei 2027",
        "app_name": "AM",
        "icon_url": "https://logo.clearbit.com/alightmotion.com",
        "price": 12100,
        "stock_text": "2 ✅",
        "available": True,
    },
    {
        "code": "youtube-gsuite-1-bulan",
        "name": "Youtube Gsuite 1 Bulan",
        "app_name": "YouTube",
        "icon_url": "https://logo.clearbit.com/youtube.com",
        "price": 22300,
        "stock_text": "Tersedia ✅",
        "available": True,
    },
    {
        "code": "vd-mobile-1-bulan",
        "name": "VD Mobile 1 Bulan",
        "app_name": "VD Mobile",
        "icon_url": "https://logo.clearbit.com/vidio.com",
        "price": 34900,
        "stock_text": "Terbatas ✅",
        "available": True,
    },
    {
        "code": "am-exp-april-2027",
        "name": "AM Exp April 2027",
        "app_name": "AM",
        "icon_url": "https://logo.clearbit.com/alightmotion.com",
        "price": 6160,
        "stock_text": "73 ✅",
        "available": True,
    },
    {
        "code": "capcut-pro-1-minggu-private",
        "name": "Capcut Pro 1 Minggu Private",
        "app_name": "CapCut",
        "icon_url": "https://logo.clearbit.com/capcut.com",
        "price": 18551,
        "stock_text": "6 ✅",
        "available": True,
    },
    {
        "code": "spotify-1-bulan-bergaransi",
        "name": "Spotify 1 Bulan Bergaransi",
        "app_name": "Spotify",
        "icon_url": "https://logo.clearbit.com/spotify.com",
        "price": 26500,
        "stock_text": "2 ✅",
        "available": True,
    },
    {
        "code": "capcut-pro-1-bulan-private",
        "name": "Capcut Pro 1 Bulan Private",
        "app_name": "CapCut",
        "icon_url": "https://logo.clearbit.com/capcut.com",
        "price": 59301,
        "stock_text": "2 ✅",
        "available": True,
    },
    {
        "code": "wetv-sharing-1-bulan-6u",
        "name": "WETV Sharing 1 Bulan 6U",
        "app_name": "WeTV",
        "icon_url": "https://logo.clearbit.com/wetv.vip",
        "price": 13900,
        "stock_text": "Habis ❌",
        "available": False,
    },
    {
        "code": "vd-tv-1-tahun",
        "name": "VD TV 1 Tahun",
        "app_name": "VD TV",
        "icon_url": "https://logo.clearbit.com/vidio.com",
        "price": 10060,
        "stock_text": "12 ✅",
        "available": True,
    },
    {
        "code": "wink-1-minggu-android-only",
        "name": "Wink 1 Minggu Android Only",
        "app_name": "Wink",
        "icon_url": "https://logo.clearbit.com/wink.com",
        "price": 11740,
        "stock_text": "Habis ❌",
        "available": False,
    },
    {
        "code": "netflix-sharing-20d-1p2u",
        "name": "Netflix Sharing 20D+ 1P2U",
        "app_name": "Netflix",
        "icon_url": "https://logo.clearbit.com/netflix.com",
        "price": 30098,
        "stock_text": "4 ✅",
        "available": True,
    },
    {
        "code": "grok-ai-2-3-hari-nogar",
        "name": "GROK AI 2-3 Hari NOGAR",
        "app_name": "Grok AI",
        "icon_url": "https://logo.clearbit.com/x.ai",
        "price": 12100,
        "stock_text": "Habis ❌",
        "available": False,
    },
    {
        "code": "hma-vpn-1-bulan",
        "name": "HMA VPN 1 Bulan",
        "app_name": "HMA VPN",
        "icon_url": "https://logo.clearbit.com/hidemyass.com",
        "price": 10300,
        "stock_text": "Habis ❌",
        "available": False,
    },
]


STYLE_CSS = r"""
:root{
  --bg0:#07020f;
  --bg1:#0b0716;
  --card:#0f0a22;
  --text:#f2f0ff;
  --muted:#bdb6e8;
  --border:rgba(255,255,255,.10);
  --purple:#7c3aed;
  --purple2:#a855f7;
  --danger:#ef4444;
  --ok:#22c55e;
  --shadow: 0 20px 60px rgba(0,0,0,.45);
  --radius:16px;
}

*{box-sizing:border-box}
html,body{height:100%}
body{
  margin:0;
  font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Arial, "Noto Sans", "Helvetica Neue";
  color:var(--text);
  position:relative;
  overflow-x:hidden;
  background:
    radial-gradient(900px 420px at 12% 0%, rgba(124,58,237,.35), transparent 60%),
    radial-gradient(800px 420px at 90% 10%, rgba(168,85,247,.22), transparent 55%),
    linear-gradient(180deg, var(--bg0), var(--bg1));
}

/* ===== FX layers (keren tapi tetap ringan) ===== */
.fx{position:fixed; inset:0; pointer-events:none; z-index:0}
.bgmedia{
  position:fixed;
  inset:0;
  z-index:-5;
  overflow:hidden;
  pointer-events:none;
  display:grid;
  place-items:center;
  background:#05010d;
}
.bgmedia__video,
.bgmedia__image{
  width:100%;
  height:100%;
  object-fit:cover;
  object-position:center center;
}
.bgmedia__video{
  transform:translateZ(0);
  will-change:transform;
}
.bgmedia__image{
  background-size:cover;
  background-position:center;
  background-repeat:no-repeat;
}
.bgmedia__veil{
  position:absolute;
  inset:0;
  background:
    linear-gradient(180deg, rgba(7,2,15,.72), rgba(11,7,22,.76)),
    radial-gradient(900px 420px at 12% 0%, rgba(124,58,237,.25), transparent 60%),
    radial-gradient(800px 420px at 90% 10%, rgba(168,85,247,.18), transparent 55%);
}
.fx--scan{
  opacity:.13;
  background:
    repeating-linear-gradient(
      to bottom,
      rgba(255,255,255,.06) 0px,
      rgba(255,255,255,.06) 1px,
      transparent 2px,
      transparent 6px
    );
  mix-blend-mode: overlay;
  animation: scan-move 10s linear infinite;
}
.fx--stars{
  opacity:.20;
  background:
    radial-gradient(1px 1px at 10% 20%, rgba(255,255,255,.7) 50%, transparent 52%),
    radial-gradient(1px 1px at 35% 80%, rgba(255,255,255,.55) 50%, transparent 52%),
    radial-gradient(1px 1px at 70% 30%, rgba(255,255,255,.65) 50%, transparent 52%),
    radial-gradient(1px 1px at 85% 75%, rgba(255,255,255,.5) 50%, transparent 52%),
    radial-gradient(1px 1px at 50% 55%, rgba(168,85,247,.55) 50%, transparent 52%);
  animation: stars-drift 14s ease-in-out infinite;
  filter: blur(.2px);
}
.fx--blobs{filter: blur(20px); opacity:.55}
.blob{
  position:absolute;
  width:380px; height:380px;
  border-radius: 40% 60% 60% 40% / 40% 40% 60% 60%;
  background: radial-gradient(circle at 30% 30%, rgba(168,85,247,.85), rgba(124,58,237,.10) 70%);
  animation: blob-float 12s ease-in-out infinite;
}
.blob.b1{left:-120px; top:-140px; animation-duration: 12s}
.blob.b2{right:-160px; top:120px; width:460px; height:460px; animation-duration: 15s; opacity:.75}
.blob.b3{left:20%; bottom:-220px; width:520px; height:520px; animation-duration: 18s; opacity:.65}

@keyframes scan-move{ from{ transform: translateY(-18px) } to{ transform: translateY(18px) } }
@keyframes stars-drift{
  0%,100%{ transform: translate3d(0,0,0) scale(1) }
  50%{ transform: translate3d(10px,-14px,0) scale(1.02) }
}
@keyframes blob-float{
  0%,100%{ transform: translate3d(0,0,0) scale(1); border-radius: 40% 60% 60% 40% / 40% 40% 60% 60%; }
  50%{ transform: translate3d(10px,-18px,0) scale(1.06); border-radius: 55% 45% 35% 65% / 55% 55% 45% 45%; }
}

a{color:var(--purple2); text-decoration:none}
a:hover{text-decoration:underline}

.container{max-width:1100px; margin:0 auto; padding:0 16px}
.main{padding:26px 16px 44px}

.header{
  position:sticky; top:0; z-index:20;
  backdrop-filter:saturate(140%) blur(10px);
  background:
    linear-gradient(180deg, rgba(15,10,34,.72), rgba(7,2,15,.58)),
    radial-gradient(900px 180px at 12% 0%, rgba(124,58,237,.25), transparent 60%),
    radial-gradient(800px 200px at 90% 0%, rgba(168,85,247,.16), transparent 55%);
  border-bottom:1px solid rgba(255,255,255,.10);
  box-shadow: 0 18px 60px rgba(0,0,0,.35);
  position: sticky;
  overflow:hidden;
}
.header::before{
  content:"";
  position:absolute; inset:-40% -60%;
  background: linear-gradient(
    120deg,
    rgba(255,255,255,0) 0%,
    rgba(168,85,247,.18) 35%,
    rgba(255,255,255,.12) 50%,
    rgba(124,58,237,.16) 65%,
    rgba(255,255,255,0) 100%
  );
  transform: translateX(-40%);
  opacity:.55;
  filter: blur(10px);
  animation: nav-sheen 10s linear infinite;
  pointer-events:none;
}
.header::after{
  content:"";
  position:absolute; inset:0;
  border-bottom:1px solid rgba(168,85,247,.22);
  pointer-events:none;
  box-shadow:
    0 1px 0 rgba(255,255,255,.08) inset,
    0 -1px 0 rgba(168,85,247,.10) inset;
}
@keyframes nav-sheen{
  0%{ transform: translateX(-55%) rotate(8deg) }
  100%{ transform: translateX(55%) rotate(8deg) }
}
.header__inner{
  display:flex; align-items:center; justify-content:space-between; gap:18px;
  padding:14px 0;
  position:relative; z-index:2;
}

.brand{display:flex; align-items:center; gap:12px; color:var(--text)}
.brand:hover{text-decoration:none}
.brand__text{display:grid; gap:2px}
.brand__topline{display:flex; align-items:baseline; gap:12px; flex-wrap:wrap}
.brand__logo{
  position:relative;
  overflow:hidden;
  width:46px; height:46px; display:grid; place-items:center;
  border-radius:14px;
  background: linear-gradient(135deg, rgba(124,58,237,.95), rgba(168,85,247,.55));
  box-shadow: 0 10px 30px rgba(124,58,237,.25);
  font-weight:800;
  letter-spacing:1px;
}
.brand__logoText{position:relative; z-index:2}
.brand__logo .bolt{
  position:absolute;
  right:-8px;
  top:-10px;
  z-index:3;
  font-size:18px;
  filter: drop-shadow(0 0 10px rgba(168,85,247,.75));
  animation: bolt-flicker 2.6s infinite;
}
.brand__logo::after{
  content:"";
  position:absolute;
  inset:-60% -70%;
  background: linear-gradient(
    120deg,
    transparent 0%,
    rgba(255,255,255,0) 35%,
    rgba(255,255,255,.55) 46%,
    rgba(168,85,247,.95) 50%,
    rgba(255,255,255,.35) 54%,
    rgba(255,255,255,0) 70%,
    transparent 100%
  );
  transform: translateX(-140%) rotate(18deg);
  opacity:0;
  mix-blend-mode: screen;
  filter: blur(.6px);
  animation: bolt-sweep 3.4s infinite;
}
.brand__name{font-weight:800; letter-spacing:.4px}
.brand__tag{font-size:12px; color:var(--muted)}

.saldoBadge{
  display:inline-flex; align-items:baseline; gap:8px;
  padding:6px 10px;
  border-radius:999px;
  border:1px solid rgba(168,85,247,.26);
  background: linear-gradient(135deg, rgba(124,58,237,.18), rgba(168,85,247,.08));
  box-shadow: 0 10px 24px rgba(124,58,237,.16);
  color: var(--text);
  white-space:nowrap;
}
.saldoBadge__label{font-weight:900; letter-spacing:.2px}
.saldoBadge__amount{font-weight:900}
.saldoBadge__note{font-size:11px; color: rgba(242,240,255,.78); font-weight:700}

.nav{display:flex; align-items:center; gap:10px; flex-wrap:wrap; justify-content:flex-end}
.nav__link{
  position:relative;
  overflow:hidden;
  padding:8px 10px;
  border-radius:12px;
  color:var(--text);
  border:1px solid transparent;
}
.nav__link::after{
  content:"";
  position:absolute; inset:-70% -90%;
  background: linear-gradient(
    120deg,
    rgba(255,255,255,0) 0%,
    rgba(255,255,255,.12) 48%,
    rgba(168,85,247,.22) 52%,
    rgba(255,255,255,0) 100%
  );
  transform: translateX(-140%) rotate(12deg);
  opacity:0;
  transition: opacity .18s ease;
  pointer-events:none;
}
.nav__link:hover{
  border-color:var(--border);
  text-decoration:none;
  background: linear-gradient(135deg, rgba(124,58,237,.18), rgba(255,255,255,.05));
  box-shadow: 0 12px 28px rgba(124,58,237,.12);
}
.nav__link:hover::after{
  opacity:1;
  animation: nav-link-sheen 1.2s ease-out 1;
}
@keyframes nav-link-sheen{
  to{ transform: translateX(140%) rotate(12deg); opacity:0 }
}
.nav__link--danger{color:#ffd0d0}

.userchip{
  display:flex; align-items:center; gap:10px;
  padding:7px 10px;
  border:1px solid var(--border);
  border-radius:14px;
  background: rgba(255,255,255,.04);
}
.userchip__avatar{
  width:34px; height:34px; border-radius:12px; object-fit:cover;
  border:1px solid var(--border);
}
.userchip__avatar--placeholder{
  display:grid; place-items:center; font-size:10px; font-weight:800;
  background: linear-gradient(135deg, rgba(124,58,237,.35), rgba(168,85,247,.10));
}
.userchip__name{font-weight:700; font-size:13px}
.userchip__meta{font-size:12px; color:var(--muted)}
.crown{margin-left:6px}

.card{
  background: linear-gradient(180deg, rgba(17,11,38,.94), rgba(10,6,24,.92));
  border:1px solid var(--border);
  border-radius:var(--radius);
  box-shadow: 0 18px 44px rgba(2,6,23,.30), inset 0 1px 0 rgba(255,255,255,.03);
  padding:18px;
  position:relative;
  transition: transform .14s ease, border-color .18s ease, background .18s ease;
  will-change: transform;
}
.card::before{
  content:"";
  position:absolute;
  inset:0 0 auto 0;
  height:1px;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,.12), transparent);
  pointer-events:none;
}
.card:hover{
  transform: translateY(-2px);
  border-color: rgba(168,85,247,.30);
}
.card--narrow{max-width:520px; margin:0 auto}
.card__title{margin:0 0 8px; letter-spacing:.35px}

.muted{color:var(--muted)}
.hint{margin-top:12px; color:var(--muted); font-size:13px}
.is-hidden{display:none !important}

.hero{display:grid; place-items:center; min-height:calc(100vh - 170px)}
.hero__card{max-width:640px; width:100%; text-align:center}
.hero__badge{
  position:relative;
  overflow:hidden;
  display:inline-grid; place-items:center;
  width:60px; height:60px; margin-bottom:10px;
  border-radius:18px;
  background: linear-gradient(135deg, rgba(124,58,237,.95), rgba(168,85,247,.55));
  font-weight:900; letter-spacing:1px;
}
.hero__badge::after{
  content:"";
  position:absolute;
  inset:-70% -90%;
  background: linear-gradient(
    120deg,
    transparent 0%,
    rgba(255,255,255,0) 35%,
    rgba(255,255,255,.55) 46%,
    rgba(168,85,247,.95) 50%,
    rgba(255,255,255,.35) 54%,
    rgba(255,255,255,0) 70%,
    transparent 100%
  );
  transform: translateX(-140%) rotate(18deg);
  opacity:0;
  mix-blend-mode: screen;
  filter: blur(.6px);
  animation: bolt-sweep 3.4s infinite;
}
.hero__title{margin:0 0 8px; font-size:44px; position:relative; display:inline-block}
.hero__title::after{
  content:"";
  position:absolute;
  left:0;
  right:0;
  height:3px;
  bottom:-8px;
  border-radius:999px;
  background: linear-gradient(90deg, rgba(124,58,237,.0), rgba(168,85,247,.95), rgba(124,58,237,.0));
  opacity:.55;
  transform: translateX(-14%);
  animation: underline-zap 2.8s infinite;
  filter: drop-shadow(0 0 10px rgba(168,85,247,.35));
}
.hero__subtitle{margin:0 0 18px; color:var(--muted); line-height:1.5}

.btn{
  display:inline-flex; align-items:center; justify-content:center;
  padding:12px 14px;
  border-radius:14px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.04);
  color:var(--text);
  cursor:pointer;
  font-weight:700;
  transition: transform .06s ease, background .15s ease, border-color .15s ease;
  position:relative;
  overflow:hidden;
}
.btn:hover{transform: translateY(-1px); text-decoration:none; border-color: rgba(168,85,247,.45)}
.btn:disabled{opacity:.55; cursor:not-allowed; transform:none}
.btn::after{
  content:"";
  position:absolute;
  inset:-120% -90%;
  background: radial-gradient(circle at 40% 40%, rgba(168,85,247,.35), transparent 55%);
  opacity:0;
  transition: opacity .18s ease;
}
.btn:hover::after{opacity:1}
.ripple{
  position:absolute;
  border-radius:999px;
  transform: scale(0);
  animation: ripple .55s ease-out;
  background: rgba(255,255,255,.22);
  mix-blend-mode: overlay;
  pointer-events:none;
}
@keyframes ripple{
  to{ transform: scale(3.8); opacity:0 }
}
.btn--primary{
  border-color: rgba(124,58,237,.65);
  background: linear-gradient(135deg, rgba(124,58,237,.95), rgba(168,85,247,.35));
}
.btn--ghost{background: transparent}
.btn--danger{border-color: rgba(239,68,68,.5); background: rgba(239,68,68,.10)}
.btn--small{padding:8px 10px; border-radius:12px; font-size:12px}
.badge{
  display:inline-flex; align-items:center; justify-content:center;
  min-width:72px; padding:6px 10px; border-radius:999px;
  border:1px solid rgba(52,211,153,.35); background: rgba(52,211,153,.14);
  color:#bbf7d0; font-size:12px; font-weight:800;
}
.badge--danger{
  border-color: rgba(239,68,68,.45); background: rgba(239,68,68,.14); color:#fecaca;
}

.grid2{
  display:grid; grid-template-columns: 1fr 1fr; gap:10px;
}
.grid2--gap{gap:14px; align-items:start}

.grid3{display:grid; grid-template-columns: repeat(3, 1fr); gap:12px}
.chips{display:flex; gap:8px; flex-wrap:wrap}
.chip{
  display:inline-flex; align-items:center; gap:8px;
  padding:8px 10px;
  border-radius:999px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.04);
  color:var(--text);
  font-weight:800;
  font-size:12px;
}
.chip--active{
  border-color: rgba(168,85,247,.60);
  background: rgba(124,58,237,.18);
  box-shadow: 0 10px 30px rgba(124,58,237,.18);
}
.chip--off{opacity:.55}
.chip:hover{text-decoration:none; border-color: rgba(168,85,247,.35)}
.menuCard{
  padding:16px;
  border-radius:18px;
  border:1px solid var(--border);
  background: linear-gradient(180deg, rgba(255,255,255,.05), rgba(255,255,255,.02));
  box-shadow: 0 18px 50px rgba(0,0,0,.35);
  position:relative;
  overflow:hidden;
  transition: transform .14s ease, border-color .18s ease, background .18s ease;
}
.menuCard:hover{transform: translateY(-2px); border-color: rgba(168,85,247,.35); background: rgba(124,58,237,.10); text-decoration:none}
.menuCard__title{font-weight:900; margin:0 0 6px}
.menuCard__desc{margin:0; color:var(--muted); font-size:13px; line-height:1.5}
.menuCard__pill{
  display:inline-flex; align-items:center;
  font-size:12px; font-weight:900;
  padding:6px 10px; border-radius:999px;
  border:1px solid rgba(124,58,237,.55);
  background: rgba(124,58,237,.12);
  margin-top:10px;
}

.form{display:grid; gap:12px; margin-top:10px}
.field{display:grid; gap:6px; text-align:left}
.field > span{font-size:13px; color:var(--muted)}
input,select{
  width:100%;
  padding:12px 12px;
  border-radius:14px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.04);
  color:var(--text);
  outline:none;
}
input:focus,select:focus{border-color: rgba(168,85,247,.55)}
.select{padding:10px 10px; border-radius:12px}

.pagehead{display:flex; align-items:flex-end; justify-content:space-between; gap:12px; margin-bottom:14px; flex-wrap:wrap}
.pagehead h2{margin:0; letter-spacing:.35px}

.section{margin-top:16px}
.section__title{font-weight:800; margin-bottom:10px; color:var(--text)}
.pricelist{display:grid; gap:10px}
.priceitem{
  width:100%;
  border:1px solid var(--border);
  background: rgba(255,255,255,.03);
  border-radius:16px;
  padding:12px 12px;
  display:flex; align-items:center; justify-content:space-between; gap:12px;
  cursor:pointer;
  color:var(--text);
  text-align:left;
  position:relative;
  overflow:hidden;
}
.priceitem:disabled{
  opacity:.62;
  cursor:not-allowed;
  background: rgba(255,255,255,.02);
}
.priceitem:hover{border-color: rgba(168,85,247,.55); background: rgba(124,58,237,.10)}
.priceitem.is-selected{border-color: rgba(124,58,237,.9); background: rgba(124,58,237,.16)}
.priceitem::after{
  content:"";
  position:absolute;
  inset:-60% -60%;
  background: linear-gradient(120deg, transparent 0%, rgba(255,255,255,.0) 40%, rgba(255,255,255,.20) 50%, rgba(255,255,255,0) 60%, transparent 100%);
  transform: translateX(-140%) rotate(18deg);
  opacity:.0;
  animation: price-sheen 4.2s infinite;
}
@keyframes price-sheen{
  0%, 62%{ transform: translateX(-140%) rotate(18deg); opacity:0; }
  66%{ opacity:1; }
  78%{ transform: translateX(140%) rotate(18deg); opacity:1; }
  80%, 100%{ opacity:0; }
}

.reveal{opacity:0; transform: translateY(10px); transition: opacity .55s ease, transform .55s ease}
.reveal.is-in{opacity:1; transform: translateY(0)}
.priceitem__left{display:flex; align-items:center; gap:12px; min-width:0}
.priceitem__text{min-width:0}
.priceitem__icon{
  width:52px;
  height:52px;
  border-radius:14px;
  object-fit:cover;
  flex:0 0 52px;
  background: rgba(255,255,255,.08);
  border:1px solid rgba(255,255,255,.08);
  padding:6px;
}
.priceitem__nominal{font-weight:900}
.priceitem__meta{font-size:12px; color:var(--muted)}
.priceitem__price{font-weight:900; color:#e9dcff}
.priceitem__stock{margin-top:6px; font-size:12px; font-weight:800}
.priceitem__stock--ok{color:#86efac}
.priceitem__stock--off{color:#fca5a5}

.orderbox{
  display:grid; gap:10px;
  padding:12px;
  border-radius:16px;
  background: rgba(255,255,255,.03);
  border:1px solid var(--border);
}
.orderbox__row{display:flex; justify-content:space-between; gap:10px; align-items:center}
.orderbox__value{font-weight:900}

.tablewrap,.tableWrap{overflow:auto}
.table{
  width:100%;
  border-collapse:collapse;
  min-width:860px;
}
.table th,.table td{
  padding:12px 10px;
  border-bottom:1px solid var(--border);
  vertical-align:top;
}
.table th{color:var(--muted); font-weight:800; font-size:12px; text-transform:uppercase; letter-spacing:.8px}
.table td{font-size:13px}
.rowactions{display:flex; gap:8px; flex-wrap:wrap}
.rowactions--select{margin-top:8px}

.toaststack{display:grid; gap:10px; margin-bottom:14px}
.toast{
  padding:12px 12px;
  border-radius:14px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.04);
  white-space: pre-line;
}
.toast--error{border-color: rgba(239,68,68,.45); background: rgba(239,68,68,.10)}
.toast--success{border-color: rgba(34,197,94,.45); background: rgba(34,197,94,.10)}

.avatarbox{display:flex; align-items:center; gap:14px}
.stack{display:grid; gap:12px}
.contactCard{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:12px;
  padding:12px 14px;
  border-radius:16px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.04);
}
.contactCard__title{font-weight:900}
.contactCard__desc{font-size:12px; color:var(--muted)}
.avatarbox__img{
  width:92px; height:92px; border-radius:22px; object-fit:cover;
  border:1px solid var(--border);
  background: rgba(255,255,255,.03);
  display:grid; place-items:center;
  font-weight:900;
}
.avatarbox__img--placeholder{
  background: linear-gradient(135deg, rgba(124,58,237,.35), rgba(168,85,247,.10));
}
.avatarbox__name{font-weight:900; font-size:18px}
.adminTools{display:grid; gap:14px}
.mediaPreview{
  padding:12px;
  border-radius:16px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.03);
}
.mediaPreview img,
.mediaPreview video{
  width:100%;
  max-height:220px;
  object-fit:cover;
  border-radius:14px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.03);
}

.footer{
  border-top:1px solid var(--border);
  background: rgba(7,2,15,.55);
  padding:14px 0;
}
.footer__inner{
  display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap;
  color: var(--muted);
  font-size:13px;
}

@media (max-width: 880px){
  .hero__title{font-size:36px}
  .header__inner{flex-direction:column; align-items:flex-start}
  .brand{flex-wrap:wrap}
  .brand__text{min-width:0}
  .brand__topline{align-items:flex-start}
  .nav{justify-content:flex-start; width:100%}
  .nav__link{padding:7px 9px; font-size:13px}
  .userchip{width:100%; justify-content:space-between}
  .saldoBadge,.tokenBadge{padding:6px 10px; font-size:12px}
  .nav__dropdownMenu{left:0; right:auto; min-width:min(92vw, 320px)}
}
@media (max-width: 720px){
  .grid2{grid-template-columns:1fr}
  .grid3{grid-template-columns:1fr}
  .main{padding-top:18px}
}

@media (prefers-reduced-motion: reduce){
  .fx--scan,.fx--stars,.blob,.brand__logo::after,.hero__badge::after,.hero__title::after,.priceitem::after{animation:none !important}
  .btn,.card{transition:none !important}
}

@keyframes bolt-sweep{
  0%, 58%{ transform: translateX(-140%) rotate(18deg); opacity:0; }
  60%{ opacity:1; }
  72%{ transform: translateX(140%) rotate(18deg); opacity:1; }
  74%, 100%{ opacity:0; }
}
@keyframes bolt-flicker{
  0%, 60%, 100% { opacity:.30; transform: translate(0,0) rotate(-10deg); }
  62% { opacity:1; transform: translate(-1px, 1px) rotate(-14deg); }
  63% { opacity:.25; transform: translate(1px, -1px) rotate(-8deg); }
  66% { opacity:1; transform: translate(0px, 0px) rotate(-12deg); }
  70% { opacity:.35; transform: translate(0,0) rotate(-10deg); }
}
@keyframes underline-zap{
  0%, 55% { opacity:.15; transform: translateX(-18%) scaleX(.85); }
  60% { opacity:.90; transform: translateX(0%) scaleX(1); }
  70% { opacity:.35; transform: translateX(10%) scaleX(.95); }
  100% { opacity:.15; transform: translateX(-18%) scaleX(.85); }
}

.tokenBadge{
  display:inline-flex; align-items:center; gap:8px;
  padding:6px 10px;
  border-radius:999px;
  border:1px solid rgba(34,197,94,.28);
  background: linear-gradient(135deg, rgba(34,197,94,.16), rgba(6,182,212,.10));
  box-shadow: 0 10px 24px rgba(6,182,212,.10);
  color: var(--text);
  white-space:nowrap;
  font-weight:800;
}
.tokenBadge__value{font-weight:900}
.nav__dropdown{position:relative}
.nav__toggle{
  background: transparent;
  font: inherit;
  cursor: pointer;
}
.nav__dropdownMenu{
  position:absolute;
  top:calc(100% + 10px);
  right:0;
  min-width:250px;
  padding:10px;
  border-radius:16px;
  border:1px solid var(--border);
  background: rgba(15,10,34,.96);
  box-shadow: 0 18px 48px rgba(0,0,0,.35);
  display:none;
  z-index:30;
}
.nav__dropdown:hover .nav__dropdownMenu,
.nav__dropdown:focus-within .nav__dropdownMenu{display:grid; gap:8px}
.nav__dropdownLink{
  display:block;
  padding:10px 12px;
  border-radius:12px;
  color:var(--text);
  border:1px solid transparent;
  background: rgba(255,255,255,.03);
}
.nav__dropdownLink:hover{
  text-decoration:none;
  border-color: rgba(168,85,247,.45);
  background: rgba(124,58,237,.14);
}
.wheelPage{display:grid; gap:16px}
.wheelWrap{display:grid; place-items:center; padding:12px 8px}
.wheel{
  position:relative;
  width:312px; height:312px;
  border-radius:50%;
  border:8px solid rgba(255,255,255,.08);
  box-shadow: 0 12px 36px rgba(0,0,0,.28), inset 0 0 16px rgba(255,255,255,.05);
  background: conic-gradient(
    #8b5cf6 0deg 72deg,
    #ec4899 72deg 144deg,
    #06b6d4 144deg 216deg,
    #22c55e 216deg 288deg,
    #f59e0b 288deg 360deg
  );
  transition: transform 4.2s cubic-bezier(.16,.84,.2,1);
  will-change: transform;
}
.wheel::after{
  content:"";
  position:absolute;
  inset:28px;
  border-radius:50%;
  border:1px dashed rgba(255,255,255,.14);
  pointer-events:none;
}
.wheel__pointer{
  width:0; height:0;
  border-left:15px solid transparent;
  border-right:15px solid transparent;
  border-top:28px solid #f8fafc;
  margin:0 auto -4px;
  filter: drop-shadow(0 5px 8px rgba(0,0,0,.28));
  z-index:2;
}
.wheel__center{
  position:absolute;
  inset:50%;
  width:98px; height:98px;
  transform:translate(-50%,-50%);
  border-radius:50%;
  border:4px solid rgba(255,255,255,.15);
  background: radial-gradient(circle at 30% 30%, #faf5ff, #6d28d9 70%);
  display:grid;
  place-items:center;
  color:#fff;
  font-weight:900;
  letter-spacing:1px;
  box-shadow: 0 6px 18px rgba(76,29,149,.28);
  text-transform:uppercase;
}
.wheel__label{
  position:absolute;
  left:50%;
  top:50%;
  width:98px;
  text-align:center;
  color:#fff;
  font-size:12px;
  font-weight:900;
  text-shadow:0 1px 5px rgba(0,0,0,.34);
  transform-origin:center;
}
.voucherGrid{display:grid; gap:12px}
.voucherCard{
  padding:14px;
  border-radius:16px;
  border:1px solid var(--border);
  background: rgba(255,255,255,.03);
  display:grid; gap:10px;
}
.checkoutVoucherWrap{
  display:grid;
  gap:10px;
}
.checkoutVoucherRail{
  display:grid;
  grid-auto-flow:column;
  grid-auto-columns:minmax(210px, 78%);
  gap:10px;
  overflow-x:auto;
  padding:4px 2px 8px;
  scroll-snap-type:x proximity;
}
.checkoutVoucherCard{
  appearance:none;
  border:1px solid rgba(255,255,255,.1);
  background: rgba(255,255,255,.04);
  border-radius:16px;
  padding:12px;
  color:var(--text);
  text-align:left;
  display:grid;
  gap:8px;
  cursor:pointer;
  scroll-snap-align:start;
  transition: transform .18s ease, border-color .18s ease, background .18s ease;
}
.checkoutVoucherCard:hover{
  transform:translateY(-1px);
  border-color: rgba(168,85,247,.34);
}
.checkoutVoucherCard.is-selected{
  border-color: rgba(168,85,247,.88);
  background: rgba(124,58,237,.18);
  box-shadow: 0 10px 22px rgba(76,29,149,.18);
}
.checkoutVoucherCard__title{
  font-weight:900;
  color:#f5d0fe;
}
.checkoutVoucherCard__meta{
  font-size:12px;
  color:var(--muted);
  line-height:1.5;
}
.checkoutVoucherStatus{
  min-height:22px;
}
.voucherCard__top{
  display:flex;
  align-items:flex-start;
  justify-content:space-between;
  gap:12px;
  flex-wrap:wrap;
}
.voucherCard__code{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  letter-spacing:1px;
  font-weight:900;
  color:#f5d0fe;
}
.badgePill{
  display:inline-flex;
  align-items:center;
  padding:6px 10px;
  border-radius:999px;
  font-size:12px;
  font-weight:900;
  background: rgba(124,58,237,.18);
  border:1px solid rgba(168,85,247,.28);
}
.badgePill--ok{
  background: rgba(34,197,94,.14);
  border-color: rgba(34,197,94,.28);
  color:#bbf7d0;
}
.badgePill--warn{
  background: rgba(245,158,11,.14);
  border-color: rgba(245,158,11,.28);
  color:#fde68a;
}
.badgePill--off{
  background: rgba(239,68,68,.14);
  border-color: rgba(239,68,68,.28);
  color:#fecaca;
}
.voucherCard{
  position:relative;
  overflow:hidden;
  border:1px solid rgba(168,85,247,.24);
  background:
    linear-gradient(rgba(255,255,255,.04), rgba(255,255,255,.03)),
    linear-gradient(120deg, rgba(168,85,247,.08), rgba(34,211,238,.06));
  box-shadow:0 14px 28px rgba(3,7,18,.18), inset 0 1px 0 rgba(255,255,255,.03);
  transition:transform .18s ease, box-shadow .18s ease, border-color .18s ease;
}
.voucherCard:hover{
  transform:translateY(-2px);
  border-color:rgba(34,211,238,.28);
  box-shadow:0 18px 32px rgba(124,58,237,.16);
}
.menuCard{
  border:1px solid rgba(168,85,247,.18);
  background:
    linear-gradient(rgba(255,255,255,.04), rgba(255,255,255,.03)),
    linear-gradient(120deg, rgba(168,85,247,.05), rgba(34,211,238,.04));
  box-shadow:0 14px 34px rgba(2,6,23,.18), inset 0 1px 0 rgba(255,255,255,.03);
  transition:border-color .18s ease, transform .18s ease, box-shadow .18s ease;
}
.userchip{
  border:1px solid rgba(168,85,247,.24);
  background:
    linear-gradient(rgba(15,23,42,.72), rgba(15,23,42,.62)),
    linear-gradient(120deg, rgba(168,85,247,.10), rgba(34,211,238,.08));
  box-shadow:0 10px 24px rgba(3,7,18,.16);
}
.brand__logo{filter:drop-shadow(0 0 12px rgba(168,85,247,.18))}
.contactCard--reset{
  border:1px solid rgba(56,189,248,.20);
  background:
    linear-gradient(rgba(255,255,255,.05), rgba(255,255,255,.03)),
    linear-gradient(120deg, rgba(56,189,248,.06), rgba(168,85,247,.06));
  box-shadow:0 12px 24px rgba(15,23,42,.14);
}
.voucherCard__code{text-shadow:0 0 14px rgba(216,180,254,.10)}
.resetActions .btn{
  transition:transform .18s ease, box-shadow .18s ease;
}
.resetActions .btn:hover{
  transform:translateY(-1px);
  box-shadow:0 10px 18px rgba(124,58,237,.14);
}
.voucherInlineForm{display:flex; gap:10px; flex-wrap:wrap; align-items:center}
.table--compact{min-width:680px}
@media (max-width: 860px){
  .nav__dropdownMenu{left:0; right:auto; min-width:220px}
  .wheel{width:280px; height:280px}
  .wheel__center{width:88px; height:88px}
  .wheel__label{width:88px; font-size:11px}
}

/* =========================================================
   APK MODE (WebView) - gaya modern ala e-wallet
   Catatan penting: semua aturan ini hanya aktif saat <body> punya class .apk
   sehingga tampilan website via browser TIDAK berubah.
   ========================================================= */
body.apk{
  color:#f8fafc;
  background:
    radial-gradient(circle at top, rgba(59,130,246,.14), transparent 28%),
    linear-gradient(180deg, #050816 0%, #0a1020 36%, #0c1224 100%);
}
.apk .fx,
.apk .header,
.apk .footer,
.apk .bgmedia{display:none !important;}
.apk .main.container{max-width:100%;}
.apk .toaststack{position:static; margin:12px 0;}
.apk .toast{
  background:#ffffff;
  border:1px solid rgba(15,23,42,.10);
  color:#0f172a;
  box-shadow:0 10px 24px rgba(15,23,42,.08);
}
.apk .toast--success{border-color: rgba(34,197,94,.22)}
.apk .toast--error{border-color: rgba(239,68,68,.22)}

.apkShell{
  min-height:100vh;
  display:flex;
  flex-direction:column;
}
.apkTopbar{
  position:sticky;
  top:0;
  z-index:50;
  padding:14px 16px 10px;
  background:linear-gradient(180deg, rgba(5,8,22,.96), rgba(7,11,24,.82));
  backdrop-filter: blur(14px) saturate(1.08);
  border-bottom:1px solid rgba(148,163,184,.10);
}
.apkTopbar__row{
  max-width:560px;
  margin:0 auto;
  display:flex;
  align-items:stretch;
  justify-content:space-between;
  gap:12px;
}
.apkBalance{
  display:flex;
  flex-direction:column;
  gap:3px;
  flex:1;
  min-height:88px;
  padding:16px 18px;
  border-radius:24px;
  background:
    radial-gradient(circle at top right, rgba(255,255,255,.12), transparent 34%),
    linear-gradient(135deg, rgba(15,23,42,.96) 0%, rgba(30,41,59,.96) 45%, rgba(15,118,110,.88) 100%);
  border:1px solid rgba(255,255,255,.08);
  color:#ffffff;
  box-shadow:0 18px 34px rgba(2,6,23,.42);
}
.apkBalance__label{
  font-size:12px;
  color:rgba(255,255,255,.74);
  letter-spacing:.3px;
  text-transform:uppercase;
}
.apkBalance__amount{
  font-size:24px;
  font-weight:950;
  color:#ffffff;
  text-shadow:0 6px 16px rgba(0,0,0,.24);
}
.apkBalance__sub{
  font-size:12px;
  color:rgba(255,255,255,.72);
}
.apkTopbar__actions{display:flex; gap:10px; align-items:center;}
.apkIconBtn{
  width:46px; height:46px;
  border-radius:16px;
  border:1px solid rgba(255,255,255,.08);
  background:linear-gradient(180deg, rgba(30,41,59,.96), rgba(15,23,42,.96));
  box-shadow:0 12px 24px rgba(2,6,23,.34);
  display:grid;
  place-items:center;
  text-decoration:none;
  color:#f8fafc;
  position:relative;
  overflow:hidden;
  transition: transform .08s ease, box-shadow .08s ease, background .08s ease;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}
.apkIconBtn:active,
.apkIconBtn.is-pressed{transform:scale(.97); background:linear-gradient(180deg, rgba(51,65,85,.96), rgba(15,23,42,.96))}
.apkMain{
  width:100%;
  max-width:560px;
  margin:0 auto;
  padding:14px 16px 96px;
}

.apkBottomNav{
  position:fixed;
  left:0; right:0; bottom:0;
  z-index:60;
  background:rgba(6,10,22,.96);
  border-top:1px solid rgba(148,163,184,.12);
  box-shadow:0 -18px 36px rgba(2,6,23,.46);
  padding:10px 10px calc(10px + env(safe-area-inset-bottom));
  backdrop-filter: blur(16px) saturate(1.05);
}
.apkBottomNav__inner{
  max-width:560px;
  margin:0 auto;
  display:flex;
  gap:8px;
  justify-content:space-between;
}
.apkNavItem{
  flex:1 1 0;
  border-radius:16px;
  padding:10px 8px;
  text-decoration:none;
  color:rgba(226,232,240,.70);
  display:flex;
  flex-direction:column;
  align-items:center;
  gap:6px;
  position:relative;
  overflow:hidden;
  transition: background .08s ease, color .08s ease, transform .08s ease;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}
.apkNavItem__icon{font-size:18px; line-height:1;}
.apkNavItem__label{font-size:11px; font-weight:800; letter-spacing:.15px;}
.apkNavItem.is-active{
  background: linear-gradient(135deg, rgba(37,99,235,.28), rgba(16,185,129,.22));
  color:#ffffff;
  box-shadow:0 10px 18px rgba(37,99,235,.18);
}
.apkNavItem:active,
.apkNavItem.is-pressed{transform:scale(.98)}

.apkHomeHead{
  display:flex;
  align-items:flex-end;
  justify-content:space-between;
  gap:12px;
  margin-bottom:10px;
}
.apkHomeHead__title{
  font-size:18px;
  font-weight:950;
  margin:0;
}
.apkHomeHead__meta{
  font-size:12px;
  color:rgba(226,232,240,.58);
  margin-top:2px;
}
.apkHero{
  padding:18px;
  border-radius:28px;
  background:
    radial-gradient(circle at top right, rgba(255,255,255,.10), transparent 26%),
    linear-gradient(135deg, rgba(15,23,42,.98) 0%, rgba(17,24,39,.98) 52%, rgba(30,41,59,.96) 100%);
  border:1px solid rgba(96,165,250,.14);
  box-shadow:0 20px 42px rgba(2,6,23,.40);
  color:#ffffff;
  margin-bottom:16px;
}
.apkHero__eyebrow{
  font-size:11px;
  font-weight:800;
  letter-spacing:.6px;
  opacity:.86;
  text-transform:uppercase;
}
.apkHero__title{
  margin:8px 0 4px;
  font-size:22px;
  line-height:1.18;
  font-weight:950;
}
.apkHero__desc{
  font-size:13px;
  line-height:1.55;
  color:rgba(226,232,240,.78);
}
.apkHero__chips{
  display:flex;
  gap:8px;
  flex-wrap:wrap;
  margin-top:14px;
}
.apkHero__chip{
  display:inline-flex;
  align-items:center;
  gap:6px;
  padding:8px 12px;
  border-radius:999px;
  background:rgba(15,118,110,.18);
  border:1px solid rgba(45,212,191,.20);
  font-size:12px;
  font-weight:800;
}
.apkSectionTitle{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:12px;
  margin:18px 0 10px;
}
.apkSectionTitle__text{
  font-size:17px;
  font-weight:950;
  color:#ffffff;
}
.apkSectionTitle__sub{
  font-size:12px;
  color:rgba(226,232,240,.58);
}
.apkMenuRow{
  display:flex;
  gap:12px;
  overflow-x:auto;
  padding:8px 2px 12px;
  scroll-snap-type:x mandatory;
  scroll-behavior:smooth;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-x:contain;
  user-select:none;
  scrollbar-width:none;
}
.apkMenuRow::-webkit-scrollbar{height:0}
.apkMenuRow.is-dragging{
  cursor:grabbing;
}
.apkMenuRow.is-dragging .apkMenuTile{
  pointer-events:none;
}
.apkMenuTile{
  flex:0 0 auto;
  width:108px;
  min-height:124px;
  border-radius:24px;
  padding:14px 12px 16px;
  color:#ffffff;
  text-decoration:none;
  display:flex;
  flex-direction:column;
  align-items:flex-start;
  justify-content:space-between;
  border:1px solid rgba(255,255,255,.08);
  background:
    linear-gradient(180deg, rgba(17,24,39,.98), rgba(15,23,42,.98)),
    linear-gradient(135deg, rgba(59,130,246,.10), rgba(168,85,247,.08));
  box-shadow:0 16px 30px rgba(2,6,23,.34);
  position:relative;
  overflow:hidden;
  scroll-snap-align:start;
  scroll-snap-stop:always;
  transition: transform .08s ease, box-shadow .08s ease, border-color .08s ease;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}
.apkMenuTile:active,
.apkMenuTile.is-pressed{
  transform:scale(.975);
  box-shadow:0 12px 20px rgba(2,6,23,.28);
  border-color:rgba(96,165,250,.24);
}
.apkMenuTile__iconWrap{
  width:42px;
  height:42px;
  border-radius:16px;
  display:grid;
  place-items:center;
  color:#ffffff;
  box-shadow:0 10px 18px rgba(79,70,229,.18);
}
.apkMenuTile__icon{
  font-size:20px;
  line-height:1;
}
.apkMenuTile__label{
  font-size:12px;
  font-weight:950;
  letter-spacing:.2px;
  line-height:1.25;
  color:#ffffff;
  text-shadow:0 2px 8px rgba(0,0,0,.22);
}
.apkMenuTile__meta{
  font-size:10px;
  color:rgba(226,232,240,.64);
  line-height:1.3;
}
.apkMenuTile--off{
  opacity:.90;
}
.apkMenuTile--c1 .apkMenuTile__iconWrap{background:linear-gradient(135deg,#4f46e5,#22d3ee)}
.apkMenuTile--c2 .apkMenuTile__iconWrap{background:linear-gradient(135deg,#f97316,#f43f5e)}
.apkMenuTile--c3 .apkMenuTile__iconWrap{background:linear-gradient(135deg,#06b6d4,#22c55e)}
.apkMenuTile--c4 .apkMenuTile__iconWrap{background:linear-gradient(135deg,#8b5cf6,#3b82f6)}
.apkMenuTile--c5 .apkMenuTile__iconWrap{background:linear-gradient(135deg,#f59e0b,#ef4444)}
.apkMenuTile--c6 .apkMenuTile__iconWrap{background:linear-gradient(135deg,#10b981,#14b8a6)}
.apkQuickRow{
  display:grid;
  grid-template-columns:repeat(2,minmax(0,1fr));
  gap:10px;
  margin-top:4px;
}
.apkQuickCard{
  border-radius:20px;
  padding:14px;
  background:linear-gradient(180deg, rgba(17,24,39,.98), rgba(15,23,42,.96));
  border:1px solid rgba(255,255,255,.08);
  box-shadow:0 14px 24px rgba(2,6,23,.28);
}
.apkQuickCard__label{
  font-size:12px;
  color:rgba(226,232,240,.56);
}
.apkQuickCard__value{
  margin-top:6px;
  font-size:15px;
  font-weight:900;
  color:#ffffff;
}
@media (max-width: 420px){
  .apkBalance__amount{font-size:21px}
  .apkTopbar__actions{gap:8px}
  .apkIconBtn{width:42px; height:42px}
  .apkMenuTile{width:98px; min-height:116px}
}

"""


MAIN_JS = r"""
function qs(sel){return document.querySelector(sel)}
function qsa(sel){return Array.from(document.querySelectorAll(sel))}
function encodeText(s){return encodeURIComponent(s||"")}
async function jsonFetch(url, options={}){
  const res = await fetch(url, {headers: {"Content-Type":"application/json", ...(options.headers||{})}, ...options});
  if(!res.ok) throw new Error("HTTP "+res.status);
  return await res.json();
}

// SALDO topbar polling
(function(){
  const el = qs("#saldoTop");
  const apkEl = qs("#apkSaldoTop");
  const tokenEls = qsa("[data-spin-token-value]");
  if(!el && !apkEl && !tokenEls.length) return;
  async function refresh(){
    try{
      const data = await jsonFetch("/api/user/saldo");
      if(data && data.ok){
        if(el && data.saldo_text){
          el.textContent = data.saldo_text;
        }
        if(apkEl && data.saldo_text){
          apkEl.textContent = data.saldo_text;
        }
        if(tokenEls.length && data.spin_tokens !== undefined && data.spin_tokens !== null){
          tokenEls.forEach(node => {
            node.textContent = String(data.spin_tokens);
          });
        }
      }
    }catch(e){}
  }
  refresh();
  setInterval(refresh, 3000);
})();

// TOPUP selection
(function(){
  const items = qsa(".priceitem");
  if(!items.length) return;
  const nominalEl = qs("#selectedNominal");
  const priceEl = qs("#selectedPrice");
  const stockEl = qs("#selectedStock");
  const nominalInput = qs("#nominalInput");
  const priceInput = qs("#priceInput");
  const productCodeInput = qs("#productCodeInput");
  const customQuantityInput = qs("#customQuantityInput");
  const submitBtn = qs("#submitOrderBtn");
  const orderQtyInput = qs("#orderQtyInput");
  const orderQtyPlus = qs("#orderQtyPlus");
  const orderQtyMinus = qs("#orderQtyMinus");
  const dynamicRobuxItem = qs('.priceitem[data-dynamic="roblox-custom"]');
  const robuxQtyInput = qs("#robuxQtyInput");
  const robuxQtyPlus = qs("#robuxQtyPlus");
  const robuxQtyMinus = qs("#robuxQtyMinus");
  const robuxQtyTotal = qs("#robuxQtyTotal");

  // Promo UI (opsional)
  const promoInput = qs("#promoCodeInput");
  const promoBtn = qs("#applyPromoBtn");
  const promoMsg = qs("#promoMsg");
  const promoPercentEl = qs("#promoPercent");
  const finalPriceEl = qs("#finalPrice");
  const promoHidden = qs("#promoCodeHidden");
  const voucherHidden = qs("#voucherCodeHidden");
  const finalPriceHidden = qs("#finalPriceHidden");
  const voucherCards = qsa("[data-voucher-card]");
  const voucherSelectedMsg = qs("#voucherSelectedMsg");
  const voucherDefaultText = voucherSelectedMsg ? String(voucherSelectedMsg.dataset.defaultText || "Belum ada voucher dipilih.") : "";

  function onlyDigits(s){ return String(s||"").replace(/[^0-9]/g,""); }
  function parseRupiahAny(s){
    const d = onlyDigits(s);
    return d ? parseInt(d, 10) : 0;
  }
  function formatRupiah(n){
    const x = Math.max(0, parseInt(n||0,10) || 0);
    return x.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }
  function clampPositiveInt(value){
    const parsed = parseInt(String(value||"").replace(/[^0-9]/g,""), 10);
    if(!parsed || parsed < 1) return 1;
    return parsed;
  }

  function getOrderQty(){
    if(!orderQtyInput) return 1;
    return clampPositiveInt(orderQtyInput.value);
  }

  function setOrderQty(next){
    if(!orderQtyInput) return;
    orderQtyInput.value = String(Math.max(1, clampPositiveInt(next)));
  }

  function ensureBaseDataset(item){
    if(!item) return;
    if(!item.dataset.baseNominal) item.dataset.baseNominal = String(item.dataset.nominal || "");
    if(!item.dataset.basePrice) item.dataset.basePrice = String(item.dataset.price || "");
  }

  function applyOrderQtyToItem(item){
    if(!item) return;
    ensureBaseDataset(item);
    // Robux fleksibel (roblox custom) tidak memakai qty paket (qty paket tetap 1)
    if(dynamicRobuxItem && item === dynamicRobuxItem){
      if(orderQtyInput){
        orderQtyInput.value = "1";
        orderQtyInput.setAttribute("disabled", "disabled");
      }
      if(orderQtyPlus) orderQtyPlus.setAttribute("disabled", "disabled");
      if(orderQtyMinus) orderQtyMinus.setAttribute("disabled", "disabled");
      return;
    }
    if(orderQtyInput){
      orderQtyInput.removeAttribute("disabled");
    }
    if(orderQtyPlus) orderQtyPlus.removeAttribute("disabled");
    if(orderQtyMinus) orderQtyMinus.removeAttribute("disabled");

    const qty = getOrderQty();
    const baseNominal = String(item.dataset.baseNominal || item.dataset.nominal || "");
    const basePrice = String(item.dataset.basePrice || item.dataset.price || "");
    const baseAmount = parseRupiahAny(basePrice);
    const totalAmount = baseAmount * qty;
    const derivedPrice = baseAmount ? `Rp ${formatRupiah(totalAmount)}` : basePrice;
    const derivedNominal = qty > 1 ? `${qty}x ${baseNominal}` : baseNominal;
    item.dataset.nominal = derivedNominal;
    item.dataset.price = derivedPrice;
  }

  function setPromoMessage(text="", kind="hint"){
    if(!promoMsg) return;
    promoMsg.textContent = text;
    promoMsg.className = kind === "success" ? "toast toast--success" : kind === "error" ? "toast toast--error" : "hint";
  }

  function resetDiscountSummary(){
    if(promoPercentEl) promoPercentEl.textContent = "-";
    if(finalPriceEl) finalPriceEl.textContent = "-";
    if(finalPriceHidden) finalPriceHidden.value = "";
  }

  function clearPromoSelection(options={}){
    const {clearInput=false, clearMessage=true} = options;
    if(promoHidden) promoHidden.value = "";
    if(clearInput && promoInput) promoInput.value = "";
    if(clearMessage) setPromoMessage("", "hint");
  }

  function setVoucherStatus(text){
    if(voucherSelectedMsg) voucherSelectedMsg.textContent = text || voucherDefaultText;
  }

  function clearVoucherSelection(options={}){
    const {clearStatus=true} = options;
    voucherCards.forEach(card => card.classList.remove("is-selected"));
    if(voucherHidden) voucherHidden.value = "";
    if(clearStatus) setVoucherStatus(voucherDefaultText);
  }

  function applyDiscountPreview(data, code, mode, labelText){
    const rawPrice = priceInput ? priceInput.value : "";
    const priceAmount = parseRupiahAny(rawPrice);
    if(!priceAmount){
      resetDiscountSummary();
      return false;
    }
    const normalizedCode = String(code||"").trim().toUpperCase();
    const percent = parseInt(data.nilai_diskon||0,10) || 0;
    const maxDiscountAmount = data.max_discount_amount == null ? null : (parseInt(data.max_discount_amount, 10) || 0);
    let discountAmount = Math.floor(priceAmount * percent / 100);
    if(maxDiscountAmount !== null){
      discountAmount = Math.min(discountAmount, Math.max(0, maxDiscountAmount));
    }
    const finalAmount = Math.max(0, priceAmount - discountAmount);

    if(promoPercentEl) promoPercentEl.textContent = percent + "%";
    if(finalPriceEl) finalPriceEl.textContent = "Rp " + formatRupiah(finalAmount);
    if(finalPriceHidden) finalPriceHidden.value = String(finalAmount);

    if(mode === "voucher"){
      if(voucherHidden) voucherHidden.value = normalizedCode;
      if(promoHidden) promoHidden.value = "";
      setPromoMessage("", "hint");
      setVoucherStatus("Voucher dipilih: " + String(labelText || normalizedCode) + " (" + normalizedCode + ")");
    }else{
      if(promoHidden) promoHidden.value = normalizedCode;
      if(voucherHidden) voucherHidden.value = "";
      clearVoucherSelection({clearStatus:false});
      setVoucherStatus(voucherDefaultText);
      const capNote = maxDiscountAmount !== null ? " Maksimal potongan Rp " + formatRupiah(maxDiscountAmount) + "." : "";
      setPromoMessage("Promo berhasil digunakan. Harga sudah dipotong." + capNote, "success");
    }
    return true;
  }

  async function fetchDiscountData(code){
    const discountCode = String(code||"").trim();
    if(!discountCode) return null;
    return await jsonFetch("/api/promo/check", {method:"POST", body: JSON.stringify({kode_promo: discountCode})});
  }

  async function applyPromo(code, options={}){
    const {silent=false} = options;
    const rawPrice = priceInput ? priceInput.value : "";
    const priceAmount = parseRupiahAny(rawPrice);
    if(!priceAmount){
      if(!silent) setPromoMessage("Pilih nominal dulu sebelum pakai promo.", "error");
      return;
    }
    const promoCode = String(code||"").trim();
    if(!promoCode){
      clearPromoSelection({clearMessage:true});
      if(!(voucherHidden && voucherHidden.value)) resetDiscountSummary();
      return;
    }
    if(!silent) setPromoMessage("Mengecek promo...", "hint");
    try{
      const data = await fetchDiscountData(promoCode);
      if(!data || !data.valid){
        clearPromoSelection({clearMessage:false});
        if(!(voucherHidden && voucherHidden.value)) resetDiscountSummary();
        if(!silent) setPromoMessage((data && data.pesan) ? data.pesan : "Kode promo tidak valid.", "error");
        return;
      }
      if(String(data.discount_source || "") === "voucher"){
        clearPromoSelection({clearMessage:false});
        if(!silent) setPromoMessage("Kode ini voucher. Pilih dari card voucher di bawah.", "error");
        return;
      }
      applyDiscountPreview(data, promoCode, "promo", "");
    }catch(e){
      clearPromoSelection({clearMessage:false});
      if(!(voucherHidden && voucherHidden.value)) resetDiscountSummary();
      if(!silent) setPromoMessage("Gagal cek promo. Coba lagi.", "error");
    }
  }

  async function applyVoucherCard(card, options={}){
    const {silent=false, force=false} = options;
    if(!card) return;
    const voucherCode = String(card.dataset.voucherCode || "").trim().toUpperCase();
    const voucherName = String(card.dataset.voucherName || voucherCode).trim();
    if(!voucherCode){
      clearVoucherSelection();
      if(!(promoHidden && promoHidden.value)) resetDiscountSummary();
      return;
    }
    if(!force && voucherHidden && voucherHidden.value === voucherCode && card.classList.contains("is-selected")){
      clearVoucherSelection();
      if(promoHidden && promoHidden.value){
        applyPromo(promoInput ? promoInput.value : promoHidden.value, {silent:true});
      }else{
        resetDiscountSummary();
      }
      return;
    }
    voucherCards.forEach(x => x.classList.remove("is-selected"));
    card.classList.add("is-selected");
    if(voucherHidden) voucherHidden.value = voucherCode;
    if(promoHidden) promoHidden.value = "";
    setPromoMessage("", "hint");
    setVoucherStatus("Voucher dipilih: " + voucherName + " (" + voucherCode + ")");
    const rawPrice = priceInput ? priceInput.value : "";
    const priceAmount = parseRupiahAny(rawPrice);
    if(!priceAmount){
      resetDiscountSummary();
      return;
    }
    setVoucherStatus("Mengecek voucher...");
    try{
      const data = await fetchDiscountData(voucherCode);
      if(!data || !data.valid || String(data.discount_source || "") !== "voucher"){
        clearVoucherSelection();
        if(!(promoHidden && promoHidden.value)) resetDiscountSummary();
        setVoucherStatus((data && data.pesan) ? data.pesan : "Voucher tidak valid.");
        return;
      }
      clearPromoSelection({clearMessage:true});
      applyDiscountPreview(data, voucherCode, "voucher", voucherName);
    }catch(e){
      clearVoucherSelection();
      if(!(promoHidden && promoHidden.value)) resetDiscountSummary();
      setVoucherStatus("Gagal cek voucher. Coba lagi.");
    }
  }

  function reapplyActiveDiscount(){
    const selectedVoucher = voucherCards.find(card => (voucherHidden && voucherHidden.value) && String(card.dataset.voucherCode || "").trim().toUpperCase() === String(voucherHidden.value || "").trim().toUpperCase());
    if(selectedVoucher){
      applyVoucherCard(selectedVoucher, {silent:true, force:true});
      return;
    }
    const activePromo = promoHidden && promoHidden.value ? promoHidden.value : (promoInput ? String(promoInput.value||"").trim() : "");
    if(activePromo){
      applyPromo(activePromo, {silent:true});
      return;
    }
    resetDiscountSummary();
  }

  function syncRobuxDynamic(reapplyDiscount=false){
    if(!dynamicRobuxItem || !robuxQtyInput) return;
    const qty = clampPositiveInt(robuxQtyInput.value);
    const unitPrice = parseInt(dynamicRobuxItem.dataset.unitPrice||"0", 10) || 0;
    const serviceFee = parseInt(dynamicRobuxItem.dataset.serviceFee||"0", 10) || 0;
    const total = (qty * unitPrice) + serviceFee;
    const robux5HariPasang = qs("#robux5HariPasang");
    const robux5HariHint = qs("#robux5HariHint");
    const fmtID = new Intl.NumberFormat("id-ID");
    const mustSet = Math.ceil(qty * 10 / 7); // ceil(qty/0.7) = ceil(qty*10/7)
    robuxQtyInput.value = String(qty);
    if(customQuantityInput) customQuantityInput.value = String(qty);
    // qty paket untuk robux fleksibel harus selalu 1
    if(orderQtyInput){
      orderQtyInput.value = "1";
      orderQtyInput.setAttribute("disabled", "disabled");
    }
    if(orderQtyPlus) orderQtyPlus.setAttribute("disabled", "disabled");
    if(orderQtyMinus) orderQtyMinus.setAttribute("disabled", "disabled");
    dynamicRobuxItem.dataset.nominal = `${qty} Robux`;
    dynamicRobuxItem.dataset.price = `Rp ${formatRupiah(total)}`;
    const dynNominal = dynamicRobuxItem.querySelector("[data-dynamic-nominal]");
    const dynPrice = dynamicRobuxItem.querySelector("[data-dynamic-price]");
    if(dynNominal){
      // Jika mode Roblox 5 hari aktif, tampilkan info pajak 30% (pasang GamePass) langsung di nominal
      if(robux5HariHint){
        dynNominal.textContent = `Terima ${fmtID.format(qty)} RBX → Pasang ${fmtID.format(mustSet)} RBX`;
      }else{
        dynNominal.textContent = `${qty} Robux`;
      }
    }
    if(dynPrice) dynPrice.textContent = `Rp ${formatRupiah(total)}`;
    if(robuxQtyTotal) robuxQtyTotal.textContent = `Rp ${formatRupiah(total)}`;
    if(robux5HariPasang) robux5HariPasang.textContent = `${fmtID.format(mustSet)} RBX`;
    if(robux5HariHint) robux5HariHint.textContent = `Mau terima ${fmtID.format(qty)} RBX → Pasang di GamePass = ${fmtID.format(mustSet)} RBX (+30% pajak Roblox)`;
    if(dynamicRobuxItem.classList.contains("is-selected")){
      if(nominalEl) nominalEl.textContent = dynamicRobuxItem.dataset.nominal;
      if(priceEl) priceEl.textContent = dynamicRobuxItem.dataset.price;
      if(nominalInput) nominalInput.value = dynamicRobuxItem.dataset.nominal;
      if(priceInput) priceInput.value = dynamicRobuxItem.dataset.price;
      if(productCodeInput) productCodeInput.value = dynamicRobuxItem.dataset.code || "";
      if(submitBtn) submitBtn.disabled = false;
      if(reapplyDiscount){
        reapplyActiveDiscount();
      }else{
        resetDiscountSummary();
      }
    }
  }

  function select(item, reapplyDiscountForDynamic=false){
    items.forEach(x=>x.classList.remove("is-selected"));
    item.classList.add("is-selected");
    if(dynamicRobuxItem && item === dynamicRobuxItem){
      // Mode roblox dynamic: update nominal/price + optional reapply diskon
      syncRobuxDynamic(!!reapplyDiscountForDynamic);
      if(stockEl && item.dataset.stock) stockEl.textContent = item.dataset.stock;
      if(productCodeInput) productCodeInput.value = item.dataset.code || "";
      if(submitBtn) submitBtn.disabled = false;
      return;
    }
    // Terapkan qty paket (mau berapa) ke item fixed
    applyOrderQtyToItem(item);
    if(nominalEl) nominalEl.textContent = item.dataset.nominal;
    if(priceEl) priceEl.textContent = item.dataset.price;
    if(nominalInput) nominalInput.value = item.dataset.nominal;
    if(priceInput) priceInput.value = item.dataset.price;
    if(customQuantityInput) customQuantityInput.value = "";
    if(stockEl && item.dataset.stock) stockEl.textContent = item.dataset.stock;
    if(productCodeInput) productCodeInput.value = item.dataset.code || "";
    if(submitBtn) submitBtn.disabled = false;
    reapplyActiveDiscount();
  }
  items.forEach(it => it.addEventListener("click", ()=>select(it)));

  function applyOrderQtyToSelected(){
    const selected = items.find(x => x.classList.contains("is-selected"));
    if(!selected) return;
    if(dynamicRobuxItem && selected === dynamicRobuxItem){
      // sudah di-handle oleh syncRobuxDynamic
      return;
    }
    applyOrderQtyToItem(selected);
    if(nominalEl) nominalEl.textContent = selected.dataset.nominal;
    if(priceEl) priceEl.textContent = selected.dataset.price;
    if(nominalInput) nominalInput.value = selected.dataset.nominal;
    if(priceInput) priceInput.value = selected.dataset.price;
    if(submitBtn) submitBtn.disabled = false;
    reapplyActiveDiscount();
  }

  if(orderQtyPlus){
    orderQtyPlus.addEventListener("click", ()=>{
      setOrderQty(getOrderQty() + 1);
      applyOrderQtyToSelected();
    });
  }
  if(orderQtyMinus){
    orderQtyMinus.addEventListener("click", ()=>{
      setOrderQty(Math.max(1, getOrderQty() - 1));
      applyOrderQtyToSelected();
    });
  }
  if(orderQtyInput){
    orderQtyInput.addEventListener("input", applyOrderQtyToSelected);
    orderQtyInput.addEventListener("blur", applyOrderQtyToSelected);
  }

  if(robuxQtyPlus){
    robuxQtyPlus.addEventListener("click", ()=>{
      if(!robuxQtyInput) return;
      robuxQtyInput.value = String(clampPositiveInt(robuxQtyInput.value) + 1);
      // Jika ini mode Roblox 5 hari, otomatis pilih item "1 Robux Fleksibel" saat user tekan +
      const autoSelect = !!qs("#robux5HariHint");
      if(autoSelect && dynamicRobuxItem){
        select(dynamicRobuxItem, true);
      }else{
        syncRobuxDynamic(true);
      }
    });
  }
  if(robuxQtyMinus){
    robuxQtyMinus.addEventListener("click", ()=>{
      if(!robuxQtyInput) return;
      robuxQtyInput.value = String(Math.max(1, clampPositiveInt(robuxQtyInput.value) - 1));
      const autoSelect = !!qs("#robux5HariHint");
      if(autoSelect && dynamicRobuxItem){
        select(dynamicRobuxItem, true);
      }else{
        syncRobuxDynamic(true);
      }
    });
  }
  if(robuxQtyInput){
    robuxQtyInput.addEventListener("input", ()=>{
      const autoSelect = !!qs("#robux5HariHint");
      if(autoSelect && dynamicRobuxItem){
        select(dynamicRobuxItem, true);
      }else{
        syncRobuxDynamic(true);
      }
    });
    robuxQtyInput.addEventListener("blur", ()=>{
      const autoSelect = !!qs("#robux5HariHint");
      if(autoSelect && dynamicRobuxItem){
        select(dynamicRobuxItem, true);
      }else{
        syncRobuxDynamic(true);
      }
    });
    syncRobuxDynamic(false);
  }

  if(promoBtn && promoInput){
    promoBtn.addEventListener("click", (e)=>{
      e.preventDefault();
      applyPromo(promoInput.value);
    });
  }
  if(promoInput){
    let t = null;
    promoInput.addEventListener("input", ()=>{
      if(t) clearTimeout(t);
      t = setTimeout(()=>applyPromo(promoInput.value), 650);
    });
  }
  voucherCards.forEach(card => card.addEventListener("click", ()=>applyVoucherCard(card)));
  const preselectedVoucher = voucherCards.find(card => card.dataset.preselected === "1");
  if(preselectedVoucher){
    applyVoucherCard(preselectedVoucher, {silent:true, force:true});
  }
})();

(function(){
  const typeSelect = qs("[data-redeem-type]");
  const valueInput = qs("[data-redeem-value]");
  const valueLabel = qs("#redeemValueLabel");
  const valueHint = qs("#redeemValueHint");
  const rewardNameInput = qs("[data-redeem-reward-name]");
  if(!typeSelect || !valueInput || !valueLabel || !valueHint) return;

  function syncRedeemVoucherForm(){
    const isDiscount = String(typeSelect.value||"") === "discount";
    valueLabel.textContent = isDiscount ? "Nilai Diskon (%)" : "Nilai Saldo";
    valueInput.placeholder = isDiscount ? "Contoh: 5 atau 5%" : "Contoh: 1000 atau 25.000";
    valueHint.textContent = isDiscount
      ? "Untuk voucher diskon, isi angka persen. Tanda % boleh diketik."
      : "Untuk saldo S+, isi nominal rupiah. Titik, koma, atau Rp akan dibersihkan otomatis.";
    if(rewardNameInput && !String(rewardNameInput.value||"").trim()){
      rewardNameInput.placeholder = isDiscount
        ? "Kosongkan untuk label otomatis, mis. Voucher 5%"
        : "Kosongkan untuk label otomatis, mis. S+1000";
    }
  }

  typeSelect.addEventListener("change", syncRedeemVoucherForm);
  syncRedeemVoucherForm();
})();

// USER orders polling + WA redirect
(function(){
  const table = qs("#ordersTable");
  if(!table) return;

  function applyRowState(row){
    const status = row.dataset.status;
    const waSent = row.dataset.waSent === "1";
    const actions = row.querySelector(".actions");
    if(!actions) return;
    const waitEl = actions.querySelector(".wait");
    const btnWrap = actions.querySelector(".wa-actions");
    const confirmWrap = actions.querySelector(".confirm-actions");
    const doneNote = actions.querySelector(".done-note");

    if(doneNote){
      if(["sent", "done_wait", "done"].includes(status)){
        doneNote.classList.remove("is-hidden");
      }else{
        doneNote.classList.add("is-hidden");
      }
    }

    if(status === "done_wait"){
      if(confirmWrap) confirmWrap.classList.remove("is-hidden");
      if(btnWrap) btnWrap.classList.add("is-hidden");
      if(waitEl) waitEl.classList.add("is-hidden");
      return;
    }

    if(status === "ready" && !waSent){
      if(btnWrap) btnWrap.classList.remove("is-hidden");
      if(waitEl) waitEl.classList.add("is-hidden");
      if(confirmWrap) confirmWrap.classList.add("is-hidden");
    }else{
      if(btnWrap) btnWrap.classList.add("is-hidden");
      if(waitEl) waitEl.classList.remove("is-hidden");
      if(confirmWrap) confirmWrap.classList.add("is-hidden");
    }
  }

  // setup initial rows
  qsa("#ordersTable tbody tr").forEach(applyRowState);

  function buildWaMessageFromRow(row){
    const service = row.dataset.game || "-";
    const nominal = row.dataset.nominal || "-";
    const price = row.dataset.price || "-";
    const gid = row.dataset.gameId || "-";
    const gname = row.dataset.gameAccount || "-";
    return `Halo Admin NEXUS STORE, saya mau follow up pesanan ${service}: ${nominal}, Harga: ${price}, Detail: ${gid}, Data Akun: ${gname}`;
  }

  table.addEventListener("click", async (e)=>{
    const btn = e.target.closest("a[data-wa-target]");
    const confirmBtn = e.target.closest("button[data-user-action='confirm-done']");
    if(!btn && !confirmBtn) return;

    const row = e.target.closest("tr[data-order-id]");
    if(!row) return;
    const orderId = row.dataset.orderId;

    if(confirmBtn){
      e.preventDefault();
      confirmBtn.disabled = true;
      confirmBtn.textContent = "Memproses...";
      try{
        await jsonFetch(`/api/user/order/${orderId}/confirm-done`, {method:"POST"});
      }catch(err){
        alert("Gagal konfirmasi. Coba lagi.");
      }
      await refresh(true);
      return;
    }

    e.preventDefault();
    const target = btn.dataset.waTarget;
    const links = window.NXS_WA_LINKS || [];
    const wa = (target === "1") ? links[0] : links[1];
    if(!wa) return;

    const url = `${wa}?text=${encodeText(buildWaMessageFromRow(row))}`;
    try{
      await fetch(`/api/user/order/${orderId}/mark-wa-sent`, {method:"POST"});
      row.dataset.waSent = "1";
      applyRowState(row);
    }catch(e){}
    window.location.href = url;
  });

  async function refresh(rebuild=false){
    let data;
    try{ data = await jsonFetch("/api/user/orders"); }catch(e){ return; }

    // Rebuild rows penuh agar status terbaru langsung ikut tampil
    if(rebuild){
      const tbody = table.querySelector("tbody");
      if(!tbody) return;
      const esc = (s)=>String(s||"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#039;");
      tbody.innerHTML = data.map(o=>{
        const confirmHtml = (o.status === "done_wait")
          ? `<div class="rowactions confirm-actions"><button class="btn btn--small btn--primary" data-user-action="confirm-done">Konfirmasi Selesai</button></div>`
          : `<div class="rowactions confirm-actions is-hidden"><button class="btn btn--small btn--primary" data-user-action="confirm-done">Konfirmasi Selesai</button></div>`;
        return `
          <tr data-order-id="${o.id}" data-status="${esc(o.status)}" data-wa-sent="${o.wa_sent?1:0}" data-game="${esc(o.game)}" data-nominal="${esc(o.nominal)}" data-price="${esc(o.price_text)}" data-game-id="${esc(o.game_id_display)}" data-game-account="${esc(o.game_account_name_display)}">
            <td>#${o.id}</td>
            <td class="cell-service">${esc(o.game)}</td>
            <td class="cell-nominal">${esc(o.nominal)}</td>
            <td class="cell-price">${esc(o.price_text)}</td>
            <td class="cell-detail">${esc(o.game_id_display)}</td>
            <td class="cell-account">${esc(o.game_account_name_display)}</td>
            <td class="status">${esc(o.status_label)}</td>
            <td class="actions">
              <div class="rowactions wa-actions is-hidden">
                <a class="btn btn--small btn--primary" href="#" data-wa-target="1">Admin 1</a>
                <a class="btn btn--small btn--ghost" href="#" data-wa-target="2">Admin 2</a>
              </div>
              ${confirmHtml}
              <div class="muted small done-note is-hidden">Mohon kirim SS diamond/barang masuk dan ketik DONE ke nomor yang tersedia agar membantu kami cepat berkembang 🙏🙏</div>
              <div class="muted small wait">Tunggu / selesai</div>
            </td>
          </tr>
        `;
      }).join("");
      qsa("#ordersTable tbody tr").forEach(applyRowState);
      return;
    }

    // Hapus row yang sudah tidak ada (mis. dihapus admin)
    const liveIds = new Set(data.map(o=>String(o.id)));
    qsa("#ordersTable tbody tr").forEach(r=>{
      if(!liveIds.has(String(r.dataset.orderId))) r.remove();
    });

    for(const o of data){
      const row = table.querySelector(`tr[data-order-id="${o.id}"]`);
      if(row){
        row.dataset.status = o.status;
        row.dataset.waSent = String(o.wa_sent ? 1 : 0);
        row.dataset.game = o.game || "";
        row.dataset.nominal = o.nominal || "";
        row.dataset.price = o.price_text || "";
        row.dataset.gameId = o.game_id_display || "";
        row.dataset.gameAccount = o.game_account_name_display || "";
        const serviceCell = row.querySelector(".cell-service");
        const nominalCell = row.querySelector(".cell-nominal");
        const priceCell = row.querySelector(".cell-price");
        const detailCell = row.querySelector(".cell-detail");
        const accountCell = row.querySelector(".cell-account");
        if(serviceCell) serviceCell.textContent = o.game || "-";
        if(nominalCell) nominalCell.textContent = o.nominal || "-";
        if(priceCell) priceCell.textContent = o.price_text || "-";
        if(detailCell) detailCell.textContent = o.game_id_display || "-";
        if(accountCell) accountCell.textContent = o.game_account_name_display || "-";
        const statusCell = row.querySelector(".status");
        if(statusCell) statusCell.textContent = o.status_label;
        applyRowState(row);
      }
    }
  }

  refresh();
  setInterval(refresh, 3500);
})();

// ADMIN realtime
(function(){
  const table = qs("#adminOrdersTable");
  if(!table) return;

  let statuses = null;
  const accountDrafts = new Map();
  async function ensureStatuses(){
    if(statuses) return statuses;
    try{ statuses = await jsonFetch("/api/statuses"); }catch(e){ statuses = []; }
    return statuses;
  }

  function escapeHtml(s){
    return String(s||"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#039;");
  }

  function renderRow(o){
    const opts = (statuses||[]).map(s=>{
      const sel = (s.value===o.status) ? "selected" : "";
      return `<option value="${s.value}" ${sel}>${escapeHtml(s.label)}</option>`;
    }).join("");
    const draftValue = accountDrafts.has(String(o.id))
      ? accountDrafts.get(String(o.id))
      : (o.game_account_name || "");
    const accountEditor = o.is_premium
      ? `
          <div class="stack" style="gap:8px">
            <input class="input" type="text" data-action="account-data" value="${escapeHtml(draftValue)}" placeholder="Isi data akun untuk buyer" />
            <button class="btn btn--small btn--primary" type="button" data-action="save-account">Simpan Data Akun</button>
            <div class="hint" style="margin-top:0">User akan lihat data ini di riwayat transaksi.</div>
          </div>
        `
      : escapeHtml(o.game_account_name_display);

    return `
      <tr data-order-id="${o.id}">
        <td>#${o.id}</td>
        <td>${escapeHtml(o.display_name)} <span class="muted">(@${escapeHtml(o.username)})</span></td>
        <td>${escapeHtml(o.game)}</td>
        <td>${escapeHtml(o.nominal)}</td>
        <td>${escapeHtml(o.price_text)}</td>
        <td>${escapeHtml(o.game_id_display)}</td>
        <td>${accountEditor}</td>
        <td class="status">${escapeHtml(o.status_label)}</td>
        <td class="actions">
          <div class="rowactions">
            <button class="btn btn--small btn--primary" data-action="accept">Terima</button>
            <button class="btn btn--small btn--ghost" data-action="reject">Tolak</button>
            <button class="btn btn--small btn--ghost" data-action="finish">Konfirmasi Selesai</button>
            <button class="btn btn--small btn--danger" data-action="delete">Hapus</button>
          </div>
          <div class="rowactions rowactions--select">
            <select class="select" data-action="set-status">${opts}</select>
          </div>
        </td>
      </tr>
    `;
  }

  async function refresh(){
    const editingInput = table.querySelector('input[data-action="account-data"]:focus');
    if(editingInput) return;
    await ensureStatuses();
    let data;
    try{ data = await jsonFetch("/api/admin/orders"); }catch(e){ return; }
    const tbody = table.querySelector("tbody");
    if(!tbody) return;
    tbody.innerHTML = data.map(renderRow).join("");
  }

  async function setStatus(orderId, status){
    await jsonFetch(`/api/admin/order/${orderId}/status`, {method:"POST", body: JSON.stringify({status})});
  }
  async function deleteOrder(orderId){
    await jsonFetch(`/api/admin/order/${orderId}/delete`, {method:"POST"});
  }
  async function saveAccountData(orderId, accountData){
    await jsonFetch(`/api/admin/order/${orderId}/account-data`, {
      method:"POST",
      body: JSON.stringify({account_data: accountData})
    });
  }

  table.addEventListener("click", async (e)=>{
    const btn = e.target.closest("button[data-action]");
    if(!btn) return;
    const tr = btn.closest("tr[data-order-id]");
    if(!tr) return;
    const orderId = tr.dataset.orderId;
    try{
      if(btn.dataset.action === "save-account"){
        const input = tr.querySelector('input[data-action="account-data"]');
        const value = input ? input.value : "";
        await saveAccountData(orderId, value);
        accountDrafts.delete(String(orderId));
      }
      if(btn.dataset.action === "accept") await setStatus(orderId, "ready");
      if(btn.dataset.action === "reject") await setStatus(orderId, "canceled");
      if(btn.dataset.action === "finish") await setStatus(orderId, "done_wait");
      if(btn.dataset.action === "delete") await deleteOrder(orderId);
      await refresh();
    }catch(err){
      alert("Aksi gagal. Coba lagi.");
    }
  });

  table.addEventListener("change", async (e)=>{
    const sel = e.target.closest('select[data-action="set-status"]');
    if(!sel) return;
    const tr = sel.closest("tr[data-order-id]");
    if(!tr) return;
    const orderId = tr.dataset.orderId;
    try{
      await setStatus(orderId, sel.value);
      await refresh();
    }catch(err){
      alert("Gagal ubah status.");
    }
  });

  table.addEventListener("input", (e)=>{
    const input = e.target.closest('input[data-action="account-data"]');
    if(!input) return;
    const tr = input.closest("tr[data-order-id]");
    if(!tr) return;
    accountDrafts.set(String(tr.dataset.orderId), input.value);
  });

  refresh();
  setInterval(refresh, 3000);
})();

// ADMIN deposits (konfirmasi / batalkan)
(function(){
  const table = qs("#adminDepositsTable");
  if(!table) return;

  function escapeHtml(s){
    return String(s||"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#039;");
  }

  function renderRow(d){
    return `
      <tr data-deposit-id="${d.id}">
        <td>#${d.id}</td>
        <td>@${escapeHtml(d.username)}</td>
        <td>
          <div><b>Rp ${escapeHtml(d.nominal_text)}</b></div>
          <div class="muted">Biaya admin ${escapeHtml(d.admin_fee_percent)}%: Rp ${escapeHtml(d.admin_fee_text)}</div>
          <div class="muted">Total bayar: Rp ${escapeHtml(d.total_transfer_text)}</div>
        </td>
        <td class="muted">${escapeHtml(d.waktu||"-")}</td>
        <td>${escapeHtml(d.status||"-")}</td>
        <td class="actions">
          <div class="rowactions">
            <button class="btn btn--small btn--primary" data-action="confirm-deposit">Konfirmasi</button>
            <button class="btn btn--small btn--danger" data-action="reject-deposit">Batalkan</button>
          </div>
        </td>
      </tr>
    `;
  }

  async function refresh(){
    let data;
    try{ data = await jsonFetch("/api/admin/deposits"); }catch(e){ return; }
    const tbody = table.querySelector("tbody");
    if(!tbody) return;
    tbody.innerHTML = (data||[]).map(renderRow).join("");
  }

  async function confirmDeposit(depositId){
    await jsonFetch(`/api/admin/deposit/${depositId}/confirm`, {method:"POST"});
  }
  async function rejectDeposit(depositId, reason){
    await jsonFetch(`/api/admin/deposit/${depositId}/reject`, {method:"POST", body: JSON.stringify({reason})});
  }

  table.addEventListener("click", async (e)=>{
    const btn = e.target.closest("button[data-action]");
    if(!btn) return;
    const tr = btn.closest("tr[data-deposit-id]");
    if(!tr) return;
    const depositId = tr.dataset.depositId;
    try{
      if(btn.dataset.action === "confirm-deposit"){
        if(!confirm("Konfirmasi deposit ini? Saldo user akan bertambah.")) return;
        await confirmDeposit(depositId);
      }
      if(btn.dataset.action === "reject-deposit"){
        const reason = prompt("Alasan pembatalan deposit:", "Dibatalkan admin");
        if(reason === null) return;
        await rejectDeposit(depositId, String(reason||"Dibatalkan admin"));
      }
      await refresh();
    }catch(err){
      alert("Aksi deposit gagal. Coba lagi.");
    }
  });

  refresh();
  setInterval(refresh, 3000);
})();

// UI FX: ripple klik + reveal saat scroll (biar kerasa "keren")
(function(){
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Ripple effect untuk tombol
  document.addEventListener("click", (e)=>{
    const btn = e.target.closest(".btn, .apkMenuTile, .apkNavItem, .apkIconBtn");
    if(!btn || reduceMotion) return;
    const rect = btn.getBoundingClientRect();
    const size = Math.max(rect.width, rect.height);
    const x = e.clientX - rect.left - size/2;
    const y = e.clientY - rect.top - size/2;
    const span = document.createElement("span");
    span.className = "ripple";
    span.style.width = span.style.height = size + "px";
    span.style.left = x + "px";
    span.style.top = y + "px";
    btn.appendChild(span);
    setTimeout(()=>span.remove(), 260);
  }, {passive:true});

  const pressSelector = ".apkMenuTile, .apkNavItem, .apkIconBtn";
  document.addEventListener("touchstart", (e)=>{
    const btn = e.target.closest(pressSelector);
    if(!btn) return;
    btn.classList.add("is-pressed");
  }, {passive:true});
  ["touchend","touchcancel"].forEach((eventName)=>{
    document.addEventListener(eventName, (e)=>{
      const btn = e.target.closest(pressSelector);
      if(!btn) return;
      btn.classList.remove("is-pressed");
    }, {passive:true});
  });

  // Reveal animation untuk card / list item
  const targets = [
    ...qsa(".card"),
    ...qsa(".priceitem"),
    ...qsa(".toast"),
  ];
  if(!targets.length || reduceMotion) return;
  targets.forEach(el => el.classList.add("reveal"));

  const io = new IntersectionObserver((entries)=>{
    for(const ent of entries){
      if(ent.isIntersecting){
        ent.target.classList.add("is-in");
        io.unobserve(ent.target);
      }
    }
  }, {threshold: 0.12});

  targets.forEach(el => io.observe(el));
})();

// Bedakan gesture swipe dan klik pada menu horizontal APK
(function(){
  const rows = qsa(".apkMenuRow");
  if(!rows.length) return;
  const dragThreshold = 14;
  const moveThreshold = 8;
  const blockDelay = 650;

  rows.forEach((row)=>{
    let startX = 0;
    let startY = 0;
    let startScrollLeft = 0;
    let pointerDown = false;
    let dragging = false;
    let moved = false;

    const resetDraggingVisual = ()=>{
      row.classList.remove("is-dragging");
    };

    row.addEventListener("touchstart", (e)=>{
      const touch = e.touches && e.touches[0];
      if(!touch) return;
      pointerDown = true;
      dragging = false;
      moved = false;
      startX = touch.clientX;
      startY = touch.clientY;
      startScrollLeft = row.scrollLeft;
      row.dataset.touchStartX = String(startX);
      row.dataset.touchStartY = String(startY);
      row.dataset.touchStartScrollLeft = String(startScrollLeft);
      row.dataset.skipNavUntil = "0";
      resetDraggingVisual();
    }, {passive:true});

    row.addEventListener("touchmove", (e)=>{
      if(!pointerDown) return;
      const touch = e.touches && e.touches[0];
      if(!touch) return;
      const deltaX = touch.clientX - startX;
      const deltaY = touch.clientY - startY;
      if(Math.abs(deltaX) > moveThreshold || Math.abs(deltaY) > moveThreshold){
        moved = true;
      }
      if(Math.abs(deltaX) > dragThreshold && Math.abs(deltaX) > Math.abs(deltaY)){
        dragging = true;
        row.classList.add("is-dragging");
        row.scrollLeft = startScrollLeft - deltaX;
        row.dataset.skipNavUntil = String(Date.now() + blockDelay);
        const pressedTile = e.target.closest(".apkMenuTile");
        if(pressedTile) pressedTile.classList.remove("is-pressed");
        e.preventDefault();
      }
    }, {passive:false});

    const finishTouch = (e)=>{
      const touch = e.changedTouches && e.changedTouches[0];
      const endX = touch ? touch.clientX : startX;
      const endY = touch ? touch.clientY : startY;
      const totalX = Math.abs(endX - startX);
      const totalY = Math.abs(endY - startY);
      const scrolledDistance = Math.abs(row.scrollLeft - startScrollLeft);
      const shouldBlockNav = dragging || moved || totalX > moveThreshold || totalY > moveThreshold || scrolledDistance > 6;

      if(shouldBlockNav){
        row.dataset.skipNavUntil = String(Date.now() + blockDelay);
      }
      if(dragging || scrolledDistance > 6){
        setTimeout(resetDraggingVisual, 160);
      }else{
        resetDraggingVisual();
      }
      pointerDown = false;
      dragging = false;
      moved = false;
    };

    row.addEventListener("touchend", finishTouch, {passive:true});
    row.addEventListener("touchcancel", finishTouch, {passive:true});

    row.addEventListener("click", (e)=>{
      const link = e.target.closest("a[data-fast-nav='1']");
      if(!link) return;
      const skipUntil = Number(row.dataset.skipNavUntil || 0);
      if(skipUntil > Date.now()){
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);
  });
})();

// Fast nav untuk WebView / APK supaya tap menu terasa lebih responsif
(function(){
  const selector = "a[data-fast-nav='1']";
  let touchNavigating = false;

  document.addEventListener("touchend", (e)=>{
    const link = e.target.closest(selector);
    if(!link || !link.href) return;
    const swipeRow = link.closest(".apkMenuRow");
    if(swipeRow){
      const touch = e.changedTouches && e.changedTouches[0];
      const startX = Number(swipeRow.dataset.touchStartX || 0);
      const startY = Number(swipeRow.dataset.touchStartY || 0);
      const startScrollLeft = Number(swipeRow.dataset.touchStartScrollLeft || swipeRow.scrollLeft || 0);
      const movedX = touch ? Math.abs(touch.clientX - startX) : 0;
      const movedY = touch ? Math.abs(touch.clientY - startY) : 0;
      const scrolledDistance = Math.abs(swipeRow.scrollLeft - startScrollLeft);
      const skipUntil = Number(swipeRow.dataset.skipNavUntil || 0);
      if(skipUntil > Date.now() || movedX > 8 || movedY > 8 || scrolledDistance > 6 || swipeRow.classList.contains("is-dragging")){
        e.preventDefault();
        return;
      }
    }
    touchNavigating = true;
    window.location.href = link.href;
    e.preventDefault();
    setTimeout(()=>{ touchNavigating = false; }, 700);
  }, {passive:false});

  document.addEventListener("click", (e)=>{
    const link = e.target.closest(selector);
    if(!link) return;
    if(touchNavigating){
      e.preventDefault();
    }
  }, true);
})();
"""


TEMPLATES = {
    "base.html": """<!doctype html>
<html lang="id">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{% block title %}NEXUS STORE{% endblock %}</title>
    <link rel="stylesheet" href="{{ url_for('style_css') }}" />
    <script defer src="{{ url_for('main_js') }}"></script>
    <style>
      .has-bg-video .fx--scan,
      .has-bg-video .fx--stars,
      .has-bg-video .fx--blobs{
        display:none;
      }
      .has-bg-video .bgmedia__veil{
        background: linear-gradient(180deg, rgba(7,2,15,.46), rgba(11,7,22,.54));
      }
      .banOverlay{
        position:fixed; inset:0; z-index:99999; display:flex; align-items:center; justify-content:center;
        padding:24px; background:
          radial-gradient(circle at center, rgba(255,32,32,.28) 0%, rgba(130,0,0,.55) 28%, rgba(20,0,0,.88) 62%, rgba(0,0,0,.96) 100%);
        backdrop-filter: blur(10px) saturate(1.2);
        animation: banAlarmBg 1.15s ease-in-out infinite;
      }
      .banOverlay__panel{
        width:min(920px, 100%); border:2px solid rgba(255,92,92,.92); border-radius:28px;
        padding:38px 30px; text-align:center; color:#fff5f5;
        background: linear-gradient(180deg, rgba(64,0,0,.82), rgba(18,0,0,.94));
        box-shadow: 0 0 30px rgba(255,0,0,.34), 0 0 80px rgba(255,0,0,.26), inset 0 0 42px rgba(255,140,140,.14);
      }
      .banOverlay__alarm{
        width:104px; height:104px; margin:0 auto 18px; border-radius:999px;
        background: radial-gradient(circle, rgba(255,245,245,.98) 0%, rgba(255,120,120,.95) 16%, rgba(255,28,28,.92) 42%, rgba(130,0,0,.88) 72%, rgba(40,0,0,.98) 100%);
        box-shadow: 0 0 22px rgba(255,90,90,.9), 0 0 75px rgba(255,0,0,.82);
        animation: banAlarmLamp .75s ease-in-out infinite;
      }
      .banOverlay__title{
        margin:0; color:#ff3b3b; font-size:clamp(34px, 7vw, 82px); line-height:1.02; font-weight:1000; letter-spacing:2px;
        text-transform:uppercase; text-shadow:0 0 6px rgba(255,255,255,.18), 0 0 22px rgba(255,77,77,.95), 0 0 52px rgba(255,0,0,.72);
        animation: banAlarmText .9s ease-in-out infinite;
      }
      .banOverlay__message{
        margin:16px auto 0; max-width:700px; font-size:clamp(16px, 2.3vw, 24px); line-height:1.7; color:#ffe2e2; font-weight:800;
      }
      .banOverlay__note{
        margin-top:12px; color:rgba(255,222,222,.84); font-size:13px; letter-spacing:.7px; text-transform:uppercase;
      }
      @keyframes banAlarmBg{
        0%, 100%{opacity:.9}
        50%{opacity:1}
      }
      @keyframes banAlarmLamp{
        0%, 100%{transform:scale(.96); opacity:.48}
        50%{transform:scale(1.08); opacity:1}
      }
      @keyframes banAlarmText{
        0%, 100%{opacity:.72; transform:scale(.99)}
        50%{opacity:1; transform:scale(1.01)}
      }
    </style>
  </head>
  <body class="bg {% if background_media and background_media.kind == 'video' %}has-bg-video{% endif %}{% if is_apk %} apk{% endif %}">
    {% if is_apk %}
      <div class="apkShell">
        <header class="apkTopbar">
          <div class="apkTopbar__row">
            <div class="apkBalance" aria-label="Saldo">
              <div class="apkBalance__label">Saldo</div>
              <div class="apkBalance__amount">
                {% if is_logged_in %}
                  {% if is_admin %}
                    <span id="apkSaldoTop">∞</span>
                  {% else %}
                    Rp <span id="apkSaldoTop">{{ saldo_text }}</span>
                  {% endif %}
                {% else %}
                  Rp <span id="apkSaldoTop">0</span>
                {% endif %}
              </div>
              {% if is_logged_in %}
                <div class="apkBalance__sub">🎟️ {{ spin_token_name }}: <span data-spin-token-value>{{ spin_tokens }}</span></div>
              {% endif %}
            </div>
            <div class="apkTopbar__actions">
              {% if is_logged_in %}
                <a class="apkIconBtn" href="{{ url_for('profile') }}" aria-label="Profil" data-fast-nav="1">👤</a>
                <a class="apkIconBtn" href="{{ url_for('orders') }}" aria-label="Notifikasi" data-fast-nav="1">🔔</a>
              {% else %}
                <a class="apkIconBtn" href="{{ url_for('login') }}" aria-label="Login" data-fast-nav="1">🔑</a>
              {% endif %}
            </div>
          </div>
        </header>
    {% else %}
      {% if background_media %}
        <div class="bgmedia" aria-hidden="true">
          {% if background_media.kind == "video" %}
            <video class="bgmedia__video" autoplay loop muted playsinline webkit-playsinline="true" preload="auto">
              <source src="{{ url_for('uploaded_file', filename=background_media.filename) }}" type="{{ background_media.mime }}" />
            </video>
          {% elif background_media.kind == "image" %}
            <div class="bgmedia__image" style="background-image:url('{{ url_for('uploaded_file', filename=background_media.filename) }}')"></div>
          {% endif %}
          <div class="bgmedia__veil"></div>
        </div>
      {% endif %}
      <div class="fx fx--blobs" aria-hidden="true">
        <span class="blob b1"></span>
        <span class="blob b2"></span>
        <span class="blob b3"></span>
      </div>
      <div class="fx fx--stars" aria-hidden="true"></div>
      <div class="fx fx--scan" aria-hidden="true"></div>
      <header class="header">
        <div class="container header__inner">
          <a class="brand" href="{{ url_for('landing') }}">
            <div class="brand__logo">
              <span class="bolt" aria-hidden="true">⚡</span>
              <span class="brand__logoText">NXS</span>
            </div>
            <div class="brand__text">
              <div class="brand__topline">
                <div class="brand__name">NEXUS STORE</div>
                  {% if is_logged_in %}
                  <div class="saldoBadge" aria-label="Saldo">
                    <span class="saldoBadge__label">💰 SALDO ANDA:</span>
                    {% if is_admin %}
                      <span class="saldoBadge__amount"><span id="saldoTop">∞</span></span>
                    {% else %}
                      <span class="saldoBadge__amount">Rp <span id="saldoTop">{{ saldo_text }}</span></span>
                    {% endif %}
                    <span class="saldoBadge__note">(Otomatis terbarui)</span>
                  </div>
                  <div class="tokenBadge" aria-label="Token spin">
                    <span>🎟️ {{ spin_token_name }}:</span>
                    <span class="tokenBadge__value" data-spin-token-value>{{ spin_tokens }}</span>
                  </div>
                {% endif %}
              </div>
              <div class="brand__tag">Top Up Game</div>
            </div>
          </a>

          <nav class="nav">
            {% if is_logged_in %}
              <a class="nav__link" href="{{ url_for('home') }}">BERANDA</a>
              <a class="nav__link" href="{{ url_for('topup') }}">TOP UP</a>
              <div class="nav__dropdown">
                <button class="nav__link nav__toggle" type="button">SPIN &amp; VOUCHER ▾</button>
                <div class="nav__dropdownMenu">
                  <a class="nav__dropdownLink" href="{{ url_for('spin_wheel') }}">🎡 Putar Roda Spin</a>
                  <a class="nav__dropdownLink" href="{{ url_for('voucher_center') }}">🎟️ Kode Redeem / Voucher</a>
                </div>
              </div>
              <a class="nav__link" href="{{ url_for('deposit') }}">DEPOSIT</a>
              <a class="nav__link" href="{{ url_for('orders') }}">RIWAYAT</a>
              <a class="nav__link" href="{{ url_for('profile') }}">PROFIL</a>
              {% if is_admin %}
                <a class="nav__link" href="{{ url_for('admin_panel') }}">ADMIN PANEL</a>
              {% endif %}

              <div class="userchip">
                {% if current_user and current_user.profile_photo %}
                  <img class="userchip__avatar" src="{{ url_for('uploaded_file', filename=current_user.profile_photo) }}" alt="Avatar" />
                {% else %}
                  <div class="userchip__avatar userchip__avatar--placeholder">NXS</div>
                {% endif %}
                <div class="userchip__text">
                  <div class="userchip__name">
                    {{ current_user.display_name if current_user else '' }}
                    {% if is_admin %}<span class="crown" aria-label="Admin">👑</span>{% endif %}
                  </div>
                  <div class="userchip__meta">@{{ current_user.username if current_user else '' }}</div>
                </div>
              </div>
            {% else %}
              <a class="nav__link" href="{{ url_for('login') }}">LOGIN</a>
              <a class="nav__link" href="{{ url_for('register') }}">DAFTAR</a>
              <a class="nav__link" href="{{ url_for('admin_login') }}">LOGIN ADMIN</a>
            {% endif %}
          </nav>
        </div>
      </header>
    {% endif %}

    <main class="{% if is_apk %}apkMain{% else %}container main{% endif %}">
      {% with messages = get_flashed_messages(with_categories=true) %}
        {% if messages %}
          <div class="toaststack">
            {% for category, message in messages[-1:] %}
              <div class="toast toast--{{ category }}">{{ message }}</div>
            {% endfor %}
          </div>
        {% endif %}
      {% endwith %}

      {% block content %}{% endblock %}
    </main>

    {% if is_logged_in and is_apk %}
      <nav class="apkBottomNav" aria-label="Navigasi bawah">
        <div class="apkBottomNav__inner">
          <a class="apkNavItem {% if current_path == url_for('home') %}is-active{% endif %}" href="{{ url_for('home') }}" data-fast-nav="1">
            <div class="apkNavItem__icon">🏠</div>
            <div class="apkNavItem__label">Home</div>
          </a>
          <a class="apkNavItem {% if current_path.startswith('/topup') %}is-active{% endif %}" href="{{ url_for('topup') }}" data-fast-nav="1">
            <div class="apkNavItem__icon">🎮</div>
            <div class="apkNavItem__label">Top Up</div>
          </a>
          <a class="apkNavItem {% if current_path.startswith('/deposit') %}is-active{% endif %}" href="{{ url_for('deposit') }}" data-fast-nav="1">
            <div class="apkNavItem__icon">💳</div>
            <div class="apkNavItem__label">Deposit</div>
          </a>
          <a class="apkNavItem {% if current_path.startswith('/riwayat') %}is-active{% endif %}" href="{{ url_for('orders') }}" data-fast-nav="1">
            <div class="apkNavItem__icon">🧾</div>
            <div class="apkNavItem__label">Riwayat</div>
          </a>
          <a class="apkNavItem {% if current_path.startswith('/profil') %}is-active{% endif %}" href="{{ url_for('profile') }}" data-fast-nav="1">
            <div class="apkNavItem__icon">👤</div>
            <div class="apkNavItem__label">Akun</div>
          </a>
          {% if is_admin %}
          <a class="apkNavItem {% if current_path.startswith('/admin') %}is-active{% endif %}" href="{{ url_for('admin_panel') }}" data-fast-nav="1">
            <div class="apkNavItem__icon">🛠️</div>
            <div class="apkNavItem__label">Admin</div>
          </a>
          {% endif %}
        </div>
      </nav>
    {% endif %}

    {% if is_banned_user %}
      <div class="banOverlay" role="alert" aria-live="assertive" aria-modal="true">
        <div class="banOverlay__panel">
          <div class="banOverlay__alarm" aria-hidden="true"></div>
          <h1 class="banOverlay__title">AKUN ANDA TELAH DI BAN</h1>
          <div class="banOverlay__message">{{ banned_overlay_message }}</div>
          <div class="banOverlay__note">Akses ke seluruh website dinonaktifkan sampai status ban dicabut admin.</div>
        </div>
      </div>
    {% endif %}

    {% if not is_apk %}
      <footer class="footer">
        <div class="container footer__inner">
          <div>© NEXUS STORE • NXS</div>
          <div class="muted">Tema: ungu gelap & hitam</div>
        </div>
      </footer>
    {% else %}
      </div>
    {% endif %}
  </body>
</html>
""",
    "home.html": """{% extends "base.html" %}
{% block title %}Beranda • NEXUS STORE{% endblock %}
{% block content %}
  {% if is_apk %}
    {% set colors = ['c1','c2','c3','c4','c5','c6'] %}
    {% set icons = {
      'topup': '🎮',
      'spin': '🎡',
      'joki': '🛠️',
      'jasa': '⚙️',
      'premium': '⭐',
      'nokos': '📱',
      'deposit': '💳',
      'orders': '🧾',
      'voucher': '🎟️',
      'profil': '👤'
    } %}

    <div class="apkHero">
      <div class="apkHero__eyebrow">Nexus Store App</div>
      <div class="apkHero__title">Tempat digital terpercaya untuk top up dan layanan favorit kamu.</div>
      <div class="apkHero__desc">Amanah, respons cepat, dan dibuat supaya transaksi terasa lebih nyaman langsung dari aplikasi.</div>
      <div class="apkHero__chips">
        <div class="apkHero__chip">⚡ Respons cepat</div>
        <div class="apkHero__chip">🎮 Swipe menu</div>
        <div class="apkHero__chip">💳 Siap transaksi</div>
      </div>
    </div>

    <div class="apkQuickRow">
      <div class="apkQuickCard">
        <div class="apkQuickCard__label">Akun aktif</div>
        <div class="apkQuickCard__value">{{ current_user.display_name if current_user else 'Guest' }}</div>
      </div>
      <div class="apkQuickCard">
        <div class="apkQuickCard__label">Status</div>
        <div class="apkQuickCard__value">{{ 'Siap belanja' if is_logged_in else 'Silakan login' }}</div>
      </div>
    </div>

    <div class="apkSectionTitle">
      <div>
        <div class="apkSectionTitle__text">Menu Utama</div>
        <div class="apkSectionTitle__sub">Geser kiri-kanan untuk lihat menu, tap kalau memang mau masuk.</div>
      </div>
    </div>

    <div class="apkMenuRow" aria-label="Menu utama (geser)">
      {% for m in menus %}
        {% set c = colors[loop.index0 % (colors|length)] %}
        <a class="apkMenuTile apkMenuTile--{{ c }} {% if not m.available %}apkMenuTile--off{% endif %}" href="{{ m.url }}" data-fast-nav="1">
          <div class="apkMenuTile__iconWrap">
            <div class="apkMenuTile__icon">{{ icons.get(m.slug, '✨') }}</div>
          </div>
          <div>
            <div class="apkMenuTile__label">{{ m.title }}</div>
            <div class="apkMenuTile__meta">{{ 'Buka' if m.available else 'Segera' }}</div>
          </div>
        </a>
      {% endfor %}
    </div>
  {% else %}
    <div class="pagehead">
      <h2>BERANDA</h2>
      <div class="muted">Pilih menu yang kamu butuhkan.</div>
    </div>

    <div class="grid3">
      {% for m in menus %}
        {% if m.available %}
          <a class="menuCard" href="{{ m.url }}">
            <h3 class="menuCard__title">{{ m.title }}</h3>
            <p class="menuCard__desc">{{ m.desc }}</p>
            <div class="menuCard__pill">Tersedia</div>
          </a>
        {% else %}
          <a class="menuCard" href="{{ m.url }}">
            <h3 class="menuCard__title">{{ m.title }}</h3>
            <p class="menuCard__desc">{{ m.desc }}</p>
            <div class="menuCard__pill">Belum tersedia</div>
          </a>
        {% endif %}
      {% endfor %}
    </div>
  {% endif %}
{% endblock %}
""",
    "unavailable.html": """{% extends "base.html" %}
{% block title %}{{ title }} • NEXUS STORE{% endblock %}
{% block content %}
  <div class="card card--narrow">
    <h2 class="card__title">{{ title }}</h2>
    <p class="muted" style="line-height:1.6">{{ message }}</p>
    <div class="grid2">
      <a class="btn btn--primary" href="{{ url_for('home') }}">Kembali ke Beranda</a>
      <a class="btn btn--ghost" href="{{ url_for('topup') }}">Ke Top Up</a>
    </div>
  </div>
{% endblock %}
""",
    "landing.html": """{% extends "base.html" %}
{% block title %}NEXUS STORE{% endblock %}
{% block content %}
  <section class="hero">
    <div class="card hero__card">
      <div class="hero__badge">
        <span class="brand__logoText">NXS</span>
      </div>
      <h1 class="hero__title">NEXUS STORE</h1>
      <p class="hero__subtitle">
        Top up game dan layanan premium dengan proses rapi, cepat, dan status pesanan yang jelas.
      </p>
      <div class="grid2">
        <a class="btn btn--primary" href="{{ url_for('login') }}">LOGIN</a>
        <a class="btn btn--ghost" href="{{ url_for('register') }}">DAFTAR</a>
      </div>
      <div class="hint">Admin? Masuk lewat <a href="{{ url_for('admin_login') }}">LOGIN ADMIN</a>.</div>
    </div>
  </section>
{% endblock %}
""",
    "login.html": """{% extends "base.html" %}
{% block title %}Login • NEXUS STORE{% endblock %}
{% block content %}
  <div class="card card--narrow">
    <h2 class="card__title">Login Pengguna</h2>
    <p class="muted">Gunakan <b>Username + Password</b>.</p>
    <form class="form" method="post">
      <label class="field">
        <span>Username</span>
        <input name="username" autocomplete="username" required />
      </label>
      <label class="field">
        <span>Password</span>
        <input type="password" name="password" autocomplete="current-password" required />
      </label>
      <button class="btn btn--primary" type="submit">LOGIN</button>
      <div class="section"></div>
      <div class="hint" style="line-height:1.8">
        Lupa sandi? Hubungi admin:
      </div>
      <div class="grid2" style="margin-top:10px">
        {% for admin in admin_contacts %}
          <a class="btn btn--ghost" href="{{ admin.link }}" target="_blank" rel="noopener">
            {{ admin.label }} • {{ admin.number }}
          </a>
        {% endfor %}
      </div>
      <div class="hint">Belum punya akun? <a href="{{ url_for('register') }}">Daftar</a>.</div>
    </form>
  </div>
{% endblock %}
""",
    "register.html": """{% extends "base.html" %}
{% block title %}Daftar • NEXUS STORE{% endblock %}
{% block content %}
  <div class="card card--narrow">
    <h2 class="card__title">Daftar Akun</h2>
    <p class="muted">Username harus unik.</p>
    <form class="form" method="post">
      <label class="field">
        <span>Username</span>
        <input name="username" autocomplete="username" required />
      </label>
      <label class="field">
        <span>Email</span>
        <input type="email" name="email" autocomplete="email" required />
      </label>
      <label class="field">
        <span>Password</span>
        <input type="password" name="password" autocomplete="new-password" required />
      </label>
      <button class="btn btn--primary" type="submit">DAFTAR</button>
      <div class="hint">Sudah punya akun? <a href="{{ url_for('login') }}">Login</a>.</div>
    </form>
  </div>
{% endblock %}
""",
    "admin_login.html": """{% extends "base.html" %}
{% block title %}Login Admin • NEXUS STORE{% endblock %}
{% block content %}
  <div class="card card--narrow">
    <h2 class="card__title">Login Admin</h2>
    <p class="muted">Halaman khusus admin (tidak lewat daftar biasa).</p>
    <form class="form" method="post">
      <label class="field">
        <span>Username</span>
        <input name="username" autocomplete="username" required />
      </label>
      <label class="field">
        <span>Password</span>
        <input type="password" name="password" autocomplete="current-password" required />
      </label>
      <button class="btn btn--primary" type="submit">LOGIN ADMIN</button>
      <div class="hint">Pengguna biasa? <a href="{{ url_for('login') }}">Login di sini</a>.</div>
    </form>
  </div>
{% endblock %}
""",
    "topup.html": """{% extends "base.html" %}
{% block title %}Top Up • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>TOP UP</h2>
    <div class="muted">Pilih game top up yang tersedia. Semua harga yang tampil sudah harga final.</div>
  </div>

  <div class="card" style="margin-bottom:14px">
    <div class="section__title">{{ topup_game.hero_title }}</div>
    <div class="hint" style="margin-top:0; line-height:1.7">
      {% for line in topup_game.hero_lines %}
        {{ line|safe }}{% if not loop.last %}<br/>{% endif %}
      {% endfor %}
    </div>
  </div>

  <div class="card" style="margin-bottom:14px">
    <div class="section__title">🎮 Pilih Game</div>
    <div class="chips">
      {% for g in games %}
        {% if g.available %}
          {% if g.slug == 'roblox' %}
            <a class="chip {% if topup_game.slug == 'roblox' %}chip--active{% endif %}" href="{{ url_for('topup', game=g.slug, method='5hari') }}">✅ {{ g.name }}</a>
          {% else %}
            <a class="chip {% if topup_game.slug == g.slug %}chip--active{% endif %}" href="{{ url_for('topup', game=g.slug) }}">✅ {{ g.name }}</a>
          {% endif %}
        {% else %}
          <a class="chip chip--off" href="{{ url_for('stock', jenis='Top Up', item=g.name) }}">⛔ {{ g.name }}</a>
        {% endif %}
      {% endfor %}
    </div>
    <div class="hint">Game yang belum aktif tetap menampilkan status belum tersedia. Menu Premium Account, Jasa, dan Nokos tidak berubah.</div>
  </div>

  {% if topup_game.slug == 'roblox' %}
    <div class="card" style="margin-bottom:14px">
      <div class="section__title">🧩 Metode Robux</div>
      <div class="chips">
        <span class="chip chip--off" title="Sementara tidak tersedia">❌ Robux via Login</span>
        <a class="chip chip--active" href="{{ url_for('roblox_robux_5hari') }}">✅ Robux 5 Hari</a>
      </div>

      <div class="hint" style="margin-top:10px; line-height:1.85">
        <b>📖 TUTORIAL TOP UP ROBUX 5 HARI + DAFTAR HARGA GAMEPASS</b><br/>
        Sistem Resmi • Aman • Tanpa Sandi • Pajak 30%<br/>
        <br/>
        <b>✅ SYARAT</b><br/>
        - Cukup Username + Link GamePass saja<br/>
        - ❌ Tidak butuh sandi / kode verifikasi<br/>
        - Wajib matikan Regional Pricing di pengaturan harga<br/>
        <br/>
        <b>📝 CARA BUAT GAMEPASS</b><br/>
        1. Buka roblox.com &gt; Create &gt; Pengalaman Baru (nama bebas)<br/>
        2. Maturity &gt; jawab SEMUA = NO &gt; Simpan<br/>
        3. Monetization &gt; Passes &gt; Create a Pass<br/>
        4. Isi nama/gambar &gt; Buat &gt; Masuk ke tab Sales<br/>
        5. Aktifkan: Item for Sale = ON<br/>
        6. Matikan: Regional Pricing = OFF<br/>
        7. Isi harga sesuai daftar di bawah &gt; Simpan<br/>
        8. Salin link GamePass + kirim ke penjual<br/>
        <br/>
        <b>📋 DAFTAR HARGA (Sudah Termasuk Pajak 30%)</b><br/>
        Rumus: Harga Jual = Diterima ÷ 0,7 (dibulatkan ke atas)<br/>
        <br/>
        <b>🟢 RECEH</b><br/>
        - Dapat 1 RBX → Pasang 2 RBX<br/>
        - Dapat 5 RBX → Pasang 7 RBX<br/>
        - Dapat 10 RBX → Pasang 15 RBX<br/>
        - Dapat 20 RBX → Pasang 29 RBX<br/>
        - Dapat 25 RBX → Pasang 36 RBX<br/>
        - Dapat 50 RBX → Pasang 72 RBX<br/>
        <br/>
        <b>🟡 KECIL &amp; MENENGAH</b><br/>
        - Dapat 100 RBX → Pasang 143 RBX<br/>
        - Dapat 200 RBX → Pasang 286 RBX<br/>
        - Dapat 300 RBX → Pasang 429 RBX<br/>
        - Dapat 500 RBX → Pasang 715 RBX<br/>
        - Dapat 750 RBX → Pasang 1.072 RBX<br/>
        - Dapat 1.000 RBX → Pasang 1.429 RBX<br/>
        - Dapat 1.500 RBX → Pasang 2.143 RBX<br/>
        - Dapat 2.000 RBX → Pasang 2.858 RBX<br/>
        - Dapat 2.500 RBX → Pasang 3.572 RBX<br/>
        - Dapat 3.000 RBX → Pasang 4.286 RBX<br/>
        - Dapat 4.000 RBX → Pasang 5.715 RBX<br/>
        - Dapat 5.000 RBX → Pasang 7.143 RBX<br/>
        - Dapat 7.500 RBX → Pasang 10.715 RBX<br/>
        - Dapat 10.000 RBX → Pasang 14.286 RBX<br/>
        <br/>
        <b>⏳ KETERANGAN</b><br/>
        - Status: Pending sampai hari ke-5–7<br/>
        - Masuk otomatis ke saldo aktif setelah masa tunggu<br/>
        - Satu link = satu kali transaksi<br/>
        - Harga berlaku akurat sesuai ketentuan Roblox
      </div>
    </div>
  {% endif %}

  {% if topup_game.slug == 'roblox' and topup_method == '5hari' %}
    <div class="card" style="margin-bottom:14px">
      <div class="section__title">🧮 Kalkulator GamePass (Robux 5 Hari)</div>
      <div class="hint" style="margin-top:0; line-height:1.85">
        Pajak resmi Roblox <b>30%</b> (yang diterima hanya <b>70%</b>). Isi target Robux yang mau kamu terima, lalu sistem hitung otomatis harga yang harus kamu pasang di GamePass.
      </div>
      <div class="hint" style="color:#fecaca; font-weight:900; margin-top:8px">Matikan fitur Regional Pricing agar harga tidak berubah</div>

      <div class="section"></div>
      <div class="orderbox">
        <div class="orderbox__row">
          <div class="muted">Target RBX diterima</div>
          <div class="rowactions" style="align-items:center">
            <button class="btn btn--small btn--ghost" type="button" id="gpRbxMinus">-</button>
            <input id="gpRbxWant" inputmode="numeric" value="1" style="max-width:140px; text-align:center" />
            <button class="btn btn--small btn--primary" type="button" id="gpRbxPlus">+</button>
          </div>
        </div>
        <div class="orderbox__row">
          <div class="muted">Hasil</div>
          <div class="orderbox__value" id="gpRbxInlineText">-</div>
        </div>
      </div>
    </div>

    <script>
      (function(){
        const wantEl = document.getElementById("gpRbxWant");
        const minusEl = document.getElementById("gpRbxMinus");
        const plusEl = document.getElementById("gpRbxPlus");
        const textEl = document.getElementById("gpRbxInlineText");
        if(!wantEl || !minusEl || !plusEl || !textEl) return;

        const fmt = new Intl.NumberFormat("id-ID");
        function clampInt(v){
          const n = parseInt(String(v||"").replace(/[^\d]/g,""), 10);
          if(!isFinite(n) || n <= 0) return 0;
          return n;
        }
        function calcMustSet(received){
          // ceil(received / 0.7) = ceil(received*10/7)
          return Math.ceil(received * 10 / 7);
        }
        function setValue(next){
          const v = Math.max(1, clampInt(next));
          wantEl.value = String(v);
          render();
        }
        function render(){
          const received = clampInt(wantEl.value);
          if(received <= 0){
            textEl.textContent = "-";
            return;
          }
          const mustSet = calcMustSet(received);
          textEl.textContent = `Mau terima ${fmt.format(received)} RBX → Pasang di GamePass = ${fmt.format(mustSet)} RBX (+30% pajak Roblox)`;
        }
        wantEl.addEventListener("input", render);
        wantEl.addEventListener("blur", render);
        minusEl.addEventListener("click", ()=>setValue(clampInt(wantEl.value) - 1));
        plusEl.addEventListener("click", ()=>setValue(clampInt(wantEl.value) + 1));
        render();
      })();
    </script>
  {% endif %}

  <div class="grid2 grid2--gap">
    <div class="card">
      <h3 class="card__title">Pilih Nominal</h3>
      <p class="muted">{{ topup_game.catalog_intro }}</p>

      {% if topup_game.custom_pricing %}
        <div class="section">
          <div class="section__title">⚙️ {{ topup_game.custom_pricing.label }}</div>
          <button
            class="priceitem"
            type="button"
            data-code="{{ topup_game.custom_pricing.code }}"
            data-nominal="{{ topup_game.custom_pricing.default_qty }} Robux"
            data-price="Rp {{ topup_game.custom_pricing.default_total_text }}"
            data-dynamic="roblox-custom"
            data-unit-price="{{ topup_game.custom_pricing.unit_price }}"
            data-service-fee="{{ topup_game.custom_pricing.service_fee }}"
          >
            <div class="priceitem__left">
              <div class="priceitem__text">
                <div class="priceitem__nominal" data-dynamic-nominal>{{ topup_game.custom_pricing.default_qty }} Robux</div>
              </div>
            </div>
            <div class="priceitem__price" data-dynamic-price>Rp {{ topup_game.custom_pricing.default_total_text }}</div>
          </button>
          <div class="orderbox" style="margin-top:10px">
            <div class="orderbox__row">
              <div class="muted">Jumlah custom</div>
              <div class="rowactions" style="align-items:center">
                <button class="btn btn--small btn--ghost" type="button" id="robuxQtyMinus">-</button>
                <input id="robuxQtyInput" inputmode="numeric" value="{{ topup_game.custom_pricing.default_qty }}" style="max-width:110px; text-align:center" />
                <button class="btn btn--small btn--primary" type="button" id="robuxQtyPlus">+</button>
              </div>
            </div>
            {% if topup_game.slug == 'roblox' and topup_method == '5hari' %}
              <div class="orderbox__row">
                <div class="muted">Pasang di GamePass</div>
                <div class="orderbox__value" id="robux5HariPasang">-</div>
              </div>
              <div class="orderbox__row">
                <div class="muted">Info</div>
                <div class="orderbox__value" id="robux5HariHint" style="font-size:13px; line-height:1.5">-</div>
              </div>
              <div class="hint" style="color:#fecaca; font-weight:900; margin-top:8px">Matikan fitur Regional Pricing agar harga tidak berubah</div>
            {% endif %}
            <div class="orderbox__row">
              <div class="muted">Harga final</div>
              <div class="orderbox__value" id="robuxQtyTotal">Rp {{ topup_game.custom_pricing.default_total_text }}</div>
            </div>
          </div>
        </div>
      {% endif %}

      {% for group in catalog %}
        <div class="section">
          <div class="section__title">{{ group.title }}</div>
          <div class="pricelist">
            {% for it in group["items"] %}
              <button
                class="priceitem"
                type="button"
                data-code="{{ it.code }}"
                data-nominal="{{ it.nominal }}"
                data-price="{{ it.price_text }}"
              >
                <div class="priceitem__left">
                  <div class="priceitem__text">
                    <div class="priceitem__nominal">{{ it.nominal }}</div>
                    <div class="priceitem__meta">{{ it.meta }}</div>
                  </div>
                </div>
                <div class="priceitem__price">{{ it.price_text }}</div>
              </button>
            {% endfor %}
          </div>
        </div>
      {% endfor %}
    </div>

    <div class="card">
      <h3 class="card__title">Detail Pesanan</h3>
      <div class="orderbox">
        <div class="orderbox__row">
          <div class="muted">Nominal dipilih</div>
          <div id="selectedNominal" class="orderbox__value">Belum dipilih</div>
        </div>
        <div class="orderbox__row">
          <div class="muted">Harga final</div>
          <div id="selectedPrice" class="orderbox__value">-</div>
        </div>
      </div>

      <form class="form" method="post" action="{{ url_for('submit_order') }}">
        <input type="hidden" name="game" id="gameSlugInput" value="{{ topup_game.slug }}" />
        <input type="hidden" name="product_code" id="productCodeInput" />
        <input type="hidden" name="custom_quantity" id="customQuantityInput" value="{% if topup_game.custom_pricing %}{{ topup_game.custom_pricing.default_qty }}{% endif %}" />
        <input type="hidden" name="nominal" id="nominalInput" />
        <input type="hidden" name="price" id="priceInput" />
        <input type="hidden" name="promo_code" id="promoCodeHidden" />
        <input type="hidden" name="voucher_code" id="voucherCodeHidden" />
        <input type="hidden" name="final_price_amount" id="finalPriceHidden" />

        <label class="field">
          <span>{{ topup_game.account_id_label }}</span>
          <input name="account_id" placeholder="{{ topup_game.account_id_placeholder }}" required />
          <div class="hint" style="color:#fecaca; font-weight:800; margin-top:6px">{{ topup_game.account_id_hint }}</div>
        </label>

        {% if topup_game.show_account_name is not defined or topup_game.show_account_name %}
          <label class="field">
            <span>{{ topup_game.account_name_label }}</span>
            <input name="account_name" placeholder="{{ topup_game.account_name_placeholder }}" required />
          </label>
        {% endif %}

        <div class="field">
          <span>Mau berapa?</span>
          <div class="rowactions" style="align-items:center">
            <button class="btn btn--small btn--ghost" type="button" id="orderQtyMinus">-</button>
            <input id="orderQtyInput" name="order_qty" inputmode="numeric" value="1" style="max-width:110px; text-align:center" />
            <button class="btn btn--small btn--primary" type="button" id="orderQtyPlus">+</button>
          </div>
          <div class="hint">Default 1. Jika diubah, harga dan jumlah paket ikut dikali.</div>
        </div>

        <label class="field">
          <span>🎟️ Masukkan Kode Promo</span>
          <input id="promoCodeInput" name="promo_code_visible" placeholder="Contoh: HEMAT20" autocomplete="off" value="{{ prefill_code or '' }}" />
          <div class="rowactions" style="margin-top:8px">
            <button class="btn btn--small btn--primary" type="button" id="applyPromoBtn">Gunakan Kode</button>
          </div>
          <div id="promoMsg" class="hint"></div>
        </label>

        <div class="field">
          <span>🎫 Pilih Voucher Checkout</span>
          {% if checkout_vouchers %}
            <div class="checkoutVoucherWrap">
              <div class="checkoutVoucherRail">
                {% for v in checkout_vouchers %}
                  <button
                    class="checkoutVoucherCard"
                    type="button"
                    data-voucher-card
                    data-voucher-code="{{ v.code }}"
                    data-voucher-name="{{ v.reward_name }}"
                    data-preselected="{% if prefill_voucher and prefill_voucher == v.code %}1{% else %}0{% endif %}"
                  >
                    <div class="checkoutVoucherCard__title">{{ v.reward_name }}</div>
                    <div class="voucherCard__code">{{ v.code }}</div>
                    <div class="checkoutVoucherCard__meta">Berlaku sampai {{ v.expires_at_text }} • Tap lagi untuk batal pilih</div>
                  </button>
                {% endfor %}
              </div>
              <div id="voucherSelectedMsg" class="hint checkoutVoucherStatus" data-default-text="Belum ada voucher dipilih. Pilih salah satu card di atas.">Belum ada voucher dipilih. Pilih salah satu card di atas.</div>
            </div>
          {% else %}
            <div class="hint">Belum ada voucher checkout aktif.</div>
          {% endif %}
        </div>

        <div class="orderbox">
          <div class="orderbox__row">
            <div class="muted">Diskon</div>
            <div id="promoPercent" class="orderbox__value">-</div>
          </div>
          <div class="orderbox__row">
            <div class="muted">Harga setelah promo</div>
            <div id="finalPrice" class="orderbox__value">-</div>
          </div>
        </div>

        <button class="btn btn--primary" type="submit" id="submitOrderBtn" disabled>
          KIRIM PESANAN
        </button>

        <div class="hint">
          {% for line in topup_game.service_lines %}
            {{ line }}{% if not loop.last %}<br/>{% endif %}
          {% endfor %}
        </div>
      </form>
      {% if prefill_code %}
        <script>
          window.addEventListener("load", function(){
            const btn = document.getElementById("applyPromoBtn");
            if(btn){ btn.click(); }
          });
        </script>
      {% endif %}
    </div>
  </div>
{% endblock %}
""",

    "robux_5hari.html": """{% extends "base.html" %}
{% block title %}Robux 5 Hari (GamePass) • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>🕹️ TOP UP ROBUX 5 HARI</h2>
    <div class="muted">Sistem resmi via <b>GamePass Roblox</b>. Aman, tanpa sandi, dan sesuai pajak 30% Roblox.</div>
  </div>

  <div class="card" style="margin-bottom:14px">
    <div class="section__title">📌 Aturan Perhitungan</div>
    <div class="hint" style="line-height:1.9; margin-top:0">
      - Sistem: Pakai <b>GamePass Roblox</b><br/>
      - Potongan pajak resmi Roblox: <b>30%</b> (buyer menerima <b>70%</b>)<br/>
      ✅ <b>Robux yang DITERIMA</b> = Harga Jual × 70%<br/>
      ✅ <b>Harga yang HARUS DIPASANG</b> = Robux Diterima ÷ 0,7 (dibulatkan ke atas)<br/>
      <br/>
      <b style="color:#fecaca">Wajib:</b> Matikan fitur <b>Regional Pricing</b> agar harga tidak berubah dan transaksi lancar.
    </div>
  </div>

  <div class="grid2 grid2--gap">
    <div class="card">
      <div class="section__title">⚙️ 1 Robux Fleksibel</div>
      <div class="hint" style="margin-top:0; line-height:1.85">
        Masukkan Robux yang kamu ingin <b>terima</b>, nanti sistem hitung otomatis berapa harga GamePass yang harus kamu <b>pasang</b>.
        <br/>Rumus singkat: <b>+30% pajak Roblox</b> (buyer terima 70%).
      </div>

      <div class="section"></div>
      <div class="form">
        <label class="field">
          <span>Target Robux diterima</span>
          <div class="rowactions" style="align-items:center">
            <button class="btn btn--small btn--ghost" type="button" id="rbxMinus">-</button>
            <input id="rbxWant" inputmode="numeric" placeholder="Contoh: 1 / 100 / 1000" value="1" style="max-width:140px; text-align:center" />
            <button class="btn btn--small btn--primary" type="button" id="rbxPlus">+</button>
          </div>
          <div class="hint" id="rbxInlineText" style="margin-top:10px; line-height:1.7">-</div>
          <div class="hint" style="color:#fecaca; font-weight:900; margin-top:8px">Matikan fitur Regional Pricing agar harga tidak berubah</div>
        </label>
      </div>

      <div class="orderbox" style="margin-top:10px">
        <div class="orderbox__row">
          <div class="muted">Hasil hitung</div>
          <div class="orderbox__value" id="rbxResultText">-</div>
        </div>
        <div class="orderbox__row">
          <div class="muted">Harga yang harus dipasang</div>
          <div class="orderbox__value" id="rbxMustSet">-</div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="section__title">📝 Keterangan</div>
      <div class="hint" style="line-height:1.9; margin-top:0">
        - Robux masuk dulu ke status <b>PENDING</b><br/>
        - Cair otomatis ke saldo aktif setelah <b>5–7 hari kerja</b><br/>
        - Cukup kirim: <b>Username Roblox + Link GamePass</b><br/>
        - ❌ Tidak butuh sandi / kode verifikasi apapun
      </div>

      <div class="section"></div>
      <a class="btn btn--primary" href="{{ url_for('topup', game='roblox', method='5hari') }}">Pesan Sekarang (Roblox)</a>
      <div class="hint" style="margin-top:10px">Di halaman pesan, isi <b>Username</b> dan <b>Link GamePass</b>.</div>
    </div>
  </div>

  <div class="section"></div>
  <div class="card" style="margin-bottom:14px">
    <div class="section__title">📋 Daftar Nominal Tetap</div>
    <div class="muted">Semua harga di bawah mengikuti harga final di website.</div>
  </div>

  {% for cat in fixed_categories %}
    <div class="card" style="margin-bottom:14px">
      <div class="section__title">{{ cat.title }}</div>
      <div class="pricelist">
        {% for it in cat.items %}
          <div class="priceitem" style="cursor:default">
            <div class="priceitem__left">
              <div class="priceitem__text">
                <div class="priceitem__nominal">{{ it.received_text }} RBX → Terima {{ it.received_text }} | Pasang {{ it.must_set_text }} RBX</div>
                <div class="priceitem__meta">GamePass Roblox • Pajak 30% • Satu link = satu transaksi</div>
              </div>
            </div>
            <div class="priceitem__price">Harga: {{ it.price_text }}</div>
          </div>
        {% endfor %}
      </div>
    </div>
  {% endfor %}

  <script>
    (function(){
      const wantEl = document.getElementById("rbxWant");
      const minusEl = document.getElementById("rbxMinus");
      const plusEl = document.getElementById("rbxPlus");
      const resultEl = document.getElementById("rbxResultText");
      const mustSetEl = document.getElementById("rbxMustSet");
      const inlineEl = document.getElementById("rbxInlineText");
      if(!wantEl || !resultEl || !mustSetEl || !inlineEl) return;

      const fmt = new Intl.NumberFormat("id-ID");

      function clampInt(v){
        const n = parseInt(String(v||"").replace(/[^\d]/g,""), 10);
        if(!isFinite(n) || n <= 0) return 0;
        return n;
      }

      function calcMustSet(received){
        // ceil(received / 0.7) = ceil(received*10/7)
        return Math.ceil(received * 10 / 7);
      }

      function render(){
        const received = clampInt(wantEl.value);
        if(received <= 0){
          resultEl.textContent = "-";
          mustSetEl.textContent = "-";
          inlineEl.textContent = "-";
          return;
        }
        const mustSet = calcMustSet(received);
        const sentence = `Mau terima ${fmt.format(received)} RBX → Pasang di GamePass = ${fmt.format(mustSet)} RBX (+30% pajak Roblox)`;
        inlineEl.textContent = sentence;
        resultEl.textContent = sentence;
        mustSetEl.textContent = `${fmt.format(mustSet)} RBX`;
      }

      function setValue(next){
        const v = Math.max(1, clampInt(next));
        wantEl.value = String(v);
        render();
      }

      wantEl.addEventListener("input", render);
      wantEl.addEventListener("blur", render);
      if(minusEl){
        minusEl.addEventListener("click", ()=>setValue(clampInt(wantEl.value) - 1));
      }
      if(plusEl){
        plusEl.addEventListener("click", ()=>setValue(clampInt(wantEl.value) + 1));
      }
      render();
    })();
  </script>
{% endblock %}
""",
    "premium.html": """{% extends "base.html" %}
{% block title %}Premium Account • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>PREMIUM ACCOUNT</h2>
    <div class="muted">Pilih layanan premium yang tersedia. Harga di bawah ini adalah harga final.</div>
  </div>

  <div class="card" style="margin-bottom:14px">
    <div class="section__title">🎯 MENU PREMIUM ACCOUNT</div>
    <div class="hint" style="margin-top:0; line-height:1.7">
      ✅ Harga yang tampil sudah harga final<br/>
      ✅ Bisa pakai kode promo diskon persen<br/>
      ✅ Produk habis otomatis tidak bisa dibeli<br/>
      ✅ Transaksi sukses langsung masuk riwayat dan panel admin<br/>
      ✅ Data akun akan diisi admin lalu muncul di riwayat
    </div>
  </div>

  <div class="grid2 grid2--gap">
    <div class="card">
      <h3 class="card__title">Pilih Produk Premium</h3>
      <p class="muted">Klik produk yang ingin dibeli. Produk habis otomatis terkunci.</p>
      <div class="pricelist">
        {% for p in products %}
          <button
            class="priceitem"
            type="button"
            data-code="{{ p.code }}"
            data-nominal="{{ p.name }}"
            data-price="Rp {{ p.price_text }}"
            data-stock="{{ p.stock_text }}"
            {% if not p.available %}disabled{% endif %}
          >
            <div class="priceitem__left">
              <div class="priceitem__text">
                <div class="priceitem__nominal">{{ p.name }}</div>
                <div class="priceitem__meta">{{ p.app_name }} • {{ p.label }}</div>
                <div class="priceitem__stock {% if p.available %}priceitem__stock--ok{% else %}priceitem__stock--off{% endif %}">
                  Stok: {{ p.stock_text }}
                </div>
              </div>
            </div>
            <div class="priceitem__price">Rp {{ p.price_text }}</div>
          </button>
        {% endfor %}
      </div>
    </div>

    <div class="card">
      <h3 class="card__title">Detail Pembelian</h3>
      <div class="orderbox">
        <div class="orderbox__row">
          <div class="muted">Produk dipilih</div>
          <div id="selectedNominal" class="orderbox__value">Belum dipilih</div>
        </div>
        <div class="orderbox__row">
          <div class="muted">Harga</div>
          <div id="selectedPrice" class="orderbox__value">-</div>
        </div>
        <div class="orderbox__row">
          <div class="muted">Stok</div>
          <div id="selectedStock" class="orderbox__value">-</div>
        </div>
      </div>

      <form class="form" method="post" action="{{ url_for('submit_premium_order') }}">
        <input type="hidden" name="product_code" id="productCodeInput" />
        <input type="hidden" name="nominal" id="nominalInput" />
        <input type="hidden" name="price" id="priceInput" />
        <input type="hidden" name="promo_code" id="promoCodeHidden" />
        <input type="hidden" name="voucher_code" id="voucherCodeHidden" />
        <input type="hidden" name="final_price_amount" id="finalPriceHidden" />

        <label class="field">
          <span>🎟️ Masukkan Kode Promo</span>
          <input id="promoCodeInput" name="promo_code_visible" placeholder="Contoh: HEMAT20" autocomplete="off" value="{{ prefill_code or '' }}" />
          <div class="rowactions" style="margin-top:8px">
            <button class="btn btn--small btn--primary" type="button" id="applyPromoBtn">Gunakan Kode</button>
          </div>
          <div id="promoMsg" class="hint"></div>
        </label>

        <div class="field">
          <span>🎫 Pilih Voucher Checkout</span>
          {% if checkout_vouchers %}
            <div class="checkoutVoucherWrap">
              <div class="checkoutVoucherRail">
                {% for v in checkout_vouchers %}
                  <button
                    class="checkoutVoucherCard"
                    type="button"
                    data-voucher-card
                    data-voucher-code="{{ v.code }}"
                    data-voucher-name="{{ v.reward_name }}"
                    data-preselected="{% if prefill_voucher and prefill_voucher == v.code %}1{% else %}0{% endif %}"
                  >
                    <div class="checkoutVoucherCard__title">{{ v.reward_name }}</div>
                    <div class="voucherCard__code">{{ v.code }}</div>
                    <div class="checkoutVoucherCard__meta">Berlaku sampai {{ v.expires_at_text }} • Tap lagi untuk batal pilih</div>
                  </button>
                {% endfor %}
              </div>
              <div id="voucherSelectedMsg" class="hint checkoutVoucherStatus" data-default-text="Belum ada voucher dipilih. Pilih salah satu card di atas.">Belum ada voucher dipilih. Pilih salah satu card di atas.</div>
            </div>
          {% else %}
            <div class="hint">Belum ada voucher checkout aktif.</div>
          {% endif %}
        </div>

        <div class="orderbox">
          <div class="orderbox__row">
            <div class="muted">Diskon</div>
            <div id="promoPercent" class="orderbox__value">-</div>
          </div>
          <div class="orderbox__row">
            <div class="muted">Harga setelah promo</div>
            <div id="finalPrice" class="orderbox__value">-</div>
          </div>
        </div>

        <button class="btn btn--primary" type="submit" id="submitOrderBtn" disabled>
          BELI SEKARANG
        </button>

        <div class="hint">
          Kalau saldo cukup, pembelian akan langsung dibuat. Setelah itu tunggu data akun dari admin di riwayat transaksi.
        </div>
      </form>
      {% if prefill_code %}
        <script>
          window.addEventListener("load", function(){
            const btn = document.getElementById("applyPromoBtn");
            if(btn){ btn.click(); }
          });
        </script>
      {% endif %}
    </div>
  </div>
{% endblock %}
""",
    "deposit.html": """{% extends "base.html" %}
{% block title %}Deposit • NEXUS STORE{% endblock %}
{% block content %}
  <div class="card card--narrow">
    <h2 class="card__title">💳 DEPOSIT SALDO</h2>
    <div class="hint" style="line-height:1.8; margin-top:0">
      ✅ Minimal deposit: <b>Rp 1.000</b><br/>
      🧾 Biaya admin: <b>{{ deposit_admin_fee_percent }}%</b> dari nominal deposit<br/>
      🎟️ Bonus deposit: <b>{{ spin_token_name }}</b> = hingga <b>10 token</b> per transaksi<br/>
      📌 Hitungan token: kelipatan Rp1.000, dibatasi maksimal 10 token<br/>
      🏪 Nama: <b>OOM KOMARIYAH, Elektronik</b><br/>
      🆔 NMID: <b>ID1026532337213</b>
    </div>

    <div class="section"></div>
    <div class="section__title">🔢 Masukkan nominal yang ingin diisi:</div>
    <form class="form" method="post">
      <label class="field">
        <span>Nominal (angka saja)</span>
        <input name="nominal" inputmode="numeric" placeholder="Contoh: 10000" value="{{ nominal_value }}" required />
      </label>
      <button class="btn btn--primary" type="submit">Buat Pembayaran</button>
    </form>
  </div>
{% endblock %}
""",

    "deposit_qris.html": """{% extends "base.html" %}
{% block title %}Pembayaran QRIS • NEXUS STORE{% endblock %}
{% block content %}
  <div class="card card--narrow">
    <h2 class="card__title">📄 PEMBAYARAN QRIS</h2>
    <div class="hint" style="line-height:1.8; margin-top:0">
      🏪 <b>OOM KOMARIYAH, Elektronik</b><br/>
      💰 Deposit: <b>Rp {{ nominal_text }}</b><br/>
      🧾 Biaya admin ({{ admin_fee_percent }}%): <b>Rp {{ admin_fee_text }}</b><br/>
      ✅ Saldo anda yang akan terisi: <b>Rp {{ nominal_text }}</b><br/>
      💳 Total pembayaran: <b>Rp {{ total_transfer_text }}</b>
    </div>

    <div class="section"></div>
    <div class="mediaPreview">
      <button class="qrisThumb" type="button" id="qrisOpen" aria-label="Lihat QRIS ukuran penuh">
        <img src="{{ qris_image_url }}" alt="QRIS" />
      </button>
      <div class="hint" style="margin-top:8px">Tap foto QRIS untuk memperbesar.</div>
    </div>

    <div class="qrisModal" id="qrisModal" aria-hidden="true">
      <div class="qrisModal__backdrop" data-qris-close></div>
      <div class="qrisModal__panel" role="dialog" aria-modal="true" aria-label="QRIS ukuran penuh">
        <button class="qrisModal__close" type="button" data-qris-close aria-label="Tutup">✕</button>
        <img class="qrisModal__img" src="{{ qris_image_url }}" alt="QRIS ukuran penuh" />
      </div>
    </div>

    <div class="section"></div>
    <div class="hint" style="line-height:1.8">
      ⏳ Waktu tersisa: <b><span id="countdown">{{ countdown_text }}</span></b><br/>
      ⚠️ Kode berlaku 10 menit saja
    </div>

    <div class="grid2" style="margin-top:12px">
      <form method="post" action="{{ url_for('deposit_qris_paid', deposit_id=deposit.id) }}">
        <button class="btn btn--primary" type="submit">✅ Sudah Bayar</button>
      </form>
      <form method="post" action="{{ url_for('deposit_qris_cancel', deposit_id=deposit.id) }}">
        <button class="btn btn--danger" type="submit">❌ Batalkan</button>
      </form>
    </div>
  </div>

  <style>
    .qrisThumb{
      all:unset;
      cursor:zoom-in;
      display:block;
      width:100%;
      border-radius:16px;
      overflow:hidden;
      border:1px solid var(--border);
      background: rgba(255,255,255,.03);
      box-shadow: 0 18px 50px rgba(0,0,0,.35);
    }
    .qrisThumb img{display:block; width:100%; height:auto}

    .qrisModal{
      position:fixed;
      inset:0;
      z-index:9999;
      display:none;
      place-items:center;
      padding:18px;
    }
    .qrisModal.is-open{display:grid}
    .qrisModal__backdrop{
      position:absolute; inset:0;
      background: rgba(0,0,0,.72);
      backdrop-filter: blur(8px) saturate(1.2);
    }
    .qrisModal__panel{
      position:relative;
      width:min(920px, 96vw);
      max-height: 90vh;
      border-radius:18px;
      border:1px solid rgba(255,255,255,.14);
      background: linear-gradient(180deg, rgba(15,10,34,.96), rgba(9,5,20,.96));
      box-shadow: 0 30px 90px rgba(0,0,0,.65);
      padding:14px;
      z-index:1;
    }
    .qrisModal__img{
      display:block;
      width:100%;
      height:auto;
      max-height: calc(90vh - 64px);
      object-fit: contain;
      border-radius:14px;
      border:1px solid rgba(255,255,255,.10);
      background: rgba(0,0,0,.18);
    }
    .qrisModal__close{
      position:absolute;
      top:10px;
      right:10px;
      width:38px;
      height:38px;
      border-radius:12px;
      border:1px solid rgba(255,255,255,.18);
      background: rgba(255,255,255,.06);
      color: var(--text);
      font-weight:900;
      cursor:pointer;
    }
    .qrisModal__close:hover{border-color: rgba(168,85,247,.45)}
  </style>

  <script>
    (function(){
      let seconds = {{ remaining_seconds }};
      const el = document.getElementById("countdown");
      function pad(n){ return String(n).padStart(2,"0"); }
      function render(){
        const m = Math.floor(seconds/60);
        const s = seconds%60;
        if(el) el.textContent = pad(m)+":"+pad(s);
      }
      render();
      const t = setInterval(()=>{
        seconds -= 1;
        if(seconds <= 0){
          clearInterval(t);
          window.location.href = "{{ url_for('deposit_qris_expire', deposit_id=deposit.id) }}";
          return;
        }
        render();
      }, 1000);
    })();
  </script>

  <script>
    (function(){
      const openBtn = document.getElementById("qrisOpen");
      const modal = document.getElementById("qrisModal");
      if(!openBtn || !modal) return;

      function open(){
        modal.classList.add("is-open");
        modal.setAttribute("aria-hidden","false");
        document.documentElement.style.overflow = "hidden";
      }
      function close(){
        modal.classList.remove("is-open");
        modal.setAttribute("aria-hidden","true");
        document.documentElement.style.overflow = "";
      }

      openBtn.addEventListener("click", open);
      modal.addEventListener("click", (e)=>{
        const t = e.target;
        if(t && (t.matches("[data-qris-close]") || t.closest("[data-qris-close]"))){
          close();
        }
      });
      window.addEventListener("keydown", (e)=>{
        if(e.key === "Escape" && modal.classList.contains("is-open")){
          close();
        }
      });
    })();
  </script>
{% endblock %}
""",
    "spin.html": """{% extends "base.html" %}
{% block title %}Spin & Voucher • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>🎡 PUTAR RODA SPIN</h2>
    <div class="muted">{{ spin_token_name }} kamu: <b>{{ spin_tokens }}</b></div>
  </div>

  <div class="wheelPage">
    <div class="grid2 grid2--gap">
      <div class="card">
        <div class="section__title">🎟️ Info Token</div>
        <div class="hint" style="line-height:1.8; margin-top:0">
          • 1 putaran memakai <b>1 {{ spin_token_name }}</b><br/>
          • Deposit Rp 1.000 = 1 token<br/>
          • Hitungan token dibatasi maksimal <b>10 token</b> per transaksi<br/>
          • Hadiah akan otomatis masuk ke menu Voucher sampai expired
        </div>
        <div class="section"></div>
        <div class="section__title">🎁 Isi Roda</div>
        <div class="pricelist">
          {% for item in spin_segments %}
            <div class="priceitem" style="cursor:default">
              <div class="priceitem__left">
                <div class="priceitem__text">
                  <div class="priceitem__nominal">{{ item.name }}</div>
                  <div class="priceitem__meta">{% if item.type == 'balance' %}Saldo utama{% else %}Diskon checkout{% endif %}</div>
                </div>
              </div>
              <div class="priceitem__price">🎯</div>
            </div>
          {% endfor %}
        </div>
      </div>

      <div class="card">
        <div class="wheelWrap">
          <div class="wheel__pointer"></div>
          <div class="wheel" id="spinWheel">
            {% for label in wheel_labels %}
              <div class="wheel__label" style="transform: {{ label.transform }};">{{ label.name }}</div>
            {% endfor %}
            <button class="wheel__center" type="button" id="spinBtn">SPIN</button>
          </div>
        </div>
        <div class="orderbox">
          <div class="orderbox__row">
            <div class="muted">Biaya putar</div>
            <div class="orderbox__value">1 {{ spin_token_name }}</div>
          </div>
          <div class="orderbox__row">
            <div class="muted">Token tersisa</div>
            <div class="orderbox__value" id="spinTokensValue" data-spin-token-value>{{ spin_tokens }}</div>
          </div>
        </div>
        <div class="section"></div>
        <div id="spinResult" class="hint" style="line-height:1.8">
          Tekan tombol <b>SPIN</b> untuk memutar roda.
        </div>
        <div class="section"></div>
        <a class="btn btn--ghost" href="{{ url_for('voucher_center') }}">Lihat Voucher Saya</a>
      </div>
    </div>
  </div>

  <script>
    (function(){
      const wheel = document.getElementById("spinWheel");
      const btn = document.getElementById("spinBtn");
      const result = document.getElementById("spinResult");
      const tokenEls = Array.from(document.querySelectorAll("[data-spin-token-value]"));
      let spinning = false;
      let rotation = 0;
      const spinDurationMs = 4200;

      function setSpinTokens(value){
        if(value === undefined || value === null) return;
        tokenEls.forEach(function(node){
          node.textContent = String(value);
        });
      }

      async function playSpin(){
        if(spinning) return;
        spinning = true;
        btn.disabled = true;
        result.textContent = "Roda sedang diputar...";
        try{
          const res = await fetch("{{ url_for('api_spin_play') }}", {
            method: "POST",
            headers: {"Content-Type": "application/json"}
          });
          const data = await res.json();
          if(!res.ok || !data.ok){
            setSpinTokens(data ? data.spin_tokens : null);
            result.textContent = (data && data.error) ? data.error : "Spin gagal diproses.";
            spinning = false;
            btn.disabled = false;
            return;
          }
          const currentRotation = ((rotation % 360) + 360) % 360;
          const targetRotation = ((360 - (data.stop_angle % 360)) + 360) % 360;
          const extraTurns = 1440;
          const deltaRotation = extraTurns + ((targetRotation - currentRotation + 360) % 360);
          rotation += deltaRotation;
          wheel.style.transform = "rotate(" + rotation + "deg)";
          setTimeout(function(){
            result.textContent = data.message;
            setSpinTokens(data.spin_tokens);
            spinning = false;
            btn.disabled = false;
          }, spinDurationMs + 80);
        }catch(e){
          result.textContent = "Spin gagal diproses. Coba lagi.";
          spinning = false;
          btn.disabled = false;
        }
      }

      if(btn){
        btn.addEventListener("click", playSpin);
      }
    })();
  </script>
{% endblock %}
""",

"voucher.html": """{% extends "base.html" %}
{% block title %}Voucher • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>🎟️ KODE REDEEM / VOUCHER</h2>
    <div class="muted">Voucher aktif akan tersimpan di sini sampai dipakai atau kadaluwarsa.</div>
  </div>

  <div class="grid2 grid2--gap">
    <div class="card">
      <div class="section__title">Masukkan Kode Redeem</div>
      <form class="form" method="post" action="{{ url_for('voucher_claim_code') }}">
        <label class="field">
          <span>Kode Redeem</span>
          <input name="redeem_code" placeholder="Contoh: SPINNXS88" autocomplete="off" required />
        </label>
        <button class="btn btn--primary" type="submit">Simpan ke Voucher</button>
      </form>
      <div class="hint" style="line-height:1.8">
        Kode dari admin atau event akan masuk ke daftar voucher kamu setelah berhasil diredeem.
      </div>
    </div>

    <div class="card">
      <div class="section__title">Ringkasan</div>
      <div class="orderbox">
        <div class="orderbox__row">
          <div class="muted">Saldo utama</div>
          <div class="orderbox__value">Rp {{ saldo_text }}</div>
        </div>
        <div class="orderbox__row">
          <div class="muted">{{ spin_token_name }}</div>
          <div class="orderbox__value">{{ spin_tokens }}</div>
        </div>
        <div class="orderbox__row">
          <div class="muted">Voucher aktif</div>
          <div class="orderbox__value">{{ active_count }}</div>
        </div>
      </div>
      <div class="section"></div>
      <div class="voucherInlineForm">
        <a class="btn btn--ghost" href="{{ url_for('spin_wheel') }}">🎡 Ke Roda Spin</a>
        <a class="btn btn--ghost" href="{{ url_for('topup') }}">🛒 Ke Top Up</a>
      </div>
    </div>
  </div>

  <div class="section"></div>
  <div class="card">
    <div class="pagehead" style="margin-bottom:10px">
      <h3 style="margin:0">Voucher Aktif</h3>
      <div class="muted">Saldo tinggal tukar. Voucher diskon dipakai saat checkout dengan kode yang tampil.</div>
    </div>
    <div class="voucherGrid">
      {% for v in vouchers_active %}
        <div class="voucherCard">
          <div class="voucherCard__top">
            <div>
              <div class="priceitem__nominal">{{ v.reward_name }}</div>
              <div class="voucherCard__code">{{ v.code }}</div>
            </div>
            <span class="badgePill badgePill--ok">{{ v.status_label }}</span>
          </div>
          <div class="muted">Berlaku sampai: <b>{{ v.expires_at_text }}</b></div>
          <div class="muted">Sumber: {{ v.source_label }}</div>
          <div class="voucherInlineForm">
            {% if v.can_redeem_balance %}
              <form method="post" action="{{ url_for('voucher_redeem_item', voucher_id=v.id) }}">
                <button class="btn btn--primary" type="submit">Tukar</button>
              </form>
            {% elif v.can_use_checkout %}
              <a class="btn btn--primary" href="{{ url_for('topup', voucher=v.code) }}">Pakai Saat Bayar</a>
              <a class="btn btn--ghost" href="{{ url_for('premium', voucher=v.code) }}">Pakai di Premium</a>
            {% endif %}
          </div>
        </div>
      {% else %}
        <div class="muted">Belum ada voucher aktif.</div>
      {% endfor %}
    </div>
  </div>

  <div class="section"></div>
  <div class="card">
    <div class="pagehead" style="margin-bottom:10px">
      <h3 style="margin:0">Riwayat Voucher</h3>
      <div class="muted">Status voucher yang sudah dipakai atau kadaluwarsa.</div>
    </div>
    <div class="voucherGrid">
      {% for v in vouchers_history %}
        <div class="voucherCard">
          <div class="voucherCard__top">
            <div>
              <div class="priceitem__nominal">{{ v.reward_name }}</div>
              <div class="voucherCard__code">{{ v.code }}</div>
            </div>
            <span class="badgePill {% if v.status == 'used' %}badgePill--warn{% else %}badgePill--off{% endif %}">{{ v.status_label }}</span>
          </div>
          <div class="muted">Berlaku sampai: <b>{{ v.expires_at_text }}</b></div>
          {% if v.used_at_text %}
            <div class="muted">Dipakai pada: {{ v.used_at_text }}</div>
          {% endif %}
        </div>
      {% else %}
        <div class="muted">Belum ada riwayat voucher.</div>
      {% endfor %}
    </div>
  </div>
{% endblock %}
""",

"orders.html": """{% extends "base.html" %}
{% block title %}Riwayat • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>RIWAYAT TRANSAKSI</h2>
    <div class="muted">Semua riwayat transaksi akan tetap tersimpan. Riwayat hanya hilang kalau dihapus admin. Jika tidak ada konfirmasi buyer, status selesai otomatis dalam 10 menit.</div>
  </div>

  <div class="card">
    <div class="hint" style="margin-top:0">
      Hubungi CS kapan pun: <a href="https://wa.me/6282319837241" target="_blank" rel="noopener">Chat CS</a>
    </div>
    <div class="tablewrap">
      <table class="table" id="ordersTable">
        <thead>
          <tr>
            <th>ID</th>
            <th>Layanan</th>
            <th>Pesanan</th>
            <th>Harga</th>
            <th>Detail</th>
            <th>Data Akun</th>
            <th>Status</th>
            <th>Aksi</th>
          </tr>
        </thead>
        <tbody>
          {% for o in orders %}
            <tr
              data-order-id="{{ o.id }}"
              data-status="{{ o.status }}"
              data-wa-sent="{{ o.wa_sent }}"
              data-game="{{ o.game }}"
              data-nominal="{{ o.nominal }}"
              data-price="{{ o.price_text }}"
              data-game-id="{{ o.game_id_display }}"
              data-game-account="{{ o.game_account_name_display }}"
            >
              <td>#{{ o.id }}</td>
              <td class="cell-service">{{ o.game }}</td>
              <td class="cell-nominal">{{ o.nominal }}</td>
              <td class="cell-price">{{ o.price_text }}</td>
              <td class="cell-detail">{{ o.game_id_display }}</td>
              <td class="cell-account">{{ o.game_account_name_display }}</td>
              <td class="status">{{ status_map.get(o.status, o.status) }}</td>
              <td class="actions">
                <div class="rowactions wa-actions is-hidden">
                  <a class="btn btn--small btn--primary" href="#" data-wa-target="1">Admin 1</a>
                  <a class="btn btn--small btn--ghost" href="#" data-wa-target="2">Admin 2</a>
                </div>
                <div class="rowactions confirm-actions is-hidden">
                  <button class="btn btn--small btn--primary" type="button" data-user-action="confirm-done">Konfirmasi Selesai</button>
                </div>
                <div class="muted small done-note is-hidden">Mohon kirim SS diamond/barang masuk dan ketik DONE ke nomor yang tersedia agar membantu kami cepat berkembang 🙏🙏</div>
                <div class="muted small wait">Tunggu / selesai</div>
              </td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="hint">
      Jika status sudah <b>🟡 Siap Dikirim</b>, pilih mau chat <b>Admin 1</b> atau <b>Admin 2</b>.
      Jika status sudah <b>✅ Menunggu Konfirmasi Buyer</b>, klik <b>Konfirmasi Selesai</b> agar status berubah jadi <b>✅ Selesai</b>. Kalau tidak dikonfirmasi, sistem otomatis menyelesaikan pesanan dalam 10 menit.
      Untuk pesanan <b>Premium Account</b>, data akun akan muncul di kolom <b>Data Akun</b> setelah admin mengisinya.
    </div>
  </div>

  <script>
    window.NXS_WA_LINKS = {{ wa_links | tojson }};
  </script>
{% endblock %}
""",
    "profile.html": """{% extends "base.html" %}
{% block title %}Profil • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>PROFIL</h2>
    <div class="muted">Unggah foto profil, ubah nama tampilan, dan data akun.</div>
  </div>

  <div class="grid2 grid2--gap">
    <div class="card">
      <h3 class="card__title">Foto Profil</h3>
      <div class="stack">
        <div class="contactCard">
          <div>
            <div class="contactCard__title">Saldo</div>
            <div class="contactCard__desc">
              {% if is_admin %}
                <div><b style="color:var(--text)">∞</b></div>
              {% else %}
                <div><b style="color:var(--text)">Rp {{ saldo_text }}</b></div>
              {% endif %}
              <div style="font-size:11px; opacity:.85">(Otomatis diperbarui)</div>
            </div>
          </div>
          <a class="btn btn--small btn--primary" href="{{ url_for('deposit') }}">Deposit</a>
        </div>

        <a class="contactCard" href="{{ cs_link }}" target="_blank" rel="noopener">
          <div>
            <div class="contactCard__title">🧑‍💻 Chat CS</div>
            <div class="contactCard__desc">Kalau butuh bantuan, langsung hubungi customer service.</div>
          </div>
          <span class="btn btn--small btn--primary">Buka Chat</span>
        </a>

        <div class="avatarbox">
          {% if user.profile_photo %}
            <img class="avatarbox__img" src="{{ url_for('uploaded_file', filename=user.profile_photo) }}" alt="Foto Profil" />
          {% else %}
            <div class="avatarbox__img avatarbox__img--placeholder">NXS</div>
          {% endif %}
          <div class="avatarbox__meta">
            <div class="avatarbox__name">
              {{ user.display_name }} {% if is_admin %}<span class="crown">👑</span>{% endif %}
            </div>
            <div class="muted">@{{ user.username }}</div>
          </div>
        </div>
      </div>
      {% if is_admin %}
        <div class="hint">Kamu sedang login sebagai admin.</div>
      {% endif %}
    </div>

    <div class="card">
      <h3 class="card__title">Edit Profil</h3>
      <form class="form" method="post" enctype="multipart/form-data">
        <label class="field">
          <span>Nama Tampilan</span>
          <input name="display_name" value="{{ user.display_name }}" />
        </label>
        <label class="field">
          <span>Email</span>
          <input type="email" name="email" value="{{ user.email }}" />
        </label>
        <div class="contactCard contactCard--reset">
          <div>
            <div class="contactCard__title">🔐 Reset Sandi via Admin</div>
            <div class="contactCard__desc">Menu ganti sandi langsung dari profil dimatikan. Kalau lupa sandi, pilih Admin 1 atau Admin 2. Pesan WhatsApp akan terisi otomatis.</div>
          </div>
          <div class="voucherInlineForm resetActions">
            {% for admin in reset_admin_contacts %}
              <a class="btn btn--small {% if loop.first %}btn--primary{% else %}btn--ghost{% endif %}" href="{{ admin.reset_link }}" target="_blank" rel="noopener">{{ admin.label }}</a>
            {% endfor %}
          </div>
        </div>
        <label class="field">
          <span>Foto Profil (PNG/JPG/JPEG/WEBP)</span>
          <input type="file" name="photo" accept="image/*" />
        </label>
        <button class="btn btn--primary" type="submit">SIMPAN</button>
      </form>
      <div class="hint" style="margin:16px 0 10px">Keluar akun ada di bawah ini.</div>
      <a class="btn btn--danger" href="{{ url_for('logout') }}" style="width:100%; justify-content:center">KELUAR</a>
    </div>
  </div>
{% endblock %}
""",
    "admin_panel.html": """{% extends "base.html" %}
{% block title %}Admin Panel • NEXUS STORE{% endblock %}
{% block content %}
  <div class="pagehead">
    <h2>ADMIN PANEL</h2>
    <div class="muted">Daftar semua pesanan masuk, akun terdaftar, dan pengaturan background website.</div>
  </div>

  <div class="grid3" style="margin-bottom:16px">
    <div class="contactCard">
      <div>
        <div class="contactCard__title">💸 Keuntungan Produk</div>
        <div class="contactCard__desc">
          <div><b style="color:var(--text)">Rp {{ profit_recap.product_order_total_text }}</b></div>
          <div>{{ profit_recap.product_order_count }} transaksi produk tidak dibatalkan.</div>
        </div>
      </div>
    </div>
    <div class="contactCard">
      <div>
        <div class="contactCard__title">🧾 Fee Deposit</div>
        <div class="contactCard__desc">
          <div><b style="color:var(--text)">Rp {{ profit_recap.deposit_fee_total_text }}</b></div>
          <div>{{ profit_recap.deposit_success_count }} deposit berhasil. Nominal masuk user: Rp {{ profit_recap.deposit_nominal_total_text }}</div>
        </div>
      </div>
    </div>
    <div class="contactCard">
      <div>
        <div class="contactCard__title">➕ Profit Manual</div>
        <div class="contactCard__desc">
          <div><b style="color:var(--text)">Rp {{ profit_recap.manual_addition_total_text }}</b></div>
          <div>{{ profit_recap.manual_addition_count }} catatan penambah profit.</div>
        </div>
      </div>
    </div>
    <div class="contactCard">
      <div>
        <div class="contactCard__title">➖ Potongan Manual</div>
        <div class="contactCard__desc">
          <div><b style="color:var(--text)">Rp {{ profit_recap.manual_deduction_total_text }}</b></div>
          <div>{{ profit_recap.manual_deduction_count }} catatan pengurang profit.</div>
        </div>
      </div>
    </div>
    <div class="contactCard">
      <div>
        <div class="contactCard__title">📈 Total Gabungan</div>
        <div class="contactCard__desc">
          <div><b style="color:var(--text)">Rp {{ profit_recap.combined_total_text }}</b></div>
          <div>Produk terkirim/selesai: {{ profit_recap.delivered_order_count }} transaksi dengan untung Rp {{ profit_recap.delivered_order_total_text }} sebelum penyesuaian manual.</div>
        </div>
      </div>
    </div>
  </div>

  <div class="grid2 grid2--gap" style="margin-bottom:16px">
    {% for item in profit_recap.periods %}
      <div class="contactCard">
        <div>
          <div class="contactCard__title">🗓️ {{ item.label }}</div>
          <div class="contactCard__desc" style="line-height:1.8">
            <div><b style="color:var(--text)">Total gabungan: Rp {{ item.combined_total_text }}</b></div>
            <div>Untung produk: Rp {{ item.product_order_total_text }} dari {{ item.product_order_count }} transaksi.</div>
            <div>Fee deposit: Rp {{ item.deposit_fee_total_text }} dari {{ item.deposit_success_count }} deposit berhasil.</div>
            <div>+ Profit manual: Rp {{ item.manual_addition_total_text }} dari {{ item.manual_addition_count }} catatan.</div>
            <div>- Profit manual: Rp {{ item.manual_deduction_total_text }} dari {{ item.manual_deduction_count }} catatan.</div>
          </div>
        </div>
      </div>
    {% endfor %}
  </div>

  <div class="card adminTools" style="margin-bottom:16px">
    <div class="pagehead" style="margin-bottom:0">
      <h2 style="font-size:18px">PENYESUAIAN PROFIT</h2>
      <div class="muted">Tambahkan atau kurangi profit manual untuk bonus, refund, biaya operasional, atau penyesuaian lain.</div>
    </div>

    <form class="form" method="post" action="{{ url_for('admin_profit_adjustment') }}">
      <div class="grid2">
        <label class="field">
          <span>Nominal penyesuaian</span>
          <input name="amount" inputmode="numeric" placeholder="Contoh: 1000 atau 25.000" required />
        </label>
        <label class="field">
          <span>Catatan opsional</span>
          <input name="note" placeholder="Contoh: refund / operasional / biaya admin" />
        </label>
      </div>
      <div class="rowactions">
        <button class="btn btn--primary" type="submit" name="kind" value="add">+ Profit</button>
        <button class="btn btn--danger" type="submit">- Profit</button>
      </div>
      <div class="hint">Manual +profit: <b>Rp {{ profit_recap.manual_addition_total_text }}</b> • Manual -profit: <b>Rp {{ profit_recap.manual_deduction_total_text }}</b>.</div>
    </form>

    {% if profit_recap.adjustments %}
      <div class="tableWrap" style="margin-top:14px">
        <table class="table">
          <thead>
            <tr>
              <th>Waktu</th>
              <th>Tipe</th>
              <th>Nominal</th>
              <th>Catatan</th>
            </tr>
          </thead>
          <tbody>
            {% for item in profit_recap.adjustments %}
              <tr>
                <td>{{ item.created_at_text }}</td>
                <td>{{ item.kind_label }}</td>
                <td><b>{{ item.amount_prefix }} Rp {{ item.amount_text }}</b></td>
                <td>{{ item.note or '-' }}</td>
              </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    {% endif %}
  </div>

  <div class="card adminTools" style="margin-bottom:16px">
    <div class="pagehead" style="margin-bottom:0">
      <h2 style="font-size:18px">BACKGROUND WEBSITE</h2>
      <div class="muted">Bisa pakai foto atau video tanpa suara untuk semua halaman.</div>
    </div>

    <form class="form" method="post" action="{{ url_for('admin_background') }}" enctype="multipart/form-data">
      <label class="field">
        <span>Upload Background (JPG / PNG / WEBP / MP4 / WEBM / OGV)</span>
        <input type="file" name="background_media" accept=".png,.jpg,.jpeg,.webp,.mp4,.webm,.ogv,image/*,video/*" />
      </label>
      <div class="grid2">
        <button class="btn btn--primary" type="submit">Simpan Background</button>
        <button class="btn btn--ghost" type="submit" name="reset_background" value="1">Reset Default</button>
      </div>
      <div class="hint">Kalau upload video, tampilannya otomatis mute, loop, dan tanpa suara.</div>
    </form>

    {% if background_media %}
      <div class="mediaPreview">
        <div class="hint" style="margin-top:0">Preview background aktif saat ini.</div>
        {% if background_media.kind == "video" %}
          <video controls muted playsinline>
            <source src="{{ url_for('uploaded_file', filename=background_media.filename) }}" type="{{ background_media.mime }}" />
          </video>
        {% else %}
          <img src="{{ url_for('uploaded_file', filename=background_media.filename) }}" alt="Preview background" />
        {% endif %}
      </div>
    {% endif %}
  </div>

  <div class="card">
    <div class="tablewrap">
      <table class="table" id="adminOrdersTable">
        <thead>
          <tr>
            <th>ID</th>
            <th>Pelanggan</th>
            <th>Layanan</th>
            <th>Pesanan</th>
            <th>Harga</th>
            <th>Detail</th>
            <th>Data Akun</th>
            <th>Status</th>
            <th>Aksi</th>
          </tr>
        </thead>
        <tbody>
          {% for o in orders %}
            <tr id="order-{{ o.id }}" data-order-id="{{ o.id }}">
              <td>#{{ o.id }}</td>
              <td>{{ o.display_name }} <span class="muted">(@{{ o.username }})</span></td>
              <td>{{ o.game }}</td>
              <td>{{ o.nominal }}</td>
              <td>{{ o.price_text }}</td>
              <td>{{ o.game_id_display }}</td>
              <td>
                {% if o.is_premium %}
                  <div class="stack" style="gap:8px">
                    <input class="input" type="text" data-action="account-data" value="{{ o.game_account_name }}" placeholder="Isi data akun untuk buyer" />
                    <button class="btn btn--small btn--primary" type="button" data-action="save-account">Simpan Data Akun</button>
                    <div class="hint" style="margin-top:0">User akan lihat data ini di riwayat transaksi.</div>
                  </div>
                {% else %}
                  {{ o.game_account_name_display }}
                {% endif %}
              </td>
              <td class="status">{{ status_map.get(o.status, o.status) }}</td>
              <td class="actions">
                <div class="rowactions">
                  <button class="btn btn--small btn--primary" data-action="accept">Terima</button>
                  <button class="btn btn--small btn--ghost" data-action="reject">Tolak</button>
                  <button class="btn btn--small btn--ghost" data-action="finish">Konfirmasi Selesai</button>
                  <button class="btn btn--small btn--danger" data-action="delete">Hapus</button>
                </div>
                <div class="rowactions rowactions--select">
                  <select class="select" data-action="set-status">
                    {% for value, label in statuses %}
                      <option value="{{ value }}" {% if value == o.status %}selected{% endif %}>{{ label }}</option>
                    {% endfor %}
                  </select>
                </div>
              </td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
    <div class="hint">Alur status: ⏳ Menunggu Konfirmasi → 🟡 Siap Dikirim → 🚀 Dikirim → ✅ Menunggu Konfirmasi Buyer → ✅ Selesai → ❌ Dibatalkan. Untuk pesanan premium, isi data akun di kolom <b>Data Akun</b> lalu simpan.</div>
  </div>

  <div class="section"></div>
  <div class="card">
    <div class="pagehead" style="margin-bottom:10px">
      <h2 style="font-size:18px">KONFIRMASI DEPOSIT</h2>
      <div class="muted">Deposit yang statusnya <b>Menunggu Konfirmasi</b>.</div>
    </div>
    <div class="tablewrap">
      <table class="table" id="adminDepositsTable">
        <thead>
          <tr>
            <th>ID</th>
            <th>Username</th>
            <th>Nominal</th>
            <th>Waktu</th>
            <th>Status</th>
            <th>Aksi</th>
          </tr>
        </thead>
        <tbody>
          {% for d in deposits %}
            <tr data-deposit-id="{{ d.id }}">
              <td>#{{ d.id }}</td>
              <td>@{{ d.username }}</td>
              <td>
                <div><b>Rp {{ d.nominal_text }}</b></div>
                <div class="muted">Biaya admin {{ d.admin_fee_percent }}%: Rp {{ d.admin_fee_text }}</div>
                <div class="muted">Total bayar: Rp {{ d.total_transfer_text }}</div>
              </td>
              <td class="muted">{{ d.waktu }}</td>
              <td>{{ d.status }}</td>
              <td class="actions">
                <div class="rowactions">
                  <button class="btn btn--small btn--primary" data-action="confirm-deposit">Konfirmasi</button>
                  <button class="btn btn--small btn--danger" data-action="reject-deposit">Batalkan</button>
                </div>
              </td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
    <div class="hint">Klik <b>Konfirmasi</b> untuk menambah saldo user. Klik <b>Batalkan</b> untuk menolak (akan diminta alasan).</div>
  </div>

  <div class="section"></div>
  <div class="card">
    <div class="pagehead" style="margin-bottom:10px">
      <h2 style="font-size:18px">KODE PROMO</h2>
      <div class="muted">Buat kode promo langsung dari Admin Panel.</div>
    </div>

    <form class="form" method="post" action="{{ url_for('admin_create_promo') }}">
      <label class="field">
        <span>Kode Promo</span>
        <input name="code" placeholder="Contoh: REALESE10" required />
      </label>
      <div class="grid2">
        <label class="field">
          <span>Diskon (%)</span>
          <input name="percent" inputmode="numeric" placeholder="Contoh: 10" required />
        </label>
        <label class="field">
          <span>Kuota</span>
          <input name="quota" inputmode="numeric" placeholder="Contoh: 2" required />
        </label>
      </div>
      <label class="field">
        <span>Exp (HH:MM/DD/MM/YYYY)</span>
        <input name="expires_on" placeholder="Contoh: 00:00/20/07/2026" required />
      </label>
      <button class="btn btn--primary" type="submit">Buat Kode Promo</button>
    </form>

    <div class="section"></div>
    <div class="tablewrap">
      <table class="table">
        <thead>
          <tr>
            <th>Kode</th>
            <th>Diskon</th>
            <th>Kuota</th>
            <th>Terpakai</th>
            <th>Sisa</th>
            <th>Exp</th>
            <th>Status</th>
            <th>Aksi</th>
          </tr>
        </thead>
        <tbody>
          {% for p in promos %}
            <tr>
              <td><b>{{ p.code }}</b></td>
              <td>{{ p.discount_percent }}%</td>
              <td>{{ p.quota }}</td>
              <td>{{ p.used }}</td>
              <td>{{ p.remaining }}</td>
              <td class="muted">{{ p.expires_on_text }}</td>
              <td>{% if p.is_active %}Aktif{% else %}Nonaktif{% endif %}</td>
              <td class="actions">
                <form method="post" action="{{ url_for('admin_delete_promo', code=p.code) }}" onsubmit="return confirm('Hapus kode promo ini?')">
                  <button class="btn btn--small btn--danger" type="submit">Hapus</button>
                </form>
              </td>
            </tr>
          {% endfor %}
          {% if not promos %}
            <tr>
              <td colspan="8" class="muted">Belum ada kode promo.</td>
            </tr>
          {% endif %}
        </tbody>
      </table>
    </div>
  </div>

<div class="section"></div>
<div class="card">
  <div class="pagehead" style="margin-bottom:10px">
    <h2 style="font-size:18px">KODE REDEEM / VOUCHER</h2>
    <div class="muted">Buat kode custom untuk hadiah saldo `S+` atau voucher diskon.</div>
  </div>

  <form class="form" method="post" action="{{ url_for('admin_create_redeem_code') }}">
    <div class="grid2">
      <label class="field">
        <span>Jenis</span>
        <select class="select" name="voucher_type" data-redeem-type>
          <option value="balance">Saldo S+</option>
          <option value="discount">Voucher Diskon</option>
        </select>
      </label>
      <label class="field">
        <span>Kode Redeem</span>
        <input name="code" placeholder="Kosongkan untuk kode acak, contoh manual: SPLUS1000" />
        <div class="hint">Boleh dikosongkan kalau mau dibuat otomatis secara acak.</div>
      </label>
    </div>
    <div class="grid2">
      <label class="field">
        <span id="redeemValueLabel">Nilai Saldo</span>
        <input name="value" data-redeem-value inputmode="text" placeholder="Contoh: 1000 atau 25.000" required />
        <div class="hint" id="redeemValueHint">Untuk voucher diskon, isi angka persen seperti 5 atau 5%.</div>
      </label>
      <label class="field">
        <span>Kuota</span>
        <input name="quota" inputmode="numeric" placeholder="Contoh: 1" value="1" required />
      </label>
    </div>
    <div class="grid2">
      <label class="field">
        <span>Label Hadiah (opsional)</span>
        <input name="reward_name" data-redeem-reward-name placeholder="Kosongkan untuk label otomatis" />
      </label>
      <label class="field">
        <span>Exp (HH:MM/DD/MM/YYYY)</span>
        <input name="expires_on" placeholder="Contoh: 23:59/20/07/2026" required />
      </label>
    </div>
    <button class="btn btn--primary" type="submit">Buat Kode Redeem</button>
  </form>

  <div class="section"></div>
  <div class="tablewrap">
    <table class="table table--compact">
      <thead>
        <tr>
          <th>Kode</th>
          <th>Jenis</th>
          <th>Hadiah</th>
          <th>Kuota</th>
          <th>Terpakai</th>
          <th>Sisa</th>
          <th>Exp</th>
          <th>Status</th>
          <th>Aksi</th>
        </tr>
      </thead>
      <tbody>
        {% for item in redeem_codes %}
          <tr>
            <td><b>{{ item.code }}</b></td>
            <td>{{ item.voucher_type_label }}</td>
            <td>{{ item.reward_name }}</td>
            <td>{{ item.quota }}</td>
            <td>{{ item.used }}</td>
            <td>{{ item.remaining }}</td>
            <td class="muted">{{ item.expires_at_text }}</td>
            <td>{{ item.status_label }}</td>
            <td class="actions">
              <form method="post" action="{{ url_for('admin_delete_redeem_code', code=item.code) }}" onsubmit="return confirm('Hapus kode redeem ini?')">
                <button class="btn btn--small btn--danger" type="submit">Hapus</button>
              </form>
            </td>
          </tr>
        {% endfor %}
        {% if not redeem_codes %}
          <tr>
            <td colspan="9" class="muted">Belum ada kode redeem custom.</td>
          </tr>
        {% endif %}
      </tbody>
    </table>
  </div>
</div>

<div class="section"></div>
<div class="card">
    <div class="tablewrap">
      <table class="table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Username</th>
            <th>Nama</th>
            <th>Email</th>
            <th>Status</th>
            <th>Saldo</th>
            <th>Dibuat</th>
            <th>Aksi</th>
          </tr>
        </thead>
        <tbody>
          {% for u in accounts %}
            <tr>
              <td>#{{ u.id }}</td>
              <td>@{{ u.username }}</td>
              <td>{{ u.display_name }}</td>
              <td>{{ u.email }}</td>
              <td>
                {% if u.is_banned %}
                  <span class="badge badge--danger">DIBAN</span>
                {% else %}
                  <span class="badge">AKTIF</span>
                {% endif %}
              </td>
              <td><b>Rp {{ u.saldo_text }}</b></td>
              <td class="muted">{{ u.created_at }}</td>
              <td class="actions">
                <form method="post" action="{{ url_for('admin_update_user_saldo', username=u.username) }}">
                  <div class="rowactions">
                    <input name="amount" inputmode="numeric" placeholder="Nominal" required style="max-width:140px" />
                    <button class="btn btn--small btn--primary" type="submit" name="action" value="add">+ Saldo</button>
                    <button class="btn btn--small btn--danger" type="submit" name="action" value="deduct" onclick="return confirm('Kurangi saldo user ini?')">- Saldo</button>
                  </div>
                </form>
                <form method="post" action="{{ url_for('admin_reset_user_password_route', username=u.username) }}" style="margin-top:8px">
                  <div class="rowactions">
                    <input name="new_password" type="text" placeholder="Password baru" required style="max-width:140px" />
                    <button class="btn btn--small btn--ghost" type="submit" onclick="return confirm('Reset sandi user ini?')">Reset Sandi</button>
                  </div>
                </form>
                <form method="post" action="{{ url_for('admin_toggle_user_ban', username=u.username) }}" style="margin-top:8px">
                  {% if u.is_banned %}
                    <button class="btn btn--small btn--primary" type="submit" name="action" value="unban">UNBAN</button>
                  {% else %}
                    <button class="btn btn--small btn--danger" type="submit" name="action" value="ban" onclick="return confirm('Ban user ini?')">BAN</button>
                  {% endif %}
                </form>
              </td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
  </div>
{% endblock %}
""",
}


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _read_json_file(path: Path, default):
    try:
        if not path.exists():
            return default
        data = json.loads(path.read_text(encoding="utf-8") or "null")
        return default if data is None else data
    except Exception:
        return default


def _load_all_saldo_users() -> dict[str, dict]:
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = (data or {}).get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            return {}
        return {str(username): value for username, value in users.items() if isinstance(value, dict)}


def _write_json_atomic(path: Path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _format_rupiah(amount: int) -> str:
    try:
        n = int(amount)
    except Exception:
        n = 0
    return f"{n:,}".replace(",", ".")


def _calculate_deposit_admin_fee(nominal: int) -> int:
    amount = max(0, int(nominal or 0))
    if amount <= 0 or DEPOSIT_ADMIN_FEE_PERCENT <= 0:
        return 0
    return ((amount * DEPOSIT_ADMIN_FEE_PERCENT) + 99) // 100


def _deposit_price_breakdown(nominal: int) -> dict:
    base_amount = max(0, int(nominal or 0))
    admin_fee = _calculate_deposit_admin_fee(base_amount)
    total_transfer = base_amount + admin_fee
    return {
        "nominal": base_amount,
        "nominal_text": _format_rupiah(base_amount),
        "admin_fee_percent": DEPOSIT_ADMIN_FEE_PERCENT,
        "admin_fee": admin_fee,
        "admin_fee_text": _format_rupiah(admin_fee),
        "total_transfer": total_transfer,
        "total_transfer_text": _format_rupiah(total_transfer),
    }


def _extract_first_number(value: str) -> int:
    match = re.search(r"(\d+)", str(value or ""))
    if not match:
        return 0
    try:
        return int(match.group(1))
    except Exception:
        return 0


def _robux_gamepass_price_for_received(received_robux: int) -> int:
    """Hitung harga GamePass yang harus dipasang agar buyer menerima Robux sesuai target.

    Roblox memotong pajak resmi 30% (buyer menerima 70%).
    Rumus: pasang = ceil(diterima / 0.7) = ceil(diterima * 10 / 7)
    """
    r = max(0, int(received_robux or 0))
    if r <= 0:
        return 0
    # ceil(r*10/7) tanpa float:
    return ((r * 10) + 6) // 7


def _default_premium_stock(item: dict) -> int:
    stock_text = str(item.get("stock_text") or "").strip().lower()
    numeric_stock = _extract_first_number(stock_text)
    if numeric_stock > 0:
        return numeric_stock
    if not item.get("available"):
        return 0
    if "terbatas" in stock_text:
        return 1
    if "tersedia" in stock_text:
        return 99
    return 0


def _premium_stock_label(stock_count: int) -> str:
    stock = max(0, int(stock_count or 0))
    if stock <= 0:
        return "Habis ❌"
    return f"{stock} ✅"


def _seed_premium_stock_rows(conn):
    now = datetime.now(timezone.utc).isoformat()
    for item in PREMIUM_CATALOG:
        code = str(item.get("code") or "").strip().lower()
        if not code:
            continue
        exists = conn.execute("SELECT 1 FROM premium_stock WHERE product_code = ?", (code,)).fetchone()
        if exists:
            continue
        conn.execute(
            "INSERT INTO premium_stock (product_code, stock_count, updated_at) VALUES (?, ?, ?)",
            (code, _default_premium_stock(item), now),
        )


def get_premium_stock_map() -> dict[str, int]:
    with connect_db() as conn:
        rows = conn.execute("SELECT product_code, stock_count FROM premium_stock").fetchall()
        return {str(r["product_code"]).strip().lower(): int(r["stock_count"] or 0) for r in rows}


def claim_premium_stock(product_code: str) -> tuple[bool, int]:
    code = str(product_code or "").strip().lower()
    if not code:
        return False, 0
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        row = conn.execute("SELECT stock_count FROM premium_stock WHERE product_code = ?", (code,)).fetchone()
        if not row:
            _seed_premium_stock_rows(conn)
            row = conn.execute("SELECT stock_count FROM premium_stock WHERE product_code = ?", (code,)).fetchone()
        stock_count = int((row or {}).get("stock_count") or 0) if isinstance(row, dict) else int(row["stock_count"] or 0) if row else 0
        if stock_count <= 0:
            return False, 0
        new_stock = stock_count - 1
        conn.execute(
            "UPDATE premium_stock SET stock_count = ?, updated_at = ? WHERE product_code = ?",
            (new_stock, now, code),
        )
        conn.commit()
        return True, new_stock


def restore_premium_stock(product_code: str) -> tuple[bool, int]:
    code = str(product_code or "").strip().lower()
    if not code:
        return False, 0
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        row = conn.execute("SELECT stock_count FROM premium_stock WHERE product_code = ?", (code,)).fetchone()
        if not row:
            _seed_premium_stock_rows(conn)
            row = conn.execute("SELECT stock_count FROM premium_stock WHERE product_code = ?", (code,)).fetchone()
        stock_count = int((row or {}).get("stock_count") or 0) if isinstance(row, dict) else int(row["stock_count"] or 0) if row else 0
        new_stock = stock_count + 1
        conn.execute(
            "UPDATE premium_stock SET stock_count = ?, updated_at = ? WHERE product_code = ?",
            (new_stock, now, code),
        )
        conn.commit()
        return True, new_stock


def list_premium_products() -> list[dict]:
    stock_map = get_premium_stock_map()
    products = []
    for item in PREMIUM_CATALOG:
        product = dict(item)
        price_amount = int(product.get("price") or 0)
        code = str(product.get("code") or "").strip().lower()
        stock_count = int(stock_map.get(code, _default_premium_stock(product)) or 0)
        product["price_amount"] = price_amount
        product["price_text"] = _format_rupiah(price_amount)
        product["label"] = "Premium"
        product["stock_count"] = stock_count
        product["stock_text"] = _premium_stock_label(stock_count)
        product["available"] = stock_count > 0
        products.append(product)
    return products


def get_premium_product(code: str) -> dict | None:
    code_norm = str(code or "").strip().lower()
    for item in list_premium_products():
        if str(item.get("code") or "").strip().lower() == code_norm:
            return item
    return None


def _parse_rupiah_any(value: str) -> int:
    # Ambil semua digit, aman untuk format "Rp 45.045" / "45045" / "45,045"
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    if not digits:
        return 0
    try:
        return int(digits)
    except Exception:
        return 0


def _parse_discount_percent(value: str) -> int:
    # Boleh input "5", "5%", atau "diskon 5%"
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    if not digits:
        return 0
    try:
        return int(digits)
    except Exception:
        return 0


def _calculate_percent_discount_amount(amount: int, percent: int, max_discount_amount: int | None = None) -> int:
    a = int(amount or 0)
    p = int(percent or 0)
    if a <= 0 or p <= 0:
        return 0
    if p >= 100:
        return a
    # Bulatkan ke bawah agar tidak over-discount
    discount = (a * p) // 100
    if max_discount_amount is not None:
        discount = min(discount, max(0, int(max_discount_amount or 0)))
    return max(0, discount)


def _apply_percent_discount(amount: int, percent: int, max_discount_amount: int | None = None) -> int:
    a = int(amount or 0)
    if a <= 0:
        return 0
    discount = _calculate_percent_discount_amount(a, percent, max_discount_amount=max_discount_amount)
    return max(0, a - discount)


def _get_checkout_discount_cap(source: str | None) -> int | None:
    source_value = str(source or "").strip().lower()
    if source_value == "voucher":
        return None
    if source_value in {"local", "external"}:
        return PROMO_MAX_DISCOUNT_AMOUNT
    return None


def get_topup_game_config(game_slug: str) -> dict | None:
    slug = str(game_slug or "").strip().lower()
    config = TOPUP_GAME_SETTINGS.get(slug)
    return dict(config) if config else None


def list_topup_games() -> list[dict]:
    return [{"slug": s, "name": n, "available": a} for (s, n, a) in TOPUP_GAMES]


def _build_topup_category(title: str, items: list[dict], game_config: dict) -> dict:
    built_items = []
    for idx, item in enumerate(items, start=1):
        code = str(item.get("code") or f"{game_config['name'].lower()}-{idx}").strip().lower()
        nominal = str(item.get("nominal") or "").strip()
        price_text_raw = str(item.get("price") or "").strip()
        price_amount = _parse_rupiah_any(price_text_raw)
        built_items.append(
            {
                "code": code,
                "nominal": nominal,
                "price_amount": price_amount,
                "price_text": f"Rp {_format_rupiah(price_amount)}",
                "profit_amount": int(item.get("profit_amount") or 0),
                "meta": str(item.get("meta") or game_config.get("item_meta") or "").strip(),
                "icon_url": str(item.get("icon_url") or game_config.get("icon_url") or "").strip(),
            }
        )
    return {"title": title, "items": built_items}


def list_topup_catalog(game_slug: str) -> list[dict]:
    slug = str(game_slug or "").strip().lower()
    game_config = get_topup_game_config(slug) or get_topup_game_config("freefire") or {}
    categories: list[dict] = []
    if slug == "freefire":
        for category, items in PRICE_CATALOG.items():
            built = []
            for idx, item in enumerate(items, start=1):
                built.append(
                    {
                        "code": str(item.get("code") or f"freefire-{idx}").strip().lower(),
                        "nominal": str(item.get("nominal") or "").strip(),
                        "price": str(item.get("price") or "").strip(),
                        "profit_amount": int(item.get("profit_amount") or 0),
                    }
                )
            categories.append(_build_topup_category(category, built, game_config))
        return categories
    if slug == "mlbb":
        for group in MLBB_PRICE_CATALOG:
            categories.append(_build_topup_category(str(group.get("title") or "").strip(), list(group.get("items") or []), game_config))
        return categories
    if slug == "roblox":
        for group in ROBLOX_FIXED_PRICE_CATALOG:
            categories.append(_build_topup_category(str(group.get("title") or "").strip(), list(group.get("items") or []), game_config))
        return categories
    return categories


def get_topup_package(game_slug: str, product_code: str) -> dict | None:
    code = str(product_code or "").strip().lower()
    if not code:
        return None
    for category in list_topup_catalog(game_slug):
        for item in category.get("items") or []:
            if str(item.get("code") or "").strip().lower() == code:
                found = dict(item)
                found["category_title"] = str(category.get("title") or "").strip()
                return found
    return None


def build_topup_order_payload(
    game_slug: str,
    product_code: str,
    custom_quantity: int | None = None,
    order_qty: int | None = None,
) -> dict | None:
    slug = str(game_slug or "").strip().lower()
    config = get_topup_game_config(slug)
    if not config:
        return None
    code = str(product_code or "").strip().lower()
    qty_mul = max(1, int(order_qty or 1))
    if slug == "roblox" and code == str(((config.get("custom_pricing") or {}).get("code") or "")).strip().lower():
        qty = int(custom_quantity or 1)
        if qty <= 0:
            return None
        unit_price = int((config.get("custom_pricing") or {}).get("unit_price") or 0)
        service_fee = int((config.get("custom_pricing") or {}).get("service_fee") or 0)
        price_amount = (qty * unit_price) + service_fee
        return {
            "code": code,
            "nominal": f"{qty} Robux",
            "price_amount": price_amount,
            "price_text": f"Rp {_format_rupiah(price_amount)}",
            "service_name": config.get("name") or "Roblox",
            "game_label": config.get("display_name") or config.get("name") or "Roblox",
            "meta": f"{qty} × Rp{_format_rupiah(unit_price)} + biaya layanan Rp{_format_rupiah(service_fee)}",
            "custom_quantity": qty,
        }
    item = get_topup_package(slug, code)
    if not item:
        return None
    base_nominal = str(item.get("nominal") or "")
    base_price_amount = int(item.get("price_amount") or 0)
    price_amount = base_price_amount * qty_mul
    nominal_value = f"{qty_mul}x {base_nominal}" if qty_mul > 1 else base_nominal
    base_price_text = item.get("price_text") or f"Rp {_format_rupiah(base_price_amount)}"
    meta_value = item.get("meta") or ""
    if qty_mul > 1:
        meta_value = (meta_value + " • " if meta_value else "") + f"{qty_mul}x paket (harga paket {base_price_text})"
    return {
        "code": code,
        "nominal": nominal_value,
        "price_amount": price_amount,
        "price_text": f"Rp {_format_rupiah(price_amount)}",
        "service_name": config.get("name") or "Top Up",
        "game_label": config.get("display_name") or config.get("name") or "Top Up",
        "meta": meta_value,
        "custom_quantity": None,
    }


def ensure_user_saldo(username: str):
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else None
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        if username not in users or not isinstance(users.get(username), dict):
            users[username] = {"saldo": 0}
        if "saldo" not in users[username]:
            users[username]["saldo"] = 0
        _write_json_atomic(SALDO_PATH, data)


def get_user_saldo(username: str) -> int:
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = (data or {}).get("users") if isinstance(data, dict) else {}
        user = users.get(username) if isinstance(users, dict) else None
        if not isinstance(user, dict):
            return 0
        return int(user.get("saldo") or 0)


def set_user_saldo(username: str, saldo: int) -> int:
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else None
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        user = users.get(username)
        if not isinstance(user, dict):
            user = {"saldo": 0}
            users[username] = user
        user["saldo"] = int(saldo or 0)
        _write_json_atomic(SALDO_PATH, data)
        return int(user["saldo"])


def ensure_admin_rich(username: str):
    # Pastikan admin selalu punya saldo besar (biar deposit/topup tidak pernah gagal)
    if not username:
        return
    ensure_user_saldo(username)
    cur = get_user_saldo(username)
    # Set hanya sekali (kalau saldo masih 0/kosong), biar saldo admin tidak jadi "tak terbatas"
    # dan tetap bisa berkurang saat transaksi.
    if cur <= 0:
        set_user_saldo(username, ADMIN_DEFAULT_SALDO)


def _is_admin_username(username: str) -> bool:
    uname = str(username or "").strip()
    if not uname:
        return False
    try:
        user = get_user_by_username(uname)
    except Exception:
        return False
    return bool(user and user.get("is_admin"))


def set_user_telegram_chat_id(username: str, chat_id: str):
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        user = users.get(username)
        if not isinstance(user, dict):
            user = {"saldo": 0}
            users[username] = user
        user["telegram_chat_id"] = str(chat_id)
        _write_json_atomic(SALDO_PATH, data)


def get_user_telegram_chat_id(username: str) -> str | None:
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = (data or {}).get("users") if isinstance(data, dict) else {}
        user = users.get(username) if isinstance(users, dict) else None
        if not isinstance(user, dict):
            return None
        cid = user.get("telegram_chat_id")
        return str(cid) if cid else None


def add_user_saldo(username: str, amount: int) -> int:
    amt = int(amount or 0)
    if amt <= 0:
        return get_user_saldo(username)
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        user = users.get(username)
        if not isinstance(user, dict):
            user = {"saldo": 0}
            users[username] = user
        user["saldo"] = int(user.get("saldo") or 0) + amt
        _write_json_atomic(SALDO_PATH, data)
        return int(user["saldo"])


def deduct_user_saldo(username: str, amount: int) -> tuple[bool, int]:
    amt = int(amount or 0)
    if amt <= 0:
        return True, get_user_saldo(username)
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        user = users.get(username)
        if not isinstance(user, dict):
            user = {"saldo": 0}
            users[username] = user
        cur = int(user.get("saldo") or 0)
        if cur < amt:
            return False, cur
        user["saldo"] = cur - amt
        _write_json_atomic(SALDO_PATH, data)
        return True, int(user["saldo"])


def create_deposit_request(username: str, nominal: int, expires_in_seconds: int = 600) -> dict:
    now_dt = datetime.now()
    now = now_dt.strftime("%d-%m-%Y %H:%M:%S")
    expires_at = (now_dt + timedelta(seconds=int(expires_in_seconds))).strftime("%d-%m-%Y %H:%M:%S")
    pricing = _deposit_price_breakdown(nominal)
    entry = {
        "id": int(time.time() * 1000),
        "username": username,
        "nominal": pricing["nominal"],
        "admin_fee_percent": pricing["admin_fee_percent"],
        "admin_fee": pricing["admin_fee"],
        "total_transfer": pricing["total_transfer"],
        "metode": "QRIS",
        "waktu": now,
        "expires_at": expires_at,
        "status": "Menunggu Pembayaran",
        "keterangan": "",
    }
    with _deposit_lock:
        data = _read_json_file(DEPOSIT_PATH, {"deposits": []})
        deposits = data.get("deposits") if isinstance(data, dict) else None
        if not isinstance(deposits, list):
            deposits = []
            data = {"deposits": deposits}
        deposits.insert(0, entry)
        _write_json_atomic(DEPOSIT_PATH, data)
    return entry


def _get_deposit_by_id(deposit_id: int) -> tuple[dict | None, int | None]:
    with _deposit_lock:
        data = _read_json_file(DEPOSIT_PATH, {"deposits": []})
        deposits = (data or {}).get("deposits") if isinstance(data, dict) else []
        if not isinstance(deposits, list):
            return None, None
        for idx, d in enumerate(deposits):
            try:
                if int(d.get("id") or 0) == int(deposit_id):
                    return d, idx
            except Exception:
                continue
        return None, None


def _update_deposit(deposit_id: int, updates: dict) -> dict | None:
    with _deposit_lock:
        data = _read_json_file(DEPOSIT_PATH, {"deposits": []})
        deposits = (data or {}).get("deposits") if isinstance(data, dict) else []
        if not isinstance(deposits, list):
            return None
        for idx, d in enumerate(deposits):
            try:
                if int(d.get("id") or 0) != int(deposit_id):
                    continue
            except Exception:
                continue
            if isinstance(updates, dict):
                d.update(updates)
            deposits[idx] = d
            data["deposits"] = deposits
            _write_json_atomic(DEPOSIT_PATH, data)
            return d
        return None


def _parse_dt_local(value: str) -> datetime | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%d-%m-%Y %H:%M:%S")
    except Exception:
        return None


def _is_deposit_expired(dep: dict) -> bool:
    exp = _parse_dt_local(dep.get("expires_at") or "")
    if not exp:
        return True
    return datetime.now() > exp


def _find_latest_deposit(username: str, status: str | None = None, nominal: int | None = None) -> dict | None:
    with _deposit_lock:
        data = _read_json_file(DEPOSIT_PATH, {"deposits": []})
        deposits = (data or {}).get("deposits") if isinstance(data, dict) else []
        if not isinstance(deposits, list):
            return None
        for d in deposits:
            if not isinstance(d, dict):
                continue
            if str(d.get("username") or "").strip().lower() != str(username or "").strip().lower():
                continue
            if status and str(d.get("status") or "") != status:
                continue
            if nominal is not None:
                try:
                    if int(d.get("nominal") or 0) != int(nominal):
                        continue
                except Exception:
                    continue
            return d
        return None


def list_deposits(status: str | None = None, limit: int | None = None) -> list[dict]:
    with _deposit_lock:
        data = _read_json_file(DEPOSIT_PATH, {"deposits": []})
        deposits = (data or {}).get("deposits") if isinstance(data, dict) else []
        if not isinstance(deposits, list):
            return []
        out: list[dict] = []
        for d in deposits:
            if not isinstance(d, dict):
                continue
            if status and str(d.get("status") or "") != status:
                continue
            dd = dict(d)
            dd["id"] = int(dd.get("id") or 0)
            pricing = _deposit_price_breakdown(dd.get("nominal") or 0)
            dd["nominal"] = pricing["nominal"]
            dd["nominal_text"] = pricing["nominal_text"]
            dd["admin_fee_percent"] = int(dd.get("admin_fee_percent") or pricing["admin_fee_percent"])
            dd["admin_fee"] = int(dd.get("admin_fee") or pricing["admin_fee"])
            dd["admin_fee_text"] = _format_rupiah(dd["admin_fee"])
            dd["total_transfer"] = int(dd.get("total_transfer") or (dd["nominal"] + dd["admin_fee"]))
            dd["total_transfer_text"] = _format_rupiah(dd["total_transfer"])
            out.append(dd)
            if limit and len(out) >= int(limit):
                break
        return out


def serialize_deposit(d: dict) -> dict:
    if not isinstance(d, dict):
        return {}
    pricing = _deposit_price_breakdown(d.get("nominal") or 0)
    nominal = pricing["nominal"]
    admin_fee_percent = int(d.get("admin_fee_percent") or pricing["admin_fee_percent"])
    admin_fee = int(d.get("admin_fee") or pricing["admin_fee"])
    total_transfer = int(d.get("total_transfer") or (nominal + admin_fee))
    return {
        "id": int(d.get("id") or 0),
        "username": str(d.get("username") or ""),
        "nominal": nominal,
        "nominal_text": _format_rupiah(nominal),
        "admin_fee_percent": admin_fee_percent,
        "admin_fee": admin_fee,
        "admin_fee_text": _format_rupiah(admin_fee),
        "total_transfer": total_transfer,
        "total_transfer_text": _format_rupiah(total_transfer),
        "metode": str(d.get("metode") or ""),
        "waktu": str(d.get("waktu") or ""),
        "expires_at": str(d.get("expires_at") or ""),
        "status": str(d.get("status") or ""),
        "keterangan": str(d.get("keterangan") or ""),
        "resolved_at": str(d.get("resolved_at") or ""),
    }


def _parse_promo_expiry_any(value: str) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    formats = (
        "%H:%M/%d/%m/%Y",
        "%H:%M-%d/%m/%Y",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
    )
    for fmt in formats:
        try:
            dt = datetime.strptime(s, fmt)
            if fmt in {"%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"}:
                dt = dt.replace(hour=23, minute=59, second=59)
            elif "%S" not in fmt:
                dt = dt.replace(second=0)
            return dt
        except Exception:
            continue
    return None


def _parse_date_any(value: str) -> str | None:
    dt = _parse_promo_expiry_any(value)
    if not dt:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _format_date_id(iso_date: str) -> str:
    try:
        raw = str(iso_date or "").strip()
        if not raw:
            return ""
        dt = _parse_promo_expiry_any(raw)
        if dt:
            return dt.strftime("%H:%M/%d/%m/%Y")
        dt = datetime.strptime(raw, "%Y-%m-%d")
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return str(iso_date or "").strip()


def list_promo_codes() -> list[dict]:
    delete_expired_local_promos()
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT code, discount_percent, quota, used, expires_on, is_active, created_at, updated_at
            FROM promo_codes
            ORDER BY id DESC
            """
        ).fetchall()
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            d["expires_on_text"] = _format_date_id(d.get("expires_on") or "")
            d["remaining"] = max(0, int(d.get("quota") or 0) - int(d.get("used") or 0))
            out.append(d)
        return out


def get_local_promo(code: str) -> dict | None:
    c = str(code or "").strip().upper()
    if not c:
        return None
    delete_expired_local_promos()
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT code, discount_percent, quota, used, expires_on, is_active
            FROM promo_codes
            WHERE UPPER(code) = UPPER(?)
            """,
            (c,),
        ).fetchone()
        return dict(row) if row else None


def create_local_promo(code: str, percent: int, quota: int, expires_on_iso: str) -> tuple[bool, str]:
    delete_expired_local_promos()
    c = str(code or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{3,24}", c or ""):
        return False, "Kode promo harus 3-24 karakter (A-Z, 0-9, underscore)."
    p = int(percent or 0)
    q = int(quota or 0)
    if p <= 0 or p > 90:
        return False, "Diskon harus 1-90%."
    if q <= 0:
        return False, "Kuota harus lebih dari 0."
    exp_iso = _parse_date_any(expires_on_iso)
    if not exp_iso:
        return False, "Format exp tidak valid. Contoh: 00:00/20/07/2026."
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        try:
            conn.execute(
                """
                INSERT INTO promo_codes (code, discount_percent, quota, used, expires_on, is_active, created_at, updated_at)
                VALUES (?, ?, ?, 0, ?, 1, ?, ?)
                """,
                (c, p, q, exp_iso, now, now),
            )
            conn.commit()
            return True, c
        except Exception:
            return False, "Kode promo sudah ada / gagal disimpan."


def _promo_is_expired(expires_on_iso: str) -> bool:
    exp = _parse_promo_expiry_any(expires_on_iso)
    if not exp:
        return True
    return datetime.now() > exp


def delete_expired_local_promos() -> int:
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT code, expires_on
            FROM promo_codes
            """,
        ).fetchall()
        codes = []
        for row in rows:
            code = str(row["code"] or "").strip().upper()
            expires_on = str(row["expires_on"] or "").strip()
            if not code:
                continue
            if not expires_on or _promo_is_expired(expires_on):
                codes.append(code)
        if not codes:
            return 0
        for code in codes:
            conn.execute("DELETE FROM promo_redemptions WHERE UPPER(code)=UPPER(?)", (code,))
            conn.execute("DELETE FROM promo_codes WHERE UPPER(code)=UPPER(?)", (code,))
        conn.commit()
        return len(codes)


def check_local_promo(code: str, username: str) -> tuple[bool, str, int]:
    promo = get_local_promo(code)
    if not promo:
        return False, "Kode promo tidak ditemukan.", 0
    if not int(promo.get("is_active") or 0):
        return False, "Kode promo sudah tidak aktif.", 0
    if _promo_is_expired(promo.get("expires_on") or ""):
        return False, "Kode promo sudah expired.", 0
    quota = int(promo.get("quota") or 0)
    used = int(promo.get("used") or 0)
    if used >= quota:
        return False, "Kuota promo sudah habis.", 0
    # 1 user 1 kali pakai
    with connect_db() as conn:
        row = conn.execute(
            "SELECT 1 FROM promo_redemptions WHERE UPPER(code)=UPPER(?) AND LOWER(username)=LOWER(?)",
            (str(code or "").strip().upper(), str(username or "").strip().lower()),
        ).fetchone()
        if row:
            return False, "Kode promo sudah pernah kamu pakai.", 0
    return True, "OK", int(promo.get("discount_percent") or 0)


def apply_local_promo(code: str, username: str) -> tuple[bool, str, int]:
    c = str(code or "").strip().upper()
    u = str(username or "").strip()
    if not c or not u:
        return False, "Kode promo tidak valid.", 0
    with connect_db() as conn:
        # re-check + consume (transaksi)
        promo = conn.execute(
            """
            SELECT code, discount_percent, quota, used, expires_on, is_active
            FROM promo_codes
            WHERE UPPER(code)=UPPER(?)
            """,
            (c,),
        ).fetchone()
        if not promo:
            return False, "Kode promo tidak ditemukan.", 0
        promo = dict(promo)
        if not int(promo.get("is_active") or 0):
            return False, "Kode promo sudah tidak aktif.", 0
        if _promo_is_expired(promo.get("expires_on") or ""):
            return False, "Kode promo sudah expired.", 0
        quota = int(promo.get("quota") or 0)
        used = int(promo.get("used") or 0)
        if used >= quota:
            return False, "Kuota promo sudah habis.", 0

        already = conn.execute(
            "SELECT 1 FROM promo_redemptions WHERE UPPER(code)=UPPER(?) AND LOWER(username)=LOWER(?)",
            (c, u.lower()),
        ).fetchone()
        if already:
            return False, "Kode promo sudah pernah kamu pakai.", 0

        # consume
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE promo_codes SET used = used + 1, updated_at = ? WHERE UPPER(code)=UPPER(?)",
            (now, c),
        )
        conn.execute(
            "INSERT INTO promo_redemptions (code, username, used_at) VALUES (?, ?, ?)",
            (c, u, now),
        )
        conn.commit()
        return True, "OK", int(promo.get("discount_percent") or 0)


def delete_local_promo(code: str) -> tuple[bool, str]:
    c = str(code or "").strip().upper()
    if not c:
        return False, "Kode promo tidak valid."
    with connect_db() as conn:
        row = conn.execute("SELECT 1 FROM promo_codes WHERE UPPER(code)=UPPER(?)", (c,)).fetchone()
        if not row:
            return False, "Kode promo tidak ditemukan."
        # Hapus juga riwayat penukaran biar bersih
        conn.execute("DELETE FROM promo_redemptions WHERE UPPER(code)=UPPER(?)", (c,))
        conn.execute("DELETE FROM promo_codes WHERE UPPER(code)=UPPER(?)", (c,))
        conn.commit()
    return True, c



def calculate_spin_tokens(nominal: int) -> int:
    amount = max(0, int(nominal or 0))
    if amount < 1000:
        return 0
    return min(10, amount // 1000)


def get_user_spin_tokens(username: str) -> int:
    if _is_admin_username(username):
        return ADMIN_FIXED_SPIN_TOKENS
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            return 0
        user = users.get(username)
        if not isinstance(user, dict):
            return 0
        return int(user.get("spin_tokens") or 0)


def add_user_spin_tokens(username: str, amount: int) -> int:
    if _is_admin_username(username):
        return ADMIN_FIXED_SPIN_TOKENS
    amt = int(amount or 0)
    if amt <= 0:
        return get_user_spin_tokens(username)
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        user = users.get(username)
        if not isinstance(user, dict):
            user = {"saldo": 0, "spin_tokens": 0}
            users[username] = user
        user["spin_tokens"] = int(user.get("spin_tokens") or 0) + amt
        _write_json_atomic(SALDO_PATH, data)
        return int(user["spin_tokens"])


def deduct_user_spin_tokens(username: str, amount: int) -> tuple[bool, int]:
    if _is_admin_username(username):
        return True, ADMIN_FIXED_SPIN_TOKENS
    amt = int(amount or 0)
    if amt <= 0:
        return True, get_user_spin_tokens(username)
    with _saldo_lock:
        data = _read_json_file(SALDO_PATH, {"users": {}})
        users = data.get("users") if isinstance(data, dict) else {}
        if not isinstance(users, dict):
            users = {}
            data = {"users": users}
        user = users.get(username)
        if not isinstance(user, dict):
            user = {"saldo": 0, "spin_tokens": 0}
            users[username] = user
        cur = int(user.get("spin_tokens") or 0)
        if cur < amt:
            return False, cur
        user["spin_tokens"] = cur - amt
        _write_json_atomic(SALDO_PATH, data)
        return True, int(user["spin_tokens"])


def _normalize_voucher_type(value: str | None) -> str:
    return "discount" if str(value or "").strip().lower() == "discount" else "balance"


def _build_reward_name(voucher_type: str, reward_value: int, reward_name: str | None = None) -> str:
    custom = str(reward_name or "").strip()
    if custom:
        return custom
    if _normalize_voucher_type(voucher_type) == "discount":
        return f"Voucher {int(reward_value or 0)}%"
    return f"S+{int(reward_value or 0)}"


def _generate_unique_reward_code(min_length: int = 8, max_length: int = 12) -> str:
    with connect_db() as conn:
        for _ in range(64):
            length = random.randint(int(min_length), int(max_length))
            value = "".join(random.choice(SPIN_CODE_ALPHABET) for _ in range(length))
            exists_local = conn.execute("SELECT 1 FROM promo_codes WHERE UPPER(code)=UPPER(?)", (value,)).fetchone()
            exists_redeem = conn.execute("SELECT 1 FROM redeem_codes WHERE UPPER(code)=UPPER(?)", (value,)).fetchone()
            exists_voucher = conn.execute("SELECT 1 FROM user_vouchers WHERE UPPER(code)=UPPER(?)", (value,)).fetchone()
            if not exists_local and not exists_redeem and not exists_voucher:
                return value
    return f"NXS{int(time.time())}"


def _random_spin_expiry_iso() -> str:
    expires_at = datetime.now() + timedelta(days=random.randint(3, 30))
    expires_at = expires_at.replace(hour=23, minute=59, second=59, microsecond=0)
    return expires_at.strftime("%Y-%m-%d %H:%M:%S")


def expire_outdated_user_vouchers() -> int:
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT id, expires_at, status FROM user_vouchers WHERE status = 'active'"
        ).fetchall()
        expired_ids = []
        for row in rows:
            if _promo_is_expired(str(row["expires_at"] or "")):
                expired_ids.append(int(row["id"]))
        for voucher_id in expired_ids:
            conn.execute(
                "UPDATE user_vouchers SET status = 'expired' WHERE id = ?",
                (voucher_id,),
            )
        if expired_ids:
            conn.commit()
        return len(expired_ids)


def expire_outdated_redeem_codes() -> int:
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT code, expires_at, is_active, quota, used FROM redeem_codes"
        ).fetchall()
        changed = 0
        for row in rows:
            code_value = str(row["code"] or "").strip().upper()
            should_disable = (
                not code_value
                or _promo_is_expired(str(row["expires_at"] or ""))
                or int(row["used"] or 0) >= int(row["quota"] or 0)
            )
            if should_disable and int(row["is_active"] or 0):
                conn.execute(
                    "UPDATE redeem_codes SET is_active = 0 WHERE UPPER(code)=UPPER(?)",
                    (code_value,),
                )
                changed += 1
        if changed:
            conn.commit()
        return changed


def serialize_user_voucher(row: dict) -> dict:
    item = dict(row)
    effective_status = str(item.get("status") or "active")
    if effective_status == "active" and _promo_is_expired(str(item.get("expires_at") or "")):
        effective_status = "expired"
    item["status"] = effective_status
    item["voucher_type"] = _normalize_voucher_type(item.get("voucher_type"))
    item["reward_value"] = int(item.get("reward_value") or 0)
    item["reward_name"] = _build_reward_name(item["voucher_type"], item["reward_value"], item.get("reward_name"))
    item["expires_at_text"] = _format_date_id(str(item.get("expires_at") or ""))
    item["used_at_text"] = format_order_time(str(item.get("used_at") or "")) if item.get("used_at") else ""
    item["status_label"] = {
        "active": "Aktif",
        "used": "Sudah Dipakai",
        "expired": "Kadaluwarsa",
    }.get(item["status"], item["status"])
    item["source_label"] = {
        "spin": "Roda spin",
        "redeem_code": "Kode redeem",
        "admin": "Admin",
    }.get(str(item.get("source") or "").strip(), "Voucher")
    item["can_redeem_balance"] = item["status"] == "active" and item["voucher_type"] == "balance"
    item["can_use_checkout"] = item["status"] == "active" and item["voucher_type"] == "discount"
    return item


def list_user_vouchers(user_id: int) -> list[dict]:
    expire_outdated_user_vouchers()
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, source, voucher_type, reward_name, reward_value, code, status, expires_at, created_at, used_at, parent_code
            FROM user_vouchers
            WHERE user_id = ?
            ORDER BY
              CASE status WHEN 'active' THEN 0 WHEN 'used' THEN 1 ELSE 2 END,
              id DESC
            """,
            (int(user_id),),
        ).fetchall()
        return [serialize_user_voucher(dict(row)) for row in rows]


def list_checkout_discount_vouchers(user_id: int) -> list[dict]:
    return [item for item in list_user_vouchers(int(user_id)) if item.get("can_use_checkout")]


def get_user_voucher(voucher_id: int, user_id: int | None = None) -> dict | None:
    expire_outdated_user_vouchers()
    with connect_db() as conn:
        if user_id is None:
            row = conn.execute(
                """
                SELECT id, user_id, source, voucher_type, reward_name, reward_value, code, status, expires_at, created_at, used_at, parent_code
                FROM user_vouchers
                WHERE id = ?
                """,
                (int(voucher_id),),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT id, user_id, source, voucher_type, reward_name, reward_value, code, status, expires_at, created_at, used_at, parent_code
                FROM user_vouchers
                WHERE id = ? AND user_id = ?
                """,
                (int(voucher_id), int(user_id)),
            ).fetchone()
        return serialize_user_voucher(dict(row)) if row else None


def create_user_voucher(
    user_id: int,
    voucher_type: str,
    reward_value: int,
    reward_name: str | None = None,
    code: str | None = None,
    expires_at: str | None = None,
    source: str = "spin",
    parent_code: str | None = None,
) -> dict:
    vtype = _normalize_voucher_type(voucher_type)
    value = int(reward_value or 0)
    if value <= 0:
        raise ValueError("Nilai voucher harus lebih dari 0.")
    reward = _build_reward_name(vtype, value, reward_name)
    code_value = str(code or "").strip().upper() or _generate_unique_reward_code()
    expires_iso = _parse_date_any(str(expires_at or "").strip()) or _random_spin_expiry_iso()
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO user_vouchers (
              user_id, source, voucher_type, reward_name, reward_value, code, status, expires_at, created_at, used_at, parent_code
            ) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, NULL, ?)
            """,
            (
                int(user_id),
                str(source or "spin").strip(),
                vtype,
                reward,
                value,
                code_value,
                expires_iso,
                now,
                str(parent_code or "").strip().upper(),
            ),
        )
        conn.commit()
        return get_user_voucher(int(cur.lastrowid))


def _voucher_type_label(voucher_type: str) -> str:
    return "Voucher Diskon" if _normalize_voucher_type(voucher_type) == "discount" else "Saldo S+"


def serialize_redeem_code(row: dict) -> dict:
    item = dict(row)
    item["voucher_type"] = _normalize_voucher_type(item.get("voucher_type"))
    item["voucher_type_label"] = _voucher_type_label(item["voucher_type"])
    item["reward_value"] = int(item.get("reward_value") or 0)
    item["reward_name"] = _build_reward_name(item["voucher_type"], item["reward_value"], item.get("reward_name"))
    item["quota"] = int(item.get("quota") or 0)
    item["used"] = int(item.get("used") or 0)
    item["remaining"] = max(0, item["quota"] - item["used"])
    expired = _promo_is_expired(str(item.get("expires_at") or ""))
    active = bool(int(item.get("is_active") or 0)) and not expired and item["remaining"] > 0
    item["is_active"] = 1 if active else 0
    item["status_label"] = "Aktif" if active else ("Kadaluwarsa" if expired else "Nonaktif")
    item["expires_at_text"] = _format_date_id(str(item.get("expires_at") or ""))
    return item


def list_redeem_codes() -> list[dict]:
    expire_outdated_redeem_codes()
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT id, code, voucher_type, reward_name, reward_value, quota, used, expires_at, is_active, created_at, updated_at
            FROM redeem_codes
            ORDER BY id DESC
            """
        ).fetchall()
        return [serialize_redeem_code(dict(row)) for row in rows]


def get_redeem_code(code: str) -> dict | None:
    expire_outdated_redeem_codes()
    value = str(code or "").strip().upper()
    if not value:
        return None
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT id, code, voucher_type, reward_name, reward_value, quota, used, expires_at, is_active, created_at, updated_at
            FROM redeem_codes
            WHERE UPPER(code)=UPPER(?)
            """,
            (value,),
        ).fetchone()
        return serialize_redeem_code(dict(row)) if row else None


def create_redeem_code(
    code: str,
    voucher_type: str,
    reward_value: int,
    quota: int,
    expires_at: str,
    reward_name: str | None = None,
) -> tuple[bool, str]:
    code_value = str(code or "").strip().upper()
    if not code_value:
        code_value = _generate_unique_reward_code()
    if not re.fullmatch(r"[A-Z0-9_]{3,24}", code_value or ""):
        return False, "Kode redeem harus 3-24 karakter (A-Z, 0-9, underscore)."
    value = int(reward_value or 0)
    limit = int(quota or 0)
    vtype = _normalize_voucher_type(voucher_type)
    if vtype == "discount":
        if value <= 0 or value > 90:
            return False, "Diskon voucher harus 1-90%."
    else:
        if value <= 0:
            return False, "Nominal saldo voucher harus lebih dari 0."
    if limit <= 0:
        return False, "Kuota kode redeem harus lebih dari 0."
    expires_iso = _parse_date_any(expires_at)
    if not expires_iso:
        return False, "Format exp tidak valid. Contoh: 23:59/20/07/2026."
    if get_local_promo(code_value):
        return False, "Kode sudah dipakai di promo lain."
    if get_redeem_code(code_value):
        return False, "Kode redeem sudah ada."
    now = datetime.now(timezone.utc).isoformat()
    reward = _build_reward_name(vtype, value, reward_name)
    with connect_db() as conn:
        conn.execute(
            """
            INSERT INTO redeem_codes (
              code, voucher_type, reward_name, reward_value, quota, used, expires_at, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 0, ?, 1, ?, ?)
            """,
            (code_value, vtype, reward, value, limit, expires_iso, now, now),
        )
        conn.commit()
    return True, code_value


def delete_redeem_code(code: str) -> tuple[bool, str]:
    code_value = str(code or "").strip().upper()
    if not code_value:
        return False, "Kode redeem tidak valid."
    with connect_db() as conn:
        row = conn.execute(
            "SELECT 1 FROM redeem_codes WHERE UPPER(code)=UPPER(?)",
            (code_value,),
        ).fetchone()
        if not row:
            return False, "Kode redeem tidak ditemukan."
        conn.execute("DELETE FROM redeem_code_claims WHERE UPPER(redeem_code)=UPPER(?)", (code_value,))
        conn.execute("DELETE FROM redeem_codes WHERE UPPER(code)=UPPER(?)", (code_value,))
        conn.commit()
    return True, code_value


def claim_redeem_code_for_user(user_id: int, redeem_code: str) -> tuple[bool, str, dict | None]:
    expire_outdated_redeem_codes()
    code_value = str(redeem_code or "").strip().upper()
    if not code_value:
        return False, "Masukkan kode redeem dulu.", None
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT id, code, voucher_type, reward_name, reward_value, quota, used, expires_at, is_active
            FROM redeem_codes
            WHERE UPPER(code)=UPPER(?)
            """,
            (code_value,),
        ).fetchone()
        if not row:
            return False, "Kode redeem tidak ditemukan.", None
        item = serialize_redeem_code(dict(row))
        if not item.get("is_active"):
            return False, "Kode redeem sudah tidak aktif.", None
        claimed = conn.execute(
            "SELECT 1 FROM redeem_code_claims WHERE UPPER(redeem_code)=UPPER(?) AND user_id = ?",
            (code_value, int(user_id)),
        ).fetchone()
        if claimed:
            return False, "Kode redeem ini sudah pernah kamu klaim.", None
        voucher = create_user_voucher(
            user_id=int(user_id),
            voucher_type=item["voucher_type"],
            reward_value=int(item["reward_value"]),
            reward_name=item["reward_name"],
            code=item["code"],
            expires_at=item["expires_at"],
            source="redeem_code",
            parent_code=item["code"],
        )
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO redeem_code_claims (redeem_code, user_id, claimed_at, created_voucher_code) VALUES (?, ?, ?, ?)",
            (code_value, int(user_id), now, str(voucher.get("code") or "")),
        )
        conn.execute(
            "UPDATE redeem_codes SET used = used + 1, updated_at = ? WHERE UPPER(code)=UPPER(?)",
            (now, code_value),
        )
        conn.commit()
        expire_outdated_redeem_codes()
        return True, "OK", voucher


def check_user_discount_voucher(code: str, user_id: int) -> tuple[bool, str, int]:
    expire_outdated_user_vouchers()
    code_value = str(code or "").strip().upper()
    if not code_value:
        return False, "Kode voucher tidak valid.", 0
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT id, user_id, source, voucher_type, reward_name, reward_value, code, status, expires_at, created_at, used_at, parent_code
            FROM user_vouchers
            WHERE user_id = ? AND UPPER(code)=UPPER(?) AND voucher_type = 'discount'
            ORDER BY id DESC
            LIMIT 1
            """,
            (int(user_id), code_value),
        ).fetchone()
        if not row:
            return False, "Kode voucher tidak ditemukan.", 0
        item = serialize_user_voucher(dict(row))
        if item["status"] == "used":
            return False, "Voucher diskon ini sudah dipakai.", 0
        if item["status"] == "expired":
            return False, "Voucher diskon ini sudah kadaluwarsa.", 0
        return True, "OK", int(item.get("reward_value") or 0)


def consume_user_discount_voucher(code: str, user_id: int) -> tuple[bool, str]:
    ok, msg, _percent = check_user_discount_voucher(code, user_id)
    if not ok:
        return False, msg
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        conn.execute(
            """
            UPDATE user_vouchers
            SET status = 'used', used_at = ?
            WHERE user_id = ? AND UPPER(code)=UPPER(?) AND voucher_type = 'discount' AND status = 'active'
            """,
            (now, int(user_id), str(code or "").strip().upper()),
        )
        conn.commit()
    return True, "OK"


def redeem_balance_voucher(voucher_id: int, user_id: int, username: str) -> tuple[bool, str, int]:
    voucher = get_user_voucher(voucher_id, user_id=user_id)
    if not voucher:
        return False, "Voucher tidak ditemukan.", get_user_saldo(username)
    if voucher.get("voucher_type") != "balance":
        return False, "Voucher ini bukan saldo langsung.", get_user_saldo(username)
    if voucher.get("status") == "used":
        return False, "Voucher ini sudah dipakai.", get_user_saldo(username)
    if voucher.get("status") == "expired":
        return False, "Voucher ini sudah kadaluwarsa.", get_user_saldo(username)
    ensure_user_saldo(username)
    new_balance = add_user_saldo(username, int(voucher.get("reward_value") or 0))
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        conn.execute(
            "UPDATE user_vouchers SET status = 'used', used_at = ? WHERE id = ?",
            (now, int(voucher_id)),
        )
        conn.commit()
    return True, "OK", new_balance


def perform_spin_for_user(user_id: int, username: str) -> tuple[bool, str, dict | None]:
    if int(get_user_spin_tokens(username) or 0) < SPIN_COST_PER_ROLL:
        return False, f"{SPIN_TOKEN_NAME} kamu tidak cukup untuk spin.", None
    ok_token, token_left = deduct_user_spin_tokens(username, SPIN_COST_PER_ROLL)
    if not ok_token:
        return False, f"{SPIN_TOKEN_NAME} kamu tidak cukup untuk spin.", None
    picked = random.choices(
        SPIN_WHEEL_SEGMENTS,
        weights=[float(item["weight"]) for item in SPIN_WHEEL_SEGMENTS],
        k=1,
    )[0]
    expires_iso = _random_spin_expiry_iso()
    reward_code = _generate_unique_reward_code()
    voucher = create_user_voucher(
        user_id=int(user_id),
        voucher_type=str(picked["type"]),
        reward_value=int(picked["value"]),
        reward_name=str(picked["name"]),
        code=reward_code,
        expires_at=expires_iso,
        source="spin",
    )
    segment_index = 0
    for idx, item in enumerate(SPIN_WHEEL_SEGMENTS):
        if item["name"] == picked["name"] and int(item["value"]) == int(picked["value"]):
            segment_index = idx
            break
    segment_angle = 360 / len(SPIN_WHEEL_SEGMENTS)
    stop_angle = (segment_index * segment_angle) + (segment_angle / 2)
    result = {
        "voucher": voucher,
        "reward_name": voucher["reward_name"],
        "reward_code": reward_code,
        "expires_at_text": voucher["expires_at_text"],
        "message": f"🎉 SELAMAT! Kamu dapat {voucher['reward_name']} | Kode Redeem: {reward_code} | Berlaku sampai: {voucher['expires_at_text']}",
        "segment_index": segment_index,
        "stop_angle": stop_angle,
        "spin_tokens": token_left,
    }
    return True, "OK", result


def resolve_checkout_discount(code: str, username: str, user_id: int) -> tuple[bool, str, int, str | None]:
    code_value = str(code or "").strip().upper()
    if not code_value:
        return True, "OK", 0, None

    voucher_ok, voucher_msg, voucher_percent = check_user_discount_voucher(code_value, user_id)
    if voucher_ok:
        return True, "OK", int(voucher_percent or 0), "voucher"

    local = get_local_promo(code_value)
    if local:
        okp, msgp, percent = check_local_promo(code_value, username)
        if not okp:
            return False, msgp or "Kode promo tidak valid.", 0, None
        return True, "OK", int(percent or 0), "local"

    if not PROMO_API_BASE:
        return False, voucher_msg if voucher_msg != "Kode voucher tidak ditemukan." else "Kode promo tidak tersedia.", 0, None

    try:
        resp = requests.post(
            f"{PROMO_API_BASE}/api/promo/check",
            json={"kode_promo": code_value, "username": username},
            timeout=4,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("valid"):
            return False, str(data.get("pesan") or "Kode promo tidak valid."), 0, None
        return True, "OK", int(data.get("nilai_diskon") or 0), "external"
    except Exception:
        return False, "Gagal cek promo. Coba lagi.", 0, None


def consume_checkout_discount(code: str, username: str, user_id: int, source: str | None) -> tuple[bool, str]:
    code_value = str(code or "").strip().upper()
    source_value = str(source or "").strip().lower()
    if not code_value or not source_value:
        return True, "OK"
    if source_value == "voucher":
        return consume_user_discount_voucher(code_value, user_id)
    if source_value == "local":
        okc, msgc, _pct = apply_local_promo(code_value, username)
        return okc, msgc or "Promo gagal dipakai."
    if source_value == "external":
        try:
            resp = requests.post(
                f"{PROMO_API_BASE}/api/promo/apply",
                json={"kode_promo": code_value, "username": username},
                timeout=4,
            )
            resp.raise_for_status()
            data = resp.json()
            if not data.get("valid"):
                return False, str(data.get("pesan") or "Kode promo tidak valid.")
            return True, "OK"
        except Exception:
            return False, "Gagal pakai promo. Coba lagi."
    return True, "OK"

def init_db():
    with connect_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              username TEXT UNIQUE NOT NULL,
              email TEXT NOT NULL,
              password_hash TEXT NOT NULL,
              display_name TEXT NOT NULL,
              profile_photo TEXT,
              is_admin INTEGER NOT NULL DEFAULT 0,
              is_banned INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              user_id INTEGER NOT NULL,
              game TEXT NOT NULL,
              game_name TEXT NOT NULL DEFAULT 'Free Fire',
              nominal TEXT NOT NULL,
              price_text TEXT NOT NULL,
              charged_amount INTEGER NOT NULL DEFAULT 0,
              game_id TEXT NOT NULL,
              game_account_name TEXT NOT NULL,
              status TEXT NOT NULL,
              refund_processed INTEGER NOT NULL DEFAULT 0,
              wa_sent INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
              setting_key TEXT PRIMARY KEY,
              setting_value TEXT,
              updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS premium_stock (
              product_code TEXT PRIMARY KEY,
              stock_count INTEGER NOT NULL DEFAULT 0,
              updated_at TEXT NOT NULL
            );
            """
        )

        # ===== Promo codes (internal) =====
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS promo_codes (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              code TEXT UNIQUE NOT NULL,
              discount_percent INTEGER NOT NULL DEFAULT 0,
              quota INTEGER NOT NULL DEFAULT 0,
              used INTEGER NOT NULL DEFAULT 0,
              expires_on TEXT NOT NULL,
              is_active INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS promo_redemptions (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              code TEXT NOT NULL,
              username TEXT NOT NULL,
              used_at TEXT NOT NULL,
              UNIQUE(code, username)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_vouchers (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              user_id INTEGER NOT NULL,
              source TEXT NOT NULL DEFAULT 'spin',
              voucher_type TEXT NOT NULL DEFAULT 'balance',
              reward_name TEXT NOT NULL,
              reward_value INTEGER NOT NULL DEFAULT 0,
              code TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'active',
              expires_at TEXT NOT NULL,
              created_at TEXT NOT NULL,
              used_at TEXT,
              parent_code TEXT,
              FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS redeem_codes (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              code TEXT UNIQUE NOT NULL,
              voucher_type TEXT NOT NULL DEFAULT 'balance',
              reward_name TEXT NOT NULL,
              reward_value INTEGER NOT NULL DEFAULT 0,
              quota INTEGER NOT NULL DEFAULT 1,
              used INTEGER NOT NULL DEFAULT 0,
              expires_at TEXT NOT NULL,
              is_active INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS redeem_code_claims (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              redeem_code TEXT NOT NULL,
              user_id INTEGER NOT NULL,
              claimed_at TEXT NOT NULL,
              created_voucher_code TEXT NOT NULL,
              UNIQUE(redeem_code, user_id)
            );
            """
        )

        # ===== Migrasi schema (untuk yang sudah punya DB lama) =====
        # SQLite: CREATE TABLE IF NOT EXISTS tidak akan menambah kolom baru.
        user_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}

        def add_user_col(name: str, ddl: str):
            if name not in user_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {ddl}")

        add_user_col("display_name", "display_name TEXT")
        add_user_col("profile_photo", "profile_photo TEXT")
        add_user_col("is_admin", "is_admin INTEGER NOT NULL DEFAULT 0")
        add_user_col("is_banned", "is_banned INTEGER NOT NULL DEFAULT 0")
        add_user_col("created_at", "created_at TEXT")

        # Isi nilai default untuk row lama (kalau null)
        now = datetime.now(timezone.utc).isoformat()
        if "display_name" in {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}:
            conn.execute("UPDATE users SET display_name = username WHERE display_name IS NULL OR display_name = ''")
        if "created_at" in {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}:
            conn.execute("UPDATE users SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

        order_cols = {row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()}

        def add_order_col(name: str, ddl: str):
            if name not in order_cols:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {ddl}")

        add_order_col("game", "game TEXT")
        # kompatibilitas DB lama yang punya kolom game_name (NOT NULL)
        add_order_col("game_name", "game_name TEXT")
        add_order_col("nominal", "nominal TEXT")
        add_order_col("price_text", "price_text TEXT")
        add_order_col("charged_amount", "charged_amount INTEGER NOT NULL DEFAULT 0")
        add_order_col("game_id", "game_id TEXT")
        add_order_col("game_account_name", "game_account_name TEXT")
        add_order_col("premium_product_code", "premium_product_code TEXT")
        add_order_col("status", "status TEXT NOT NULL DEFAULT 'waiting'")
        add_order_col("refund_processed", "refund_processed INTEGER NOT NULL DEFAULT 0")
        add_order_col("wa_sent", "wa_sent INTEGER NOT NULL DEFAULT 0")
        add_order_col("created_at", "created_at TEXT")
        add_order_col("updated_at", "updated_at TEXT")

        # Backfill timestamp untuk row lama
        conn.execute("UPDATE orders SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
        conn.execute("UPDATE orders SET updated_at = created_at WHERE updated_at IS NULL OR updated_at = ''")
        # Pastikan game_name selalu terisi (untuk menghindari NOT NULL constraint failed)
        conn.execute(
            "UPDATE orders SET game_name = 'Free Fire' WHERE game_name IS NULL OR game_name = ''"
        )
        conn.execute("UPDATE orders SET refund_processed = 0 WHERE refund_processed IS NULL")

        for row in conn.execute("SELECT id, price_text, charged_amount FROM orders").fetchall():
            charged_amount = int(row["charged_amount"] or 0)
            if charged_amount > 0:
                continue
            price_amount = _parse_rupiah_any(row["price_text"] or "")
            conn.execute("UPDATE orders SET charged_amount = ? WHERE id = ?", (price_amount, row["id"]))

        _seed_premium_stock_rows(conn)
        conn.commit()


def ensure_admin_seed(username: str, password: str):
    with connect_db() as conn:
        row = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if row:
            return
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO users (username, email, password_hash, display_name, profile_photo, is_admin, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                f"{username}@nxs.local",
                generate_password_hash(password),
                f"Admin {BRAND_SHORT.upper()}",
                None,
                1,
                now,
            ),
        )
        conn.commit()
    try:
        ensure_admin_rich(username)
    except Exception:
        pass


def get_user_by_id(user_id: int):
    with connect_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def get_user_by_username(username: str):
    with connect_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None


def admin_reset_user_password(username: str, new_password: str) -> tuple[bool, str]:
    uname = str(username or "").strip()
    password = str(new_password or "").strip()
    if not uname:
        return False, "Username tidak valid."
    if len(password) < 4:
        return False, "Password baru minimal 4 karakter."
    with connect_db() as conn:
        row = conn.execute(
            "SELECT id, is_admin FROM users WHERE username = ?",
            (uname,),
        ).fetchone()
        if not row or int(row["is_admin"] or 0):
            return False, "User tidak ditemukan."
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (generate_password_hash(password), uname),
        )
        conn.commit()
    return True, "OK"


def create_user(username: str, email: str, password: str):
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO users (username, email, password_hash, display_name, profile_photo, is_admin, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                email,
                generate_password_hash(password),
                username,
                None,
                0,
                now,
            ),
        )
        conn.commit()
        new_id = cur.lastrowid
    # Pastikan user punya saldo default 0
    try:
        ensure_user_saldo(username)
    except Exception:
        pass
    return new_id


def update_user_profile(user_id: int, display_name: str, email: str, new_password: str | None, photo_filename: str | None):
    fields = ["display_name = ?", "email = ?"]
    params = [display_name, email]
    if new_password:
        fields.append("password_hash = ?")
        params.append(generate_password_hash(new_password))
    if photo_filename:
        fields.append("profile_photo = ?")
        params.append(photo_filename)
    params.append(user_id)
    with connect_db() as conn:
        conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", params)
        conn.commit()


def set_user_ban_status(username: str, is_banned: bool) -> tuple[bool, str]:
    uname = str(username or "").strip()
    if not uname:
        return False, "Username tidak valid."
    with connect_db() as conn:
        row = conn.execute("SELECT id, is_admin FROM users WHERE username = ?", (uname,)).fetchone()
        if not row:
            return False, "User tidak ditemukan."
        if int(row["is_admin"] or 0):
            return False, "Akun admin tidak bisa diban."
        conn.execute("UPDATE users SET is_banned = ? WHERE username = ?", (1 if is_banned else 0, uname))
        conn.commit()
    return True, "OK"


def create_order(
    user_id: int,
    nominal: str,
    price_text: str,
    game_id: str,
    game_account_name: str,
    charged_amount: int | None = None,
    service_name: str = "Free Fire",
    premium_product_code: str | None = None,
):
    now = datetime.now(timezone.utc).isoformat()
    charge_amount_value = int(charged_amount if charged_amount is not None else _parse_rupiah_any(price_text))
    # Insert adaptif untuk DB lama/baru (mis. kolom game_name NOT NULL)
    with connect_db() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(orders)").fetchall()}
        insert_cols = []
        insert_vals = []

        def add(col: str, val):
            if col in cols:
                insert_cols.append(col)
                insert_vals.append(val)

        add("user_id", user_id)
        add("game", service_name)
        add("game_name", service_name)
        add("nominal", nominal)
        add("price_text", price_text)
        add("charged_amount", charge_amount_value)
        add("game_id", game_id)
        add("game_account_name", game_account_name)
        add("premium_product_code", (premium_product_code or "").strip().lower())
        add("status", "waiting")
        add("refund_processed", 0)
        add("wa_sent", 0)
        add("created_at", now)
        add("updated_at", now)

        placeholders = ", ".join(["?"] * len(insert_cols))
        sql = f"INSERT INTO orders ({', '.join(insert_cols)}) VALUES ({placeholders})"
        cur = conn.execute(sql, tuple(insert_vals))
        conn.commit()
        return get_order(cur.lastrowid)


def auto_complete_sent_orders():
    """Otomatis pindahkan status order berdasarkan waktu tunggu."""
    global _last_order_autocomplete_at
    now_ts = time.time()
    with _order_autocomplete_lock:
        if (now_ts - _last_order_autocomplete_at) < ORDER_AUTOCOMPLETE_INTERVAL_SECONDS:
            return
        _last_order_autocomplete_at = now_ts
    now_dt = datetime.now(timezone.utc)
    sent_threshold = (now_dt - timedelta(minutes=AUTO_DONE_MINUTES)).isoformat()
    done_wait_threshold = (now_dt - timedelta(minutes=AUTO_CONFIRM_DONE_MINUTES)).isoformat()
    now = now_dt.isoformat()
    with connect_db() as conn:
        conn.execute(
            """
            UPDATE orders
            SET status = ?, updated_at = ?
            WHERE status = 'sent' AND updated_at <= ?
            """,
            ("done_wait", now, sent_threshold),
        )
        conn.execute(
            """
            UPDATE orders
            SET status = ?, updated_at = ?
            WHERE status = 'done_wait' AND updated_at <= ?
            """,
            ("done", now, done_wait_threshold),
        )
        conn.commit()


def list_registered_accounts(limit: int | None = None):
    saldo_users = _load_all_saldo_users()
    sql = """
        SELECT id, username, email, display_name, created_at, is_banned
        FROM users
        WHERE is_admin = 0
        ORDER BY id DESC
        """
    params: tuple = ()
    if limit and int(limit) > 0:
        sql += "\nLIMIT ?"
        params = (int(limit),)
    with connect_db() as conn:
        rows = conn.execute(sql, params).fetchall()
        accounts = []
        for row in rows:
            item = dict(row)
            saldo_data = saldo_users.get(item.get("username") or "") or {}
            saldo = int(saldo_data.get("saldo") or 0)
            item["saldo"] = saldo
            item["saldo_text"] = _format_rupiah(saldo)
            item["is_banned"] = bool(item.get("is_banned"))
            accounts.append(item)
        return accounts


def get_setting(setting_key: str, default: str | None = None):
    key = str(setting_key or "")
    now_ts = time.time()
    with _settings_cache_lock:
        cached = _settings_cache.get(key)
        if cached and (now_ts - cached[1]) <= SETTINGS_CACHE_TTL_SECONDS:
            cached_value = cached[0]
            return default if cached_value is None else cached_value
    with connect_db() as conn:
        row = conn.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key = ?",
            (key,),
        ).fetchone()
        value = row["setting_value"] if row else None
    with _settings_cache_lock:
        _settings_cache[key] = (value, now_ts)
    return default if value is None else value


def set_setting(setting_key: str, setting_value: str | None):
    key = str(setting_key or "")
    now = datetime.now(timezone.utc).isoformat()
    with connect_db() as conn:
        if setting_value is None:
            conn.execute("DELETE FROM app_settings WHERE setting_key = ?", (key,))
        else:
            conn.execute(
                """
                INSERT INTO app_settings (setting_key, setting_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                  setting_value = excluded.setting_value,
                  updated_at = excluded.updated_at
                """,
                (key, setting_value, now),
            )
        conn.commit()
    with _settings_cache_lock:
        _settings_cache[key] = (setting_value, time.time())


PROFIT_ADJUSTMENTS_SETTING_KEY = "profit_adjustments_json"


def _normalize_profit_adjustment_kind(value: str | None) -> str:
    kind = str(value or "deduct").strip().lower()
    return "add" if kind == "add" else "deduct"


def list_profit_adjustments(limit: int | None = None) -> list[dict]:
    raw = get_setting(PROFIT_ADJUSTMENTS_SETTING_KEY, "[]") or "[]"
    try:
        items = json.loads(raw)
    except Exception:
        items = []
    cleaned = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        amount = int(item.get("amount") or 0)
        if amount <= 0:
            continue
        created_at = str(item.get("created_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        note = str(item.get("note") or "").strip()
        kind = _normalize_profit_adjustment_kind(item.get("kind"))
        cleaned.append(
            {
                "id": str(item.get("id") or f"profit_{int(time.time() * 1000)}"),
                "kind": kind,
                "kind_label": "Tambah Profit" if kind == "add" else "Potong Profit",
                "amount_prefix": "+" if kind == "add" else "-",
                "amount": amount,
                "amount_text": _format_rupiah(amount),
                "note": note,
                "created_at": created_at,
                "created_at_text": format_order_time(created_at),
            }
        )
    cleaned.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    return cleaned[:limit] if limit else cleaned


def add_profit_adjustment(amount: int, note: str = "", kind: str = "deduct") -> dict:
    amt = int(amount or 0)
    if amt <= 0:
        raise ValueError("Nominal penyesuaian profit harus lebih dari 0.")
    normalized_kind = _normalize_profit_adjustment_kind(kind)
    items = list_profit_adjustments(limit=None)
    created_at = datetime.now(timezone.utc).isoformat()
    entry = {
        "id": f"profit_{int(time.time() * 1000)}",
        "kind": normalized_kind,
        "amount": amt,
        "note": str(note or "").strip()[:120],
        "created_at": created_at,
    }
    items.insert(0, entry)
    set_setting(
        PROFIT_ADJUSTMENTS_SETTING_KEY,
        json.dumps(
            [
                {
                    "id": item.get("id"),
                    "kind": _normalize_profit_adjustment_kind(item.get("kind")),
                    "amount": int(item.get("amount") or 0),
                    "note": str(item.get("note") or "").strip(),
                    "created_at": str(item.get("created_at") or "").strip(),
                }
                for item in items
            ],
            ensure_ascii=False,
        ),
    )
    entry["kind_label"] = "Tambah Profit" if normalized_kind == "add" else "Potong Profit"
    entry["amount_prefix"] = "+" if normalized_kind == "add" else "-"
    entry["amount_text"] = _format_rupiah(amt)
    entry["created_at_text"] = format_order_time(created_at)
    return entry


def format_order_time(iso_value: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_value)
        return dt.astimezone().strftime("%d-%m-%Y %H:%M:%S")
    except Exception:
        return iso_value


def send_new_order_telegram_notifications(app: Flask, order: dict | None, buyer: dict | None = None):
    if not order:
        app.logger.warning("Notifikasi dilewati karena data order kosong.")
        return
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_IDS:
        app.logger.info("Notifikasi dilewati: token bot atau chat id belum diatur.")
        return

    service_name_raw = str(order.get("game") or "").strip()
    service_name_key = service_name_raw.lower()
    if "mobile legends" in service_name_key:
        telegram_service_label = "Top Up ML"
    elif "roblox" in service_name_key:
        telegram_service_label = "Top Up Roblox"
    elif "free fire" in service_name_key:
        telegram_service_label = "Top Up Free Fire"
    elif service_name_raw == "Premium Account":
        telegram_service_label = "Premium"
    elif service_name_raw:
        telegram_service_label = service_name_raw
    else:
        telegram_service_label = "-"

    username = (
        (buyer or {}).get("username")
        or order.get("username")
        or (buyer or {}).get("display_name")
        or order.get("display_name")
        or "-"
    )
    nominal = order.get("nominal") or "-"
    is_premium = str(order.get("game") or "") == "Premium Account"
    game_id = str(order.get("game_id") or "").strip() or "-"
    game_account_name_raw = str(order.get("game_account_name") or "").strip()
    game_account_name = game_account_name_raw or ("Menunggu data akun dari admin" if is_premium else "-")
    created_at = format_order_time(order.get("created_at") or "-")
    message = "\n".join(
        [
            "🛒 PESANAN BARU NEXUS STORE",
            f"👤 Pemesan: {str(username).strip() or '-'}",
            f"🎮 Layanan: {telegram_service_label}",
            f"📦 Nominal: {str(nominal).strip() or '-'}",
            f"🆔 ID Game: {str(game_id).strip() or '-'}",
            f"📝 Nama Akun: {str(game_account_name).strip() or '-'}",
            f"⏰ Waktu: {str(created_at).strip() or '-'}",
            "🔗 Panel: https://nexusstore.serveousercontent.com/admin",
        ]
    )
    for admin_chat_id in TELEGRAM_CHAT_IDS:
        payload = {
            "chat_id": admin_chat_id,
            "text": message,
            "disable_notification": False,
        }
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                json=payload,
                timeout=2,
            )
            response.raise_for_status()
            data = response.json()
            if not data.get("ok"):
                app.logger.warning("Telegram mengembalikan status gagal untuk notifikasi order baru ke chat %s.", admin_chat_id)
        except Exception as exc:
            app.logger.warning("Gagal mengirim notifikasi Telegram ke chat %s: %s", admin_chat_id, exc)


def send_new_order_telegram_notifications_async(app: Flask, order: dict | None, buyer: dict | None = None):
    def worker():
        try:
            send_new_order_telegram_notifications(app, order, buyer)
        except Exception:
            # Abaikan agar tidak mengganggu proses utama aplikasi.
            app.logger.exception("Background Telegram notifier error.")

    threading.Thread(target=worker, daemon=True, name="telegram-order-notifier").start()


def _telegram_api_post(app: Flask, method: str, payload: dict, timeout: int = 10) -> dict | None:
    if not TELEGRAM_BOT_TOKEN:
        return None
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}",
            json=payload,
            timeout=timeout,
        )
        try:
            data = response.json()
        except Exception:
            data = None

        # Telegram kadang mengembalikan 400 untuk operasi edit ketika konten sama persis.
        # Kasus ini aman untuk diabaikan (anggap sukses) agar bot tidak mengirim pesan duplikat.
        if response.status_code == 400 and str(method) == "editMessageText":
            desc = ""
            if isinstance(data, dict):
                desc = str(data.get("description") or "")
            if "message is not modified" in desc.lower():
                return {"ok": True, "result": {}}

        if response.status_code >= 400:
            # Jangan spam warning untuk error editMessageText yang umumnya tidak fatal di UI admin bot.
            if response.status_code == 400 and str(method) == "editMessageText":
                app.logger.info("Telegram API %s 400: %s", method, data)
                return None
            app.logger.warning("Telegram API %s gagal (HTTP %s): %s", method, response.status_code, data)
            return None

        if not isinstance(data, dict) or not data.get("ok"):
            app.logger.warning("Telegram API %s gagal: %s", method, data)
            return None
        return data
    except Exception as exc:
        app.logger.warning("Gagal memanggil Telegram API %s: %s", method, exc)
        return None


def _send_telegram_message(
    app: Flask,
    chat_id: str,
    text: str,
    parse_mode: str | None = None,
    reply_markup: dict | None = None,
):
    if not chat_id:
        return False
    payload = {
        "chat_id": str(chat_id),
        "text": text,
        "disable_notification": False,
    }
    if parse_mode:
        payload["parse_mode"] = str(parse_mode).strip()
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return bool(_telegram_api_post(app, "sendMessage", payload))


def _edit_telegram_message(
    app: Flask,
    chat_id: str,
    message_id: int | str,
    text: str,
    parse_mode: str | None = None,
    reply_markup: dict | None = None,
) -> bool:
    if not chat_id or not message_id:
        return False
    payload = {
        "chat_id": str(chat_id),
        "message_id": int(message_id),
        "text": text,
    }
    if parse_mode:
        payload["parse_mode"] = str(parse_mode).strip()
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return bool(_telegram_api_post(app, "editMessageText", payload))


def _delete_telegram_message(app: Flask, chat_id: str, message_id: int | str) -> bool:
    if not chat_id or not message_id:
        return False
    payload = {
        "chat_id": str(chat_id),
        "message_id": int(message_id),
    }
    return bool(_telegram_api_post(app, "deleteMessage", payload))


def _answer_telegram_callback(app: Flask, callback_query_id: str, text: str | None = None) -> bool:
    if not callback_query_id:
        return False
    payload = {"callback_query_id": str(callback_query_id)}
    if text:
        payload["text"] = str(text).strip()
    return bool(_telegram_api_post(app, "answerCallbackQuery", payload))


def send_deposit_telegram_notifications(app: Flask, deposit: dict | None):
    if not deposit:
        return
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_IDS:
        return
    username = str(deposit.get("username") or "-").strip()
    pricing = _deposit_price_breakdown(deposit.get("nominal") or 0)
    waktu = str(deposit.get("waktu") or "-").strip()
    status = str(deposit.get("status") or "-").strip()
    message = "\n".join(
        [
            "━━━━━━━━━━━━━━━━━━━━━━━",
            "🔔 PERMINTAAN DEPOSIT DITERIMA",
            f"👤 Username: {username or '-'}",
            f"💰 Deposit: Rp {pricing['nominal_text']}",
            f"🧾 Biaya admin ({pricing['admin_fee_percent']}%): Rp {pricing['admin_fee_text']}",
            f"💳 Total bayar: Rp {pricing['total_transfer_text']}",
            f"🕒 Waktu dibuat: {waktu}",
            f"📊 Status: {status}",
            "🔗 Website: https://nexusstore.serveousercontent.com/beranda",
            "🔗 Admin Panel: https://nexusstore.serveousercontent.com/admin",
            "━━━━━━━━━━━━━━━━━━━━━━━",
        ]
    )
    for admin_chat_id in TELEGRAM_CHAT_IDS:
        _send_telegram_message(app, admin_chat_id, message)


def send_deposit_telegram_notifications_async(app: Flask, deposit: dict | None):
    def worker():
        try:
            send_deposit_telegram_notifications(app, deposit)
        except Exception:
            app.logger.exception("Background Telegram notifier error (deposit).")

    threading.Thread(target=worker, daemon=True, name="telegram-deposit-notifier").start()


def _handle_admin_konfirmasi(app: Flask, chat_id: str, text: str):
    # Format: /konfirmasi <username> <jumlah>
    parts = (text or "").strip().split()
    if len(parts) != 3:
        _send_telegram_message(app, chat_id, "Format: /konfirmasi <username> <jumlah>")
        return
    username = parts[1].strip()
    amount = _parse_rupiah_any(parts[2])
    if not username or amount <= 0:
        _send_telegram_message(app, chat_id, "Format: /konfirmasi <username> <jumlah>")
        return

    user = get_user_by_username(username)
    if not user:
        _send_telegram_message(app, chat_id, f"❌ User '{username}' tidak ditemukan.")
        return

    dep = _find_latest_deposit(username=username, status="Menunggu Konfirmasi", nominal=amount)
    if not dep:
        dep = _find_latest_deposit(username=username, status="Menunggu Konfirmasi")
    if not dep:
        _send_telegram_message(app, chat_id, f"❌ Tidak ada deposit menunggu konfirmasi untuk '{username}'.")
        return

    ensure_user_saldo(username)
    new_balance = add_user_saldo(username, amount)
    _update_deposit(int(dep["id"]), {"status": "Berhasil", "keterangan": "Dikonfirmasi admin", "resolved_at": datetime.now().strftime("%d-%m-%Y %H:%M:%S")})

    user_msg = f"✅ Deposit berhasil! Saldo Anda bertambah Rp{_format_rupiah(amount)}"
    _send_telegram_message(app, chat_id, user_msg + f"\nSaldo sekarang: Rp{_format_rupiah(new_balance)}")

    user_chat_id = get_user_telegram_chat_id(username)
    if user_chat_id:
        _send_telegram_message(app, user_chat_id, user_msg + f"\nSaldo sekarang: Rp{_format_rupiah(new_balance)}")


def _handle_admin_batalkan(app: Flask, chat_id: str, text: str):
    # Format: /batalkan <username> <alasan>
    parts = (text or "").strip().split(maxsplit=2)
    if len(parts) < 3:
        _send_telegram_message(app, chat_id, "Format: /batalkan <username> <alasan>")
        return
    username = parts[1].strip()
    alasan = parts[2].strip()
    if not username or not alasan:
        _send_telegram_message(app, chat_id, "Format: /batalkan <username> <alasan>")
        return

    dep = _find_latest_deposit(username=username, status="Menunggu Konfirmasi")
    if not dep:
        _send_telegram_message(app, chat_id, f"❌ Tidak ada deposit menunggu konfirmasi untuk '{username}'.")
        return

    _update_deposit(
        int(dep["id"]),
        {"status": "Dibatalkan", "keterangan": alasan, "resolved_at": datetime.now().strftime("%d-%m-%Y %H:%M:%S")},
    )
    admin_msg = f"✅ Deposit user '{username}' dibatalkan."
    _send_telegram_message(app, chat_id, admin_msg)

    user_chat_id = get_user_telegram_chat_id(username)
    if user_chat_id:
        _send_telegram_message(app, user_chat_id, f"❌ Deposit dibatalkan: {alasan}")



def _telegram_state_key(chat_id: str) -> str:
    return f"telegram_state:{str(chat_id or '').strip()}"


def get_telegram_state(chat_id: str) -> dict:
    key = _telegram_state_key(chat_id)
    with connect_db() as conn:
        row = conn.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key = ?",
            (key,),
        ).fetchone()
        raw = row["setting_value"] if row else ""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def set_telegram_state(chat_id: str, state: dict | None):
    if not chat_id:
        return
    if not state:
        set_setting(_telegram_state_key(chat_id), None)
        return
    set_setting(_telegram_state_key(chat_id), json.dumps(state, ensure_ascii=False))


def clear_telegram_state(chat_id: str):
    set_telegram_state(chat_id, None)


def _telegram_reply_keyboard(rows: list[list[str]], one_time: bool = True) -> dict:
    keyboard = []
    for row in rows:
        keyboard.append([{"text": str(item)} for item in row])
    return {
        "keyboard": keyboard,
        "resize_keyboard": True,
        "one_time_keyboard": bool(one_time),
    }


def _telegram_remove_keyboard() -> dict:
    return {"remove_keyboard": True}


def _telegram_inline_keyboard(rows: list[list[tuple[str, str]]]) -> dict:
    inline_keyboard = []
    for row in rows:
        inline_keyboard.append(
            [{"text": str(label), "callback_data": str(callback_data)} for (label, callback_data) in row]
        )
    return {"inline_keyboard": inline_keyboard}


def _telegram_cancel_markup() -> dict:
    return _telegram_inline_keyboard([[("❌ Batal", "promo:cancel")]])


def _telegram_admin_menu_markup() -> dict:
    return _telegram_inline_keyboard(
        [
            [("🎟️ Promo Diskon", "promo:create"), ("💸 Code Redeem S+", "promo:voucher:balance")],
            [("🎫 Code Redeem Diskon", "promo:voucher:discount")],
            [("🔎 Cek Code", "promo:check"), ("📋 List Promo", "promo:list")],
            [("📋 List Redeem", "promo:redeem:list"), ("🗑️ Hapus Promo", "promo:delete")],
            [("🗑️ Hapus Redeem", "promo:redeem:delete")],
            [("❌ Batal", "promo:cancel")],
        ]
    )


def _telegram_promo_percent_markup() -> dict:
    return _telegram_inline_keyboard(
        [
            [("5%", "promo:percent:5"), ("10%", "promo:percent:10"), ("15%", "promo:percent:15")],
            [("❌ Batal", "promo:cancel")],
        ]
    )


def _telegram_promo_quota_markup() -> dict:
    return _telegram_inline_keyboard(
        [
            [("1", "promo:quota:1"), ("2", "promo:quota:2"), ("3", "promo:quota:3"), ("4", "promo:quota:4"), ("5", "promo:quota:5")],
            [("6", "promo:quota:6"), ("7", "promo:quota:7"), ("8", "promo:quota:8"), ("9", "promo:quota:9"), ("10", "promo:quota:10")],
            [("❌ Batal", "promo:cancel")],
        ]
    )


def _promo_status_label(promo: dict | None) -> str:
    if not promo:
        return "Tidak ditemukan"
    quota = int(promo.get("quota") or 0)
    used = int(promo.get("used") or 0)
    if not int(promo.get("is_active") or 0):
        return "Nonaktif"
    if _promo_is_expired(promo.get("expires_on") or ""):
        return "Expired"
    if quota > 0 and used >= quota:
        return "Kuota habis"
    return "Aktif"


def _build_promo_created_message(code: str, percent: int, quota: int, exp_display: str) -> str:
    return "\n".join(
        [
            "🎟️ *PROMO DISKON BARU DIBUAT!*",
            "━━━━━━━━━━━━━━━━━━━━━━━",
            f"🎫 Kode: {str(code or '').strip().upper()}",
            f"💰 Diskon: {int(percent or 0)}%",
            f"📊 Kuota: {int(quota or 0)}",
            f"🗓️ Exp: {str(exp_display or '-').strip()}",
            "━━━━━━━━━━━━━━━━━━━━━━━",
            "Gunakan kode ini sekarang sebelum kehabisan! 🚀",
            "🌐 https://nexusstore.serveousercontent.com/beranda",
        ]
    )


def _build_promo_check_message(promo: dict) -> str:
    quota = int(promo.get("quota") or 0)
    used = int(promo.get("used") or 0)
    return "\n".join(
        [
            "🔎 HASIL CEK KODE PROMO",
            "━━━━━━━━━━━━━━━━━━━━━━━",
            f"🎫 Kode: {str(promo.get('code') or '-').strip().upper()}",
            f"💰 Diskon: {int(promo.get('discount_percent') or 0)}%",
            f"📊 Kuota: {used}/{quota} terpakai",
            f"📦 Sisa: {max(0, quota - used)}",
            f"🗓️ Exp: {_format_date_id(str(promo.get('expires_on') or ''))}",
            f"📌 Status: {_promo_status_label(promo)}",
            "━━━━━━━━━━━━━━━━━━━━━━━",
            "🌐 https://nexusstore.serveousercontent.com/beranda",
        ]
    )


def _build_promo_list_message(promos: list[dict]) -> str:
    if not promos:
        return "\n".join(
            [
                "📋 DAFTAR PROMO",
                "━━━━━━━━━━━━━━━━━━━━━━━",
                "Belum ada kode promo aktif.",
                "━━━━━━━━━━━━━━━━━━━━━━━",
                "🌐 https://nexusstore.serveousercontent.com/beranda",
            ]
        )

    lines = [
        "📋 DAFTAR PROMO",
        "━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for promo in promos[:20]:
        quota = int(promo.get("quota") or 0)
        used = int(promo.get("used") or 0)
        lines.extend(
            [
                f"🎫 {str(promo.get('code') or '-').strip().upper()}",
                f"💰 {int(promo.get('discount_percent') or 0)}% | 📦 {max(0, quota - used)}/{quota} | 🗓️ {_format_date_id(str(promo.get('expires_on') or ''))}",
                f"📌 {_promo_status_label(promo)}",
                "━━━━━━━━━━━━━━━━━━━━━━━",
            ]
        )
    lines.append("🌐 https://nexusstore.serveousercontent.com/beranda")
    return "\n".join(lines)



def _build_redeem_code_created_message(code: str, voucher_type: str, reward_value: int, quota: int, exp_display: str, reward_name: str | None = None) -> str:
    return "\n".join(
        [
            "🎟️ *KODE REDEEM BARU DIBUAT!*",
            "━━━━━━━━━━━━━━━━━━━━━━━",
            f"🎫 Kode: {str(code or '').strip().upper()}",
            f"🧩 Jenis: {_voucher_type_label(voucher_type)}",
            f"🎁 Hadiah: {_build_reward_name(voucher_type, reward_value, reward_name)}",
            f"📊 Kuota: {int(quota or 0)}",
            f"🗓️ Exp: {str(exp_display or '-').strip()}",
            "━━━━━━━━━━━━━━━━━━━━━━━",
            "🌐 https://nexusstore.serveousercontent.com/beranda",
        ]
    )


def _build_redeem_code_list_message(rows: list[dict]) -> str:
    if not rows:
        return "\n".join(
            [
                "📋 DAFTAR KODE REDEEM",
                "━━━━━━━━━━━━━━━━━━━━━━━",
                "Belum ada kode redeem custom.",
                "━━━━━━━━━━━━━━━━━━━━━━━",
                "🌐 https://nexusstore.serveousercontent.com/beranda",
            ]
        )
    lines = ["📋 DAFTAR KODE REDEEM", "━━━━━━━━━━━━━━━━━━━━━━━"]
    for item in rows[:20]:
        lines.extend(
            [
                f"🎫 {item['code']}",
                f"🎁 {item['reward_name']} | {_voucher_type_label(item['voucher_type'])}",
                f"📦 {item['remaining']}/{item['quota']} | 🗓️ {item['expires_at_text']}",
                f"📌 {item['status_label']}",
                "━━━━━━━━━━━━━━━━━━━━━━━",
            ]
        )
    lines.append("🌐 https://nexusstore.serveousercontent.com/beranda")
    return "\n".join(lines)

def _send_or_edit_telegram_message(
    app: Flask,
    chat_id: str,
    text: str,
    reply_markup: dict | None = None,
    parse_mode: str | None = None,
    message_id: int | str | None = None,
) -> bool:
    if message_id:
        ok = _edit_telegram_message(
            app,
            chat_id,
            message_id,
            text,
            parse_mode=parse_mode,
            reply_markup=reply_markup,
        )
        if ok:
            return True
    return _send_telegram_message(
        app,
        chat_id,
        text,
        parse_mode=parse_mode,
        reply_markup=reply_markup,
    )


def _telegram_admin_main_keyboard() -> dict:
    return _telegram_reply_keyboard(
        [
            ["📦 Order", "🧾 Deposit"],
            ["🎟️ Promo", "👥 User"],
            ["🖼️ Background", "📈 Profit"],
            ["❌ Batal"],
        ],
        one_time=False,
    )


def _telegram_admin_main_inline_markup() -> dict:
    return _telegram_inline_keyboard(
        [
            [("📦 Order", "admin:menu:orders"), ("🧾 Deposit", "admin:menu:deposits")],
            [("🎟️ Promo", "promo:menu"), ("👥 User", "admin:menu:users")],
            [("🖼️ Background", "admin:menu:background"), ("📈 Profit", "admin:menu:profit")],
        ]
    )


def _telegram_back_main_markup() -> dict:
    return _telegram_inline_keyboard([[("🏠 Menu Utama", "admin:menu:main")]])


def _animate_telegram_panel_change(
    app: Flask,
    chat_id: str,
    message_id: int | str | None,
    label: str = "Membuka panel...",
):
    if not chat_id or not message_id:
        return
    deleted = _delete_telegram_message(app, chat_id, message_id)
    if deleted:
        return
    _edit_telegram_message(app, chat_id, message_id, str(label).strip())


def _telegram_back_main_cancel_markup() -> dict:
    return _telegram_inline_keyboard([[("⬅️ Kembali", "admin:menu:main")], [("❌ Batal", "admin:cancel")]])


def _truncate_telegram_text(value, max_length: int = 48) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if len(text) <= max_length:
        return text
    return text[: max(1, max_length - 1)].rstrip() + "…"


def _build_admin_main_message() -> str:
    return "\n".join(
        [
            "Panel admin chatbot aktif.",
            "",
            "Semua menu utama bisa dipakai lewat tombol.",
            "Kalau ada data yang memang harus diisi manual, bot akan minta input setelah tombol dipilih.",
        ]
    )


def _send_admin_main_menu(app: Flask, chat_id: str, intro: str | None = None, message_id: int | str | None = None):
    parts = []
    if intro:
        parts.append(str(intro).strip())
    parts.append(_build_admin_main_message())
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        "\n\n".join([part for part in parts if part]),
        reply_markup=_telegram_admin_main_inline_markup(),
        message_id=message_id,
    )


def _build_admin_orders_message(limit: int = 10) -> str:
    rows = [serialize_order(r) for r in list_all_orders(limit=limit)]
    if not rows:
        return "📦 ORDER\n━━━━━━━━━━━━━━━\nBelum ada order."
    lines = ["📦 ORDER TERBARU", "━━━━━━━━━━━━━━━"]
    for item in rows:
        lines.extend(
            [
                f"#{item['id']} @{item['username']} | {item['status_label']}",
                f"🛒 {_truncate_telegram_text(item['game'], 20)} | {_truncate_telegram_text(item['nominal'], 24)}",
                f"💵 {item['price_text']}",
                "━━━━━━━━━━━━━━━",
            ]
        )
    return "\n".join(lines)


def _build_admin_orders_help_message() -> str:
    return "\n".join(
        [
            "Menu order admin.",
            "",
            "Command:",
            "• `/orders`",
            "• `/orderstatus 123 ready`",
            "• `/orderstatus 123 sent`",
            "• `/orderstatus 123 done_wait`",
            "• `/orderstatus 123 done`",
            "• `/orderstatus 123 canceled`",
            "• `/orderdata 123 email:demo | pass:demo`",
            "• `/deleteorder 123`",
            "",
            "Status valid: `waiting`, `ready`, `sent`, `done_wait`, `done`, `canceled`",
        ]
    )


def _build_admin_deposits_message(status: str | None = "Menunggu Konfirmasi", limit: int = 10) -> str:
    rows = [serialize_deposit(r) for r in list_deposits(status=status, limit=limit)]
    title = "DEPOSIT MENUNGGU" if status else "DEPOSIT TERBARU"
    if not rows:
        return f"🧾 {title}\n━━━━━━━━━━━━━━━\nTidak ada data."
    lines = [f"🧾 {title}", "━━━━━━━━━━━━━━━"]
    for item in rows:
        lines.extend(
            [
                f"#{item['id']} @{item['username']} | {item['status']}",
                f"💸 Rp {item['nominal_text']} | Total Rp {item['total_transfer_text']}",
                f"🕒 {_truncate_telegram_text(item['waktu'], 28)}",
                "━━━━━━━━━━━━━━━",
            ]
        )
    return "\n".join(lines)


def _build_admin_deposits_help_message() -> str:
    return "\n".join(
        [
            "Menu deposit admin.",
            "",
            "Command:",
            "• `/deposits` lihat deposit menunggu konfirmasi",
            "• `/deposits all` lihat semua deposit terbaru",
            "• `/depositconfirm 12`",
            "• `/depositreject 12 pembayaran tidak valid`",
            "",
            "Command lama masih aktif:",
            "• `/konfirmasi <username> <jumlah>`",
            "• `/batalkan <username> <alasan>`",
        ]
    )


def _build_admin_users_message(limit: int = 10) -> str:
    rows = list_registered_accounts(limit=limit)
    if not rows:
        return "👥 USER\n━━━━━━━━━━━━━━━\nBelum ada user terdaftar."
    lines = ["👥 USER TERBARU", "━━━━━━━━━━━━━━━"]
    for item in rows:
        status_label = "DIBAN" if int(item.get("is_banned") or 0) else "AKTIF"
        lines.extend(
            [
                f"@{item['username']} | {status_label}",
                f"👤 {_truncate_telegram_text(item.get('display_name') or '-', 28)}",
                f"💰 Rp {item['saldo_text']}",
                "━━━━━━━━━━━━━━━",
            ]
        )
    return "\n".join(lines)


def _build_admin_users_help_message() -> str:
    return "\n".join(
        [
            "Menu user admin.",
            "",
            "Command:",
            "• `/users`",
            "• `/userinfo username`",
            "• `/addsaldo username 10000`",
            "• `/deductsaldo username 5000`",
            "• `/addtoken username 5`",
            "• `/deducttoken username 2`",
            "• `/resetpass username passwordbaru`",
            "• `/banuser username`",
            "• `/unbanuser username`",
        ]
    )


def _build_admin_user_info_message(user: dict) -> str:
    username = str(user.get("username") or "").strip()
    ensure_user_saldo(username)
    saldo = get_user_saldo(username)
    spin_tokens = get_user_spin_tokens(username)
    status_label = "DIBAN" if bool(user.get("is_banned")) else "AKTIF"
    return "\n".join(
        [
            f"👤 DETAIL USER @{username}",
            "━━━━━━━━━━━━━━━",
            f"Nama: {user.get('display_name') or '-'}",
            f"Email: {user.get('email') or '-'}",
            f"Status: {status_label}",
            f"Saldo: Rp {_format_rupiah(saldo)}",
            f"{SPIN_TOKEN_NAME}: {spin_tokens}",
            f"Dibuat: {user.get('created_at') or '-'}",
            "",
            "Aksi cepat ada di tombol bawah, termasuk saldo, token, reset sandi, dan ban/unban.",
        ]
    )


def _build_admin_profit_message() -> str:
    recap = get_profit_recap()
    lines = [
        "📈 RINGKASAN PROFIT",
        "━━━━━━━━━━━━━━━",
        f"Produk: Rp {recap.get('product_order_total_text')}",
        f"Fee deposit: Rp {recap.get('deposit_fee_total_text')}",
        f"+ Profit manual: Rp {recap.get('manual_addition_total_text')}",
        f"- Profit manual: Rp {recap.get('manual_deduction_total_text')}",
        f"Total gabungan: Rp {recap.get('combined_total_text')}",
        f"Order delivered: {recap.get('delivered_order_count')} transaksi",
        "",
        "Ketik `+profit 1000` atau `-profit 1000`, atau pakai tombol bawah untuk penyesuaian manual.",
    ]
    for period in recap.get("periods") or []:
        lines.extend(
            [
                "━━━━━━━━━━━━━━━",
                f"{period.get('label')}",
                f"• Produk: Rp {period.get('product_order_total_text')}",
                f"• Deposit: Rp {period.get('deposit_fee_total_text')}",
                f"• +Profit manual: Rp {period.get('manual_addition_total_text')}",
                f"• -Profit manual: Rp {period.get('manual_deduction_total_text')}",
                f"• Total: Rp {period.get('combined_total_text')}",
            ]
        )
    adjustments = recap.get("adjustments") or []
    if adjustments:
        lines.extend(["━━━━━━━━━━━━━━━", "Penyesuaian terbaru:"])
        for item in adjustments[:3]:
            note = f" • {item.get('note')}" if item.get("note") else ""
            lines.append(
                f"• {item.get('amount_prefix')} Rp {item.get('amount_text')} | "
                f"{item.get('created_at_text')} • {item.get('kind_label')}{note}"
            )
    return "\n".join(lines)


def _build_admin_background_message() -> str:
    media = get_background_media()
    if not media:
        status = "Default website"
    else:
        status = f"{str(media.get('kind') or '').upper()} • {media.get('filename') or '-'}"
    return "\n".join(
        [
            "🖼️ BACKGROUND WEBSITE",
            "━━━━━━━━━━━━━━━",
            f"Status: {status}",
            "",
            "Command:",
            "• `/bginfo` cek background aktif",
            "• `/bgupload` lalu kirim foto / video / dokumen",
            "• `/bgreset` reset ke default",
        ]
    )


def _build_admin_order_detail_message(order: dict) -> str:
    data = serialize_order(order)
    lines = [
        f"📦 DETAIL ORDER #{data['id']}",
        "━━━━━━━━━━━━━━━",
        f"User: @{data['username']}",
        f"Layanan: {data['game']}",
        f"Pesanan: {data['nominal']}",
        f"Harga: {data['price_text']}",
        f"Detail: {data['game_id_display']}",
        f"Data akun: {data['game_account_name_display']}",
        f"Status: {data['status_label']}",
    ]
    return "\n".join(lines)


def _build_admin_deposit_detail_message(dep: dict) -> str:
    data = serialize_deposit(dep)
    return "\n".join(
        [
            f"🧾 DETAIL DEPOSIT #{data['id']}",
            "━━━━━━━━━━━━━━━",
            f"User: @{data['username']}",
            f"Nominal: Rp {data['nominal_text']}",
            f"Fee admin: Rp {data['admin_fee_text']}",
            f"Total transfer: Rp {data['total_transfer_text']}",
            f"Waktu: {data['waktu']}",
            f"Status: {data['status']}",
            f"Keterangan: {data['keterangan'] or '-'}",
        ]
    )


def _telegram_orders_list_markup(rows: list[dict]) -> dict:
    buttons = []
    for item in rows[:10]:
        label = f"#{item['id']} @{_truncate_telegram_text(item['username'], 10)} • {_truncate_telegram_text(item['status_label'], 18)}"
        buttons.append([(label, f"admin:order:{item['id']}:detail")])
    buttons.append([("🔄 Refresh", "admin:menu:orders"), ("🏠 Menu Utama", "admin:menu:main")])
    return _telegram_inline_keyboard(buttons)


def _telegram_order_detail_markup(order: dict) -> dict:
    data = serialize_order(order)
    buttons = [
        [("⏳ Waiting", f"admin:order:{data['id']}:status:waiting"), ("🟡 Ready", f"admin:order:{data['id']}:status:ready")],
        [("🚀 Sent", f"admin:order:{data['id']}:status:sent"), ("✅ Done Wait", f"admin:order:{data['id']}:status:done_wait")],
        [("✅ Done", f"admin:order:{data['id']}:status:done"), ("❌ Cancel", f"admin:order:{data['id']}:status:canceled")],
    ]
    if data.get("is_premium"):
        buttons.append([("✍️ Isi Data Akun", f"admin:order:{data['id']}:account")])
    buttons.append([("🗑️ Hapus Order", f"admin:order:{data['id']}:delete")])
    buttons.append([("⬅️ Kembali", "admin:menu:orders"), ("🏠 Menu Utama", "admin:menu:main")])
    return _telegram_inline_keyboard(buttons)


def _telegram_deposits_list_markup(rows: list[dict], show_all: bool = False) -> dict:
    buttons = []
    for item in rows[:10]:
        label = f"#{item['id']} @{_truncate_telegram_text(item['username'], 10)} • Rp {item['nominal_text']}"
        buttons.append([(label, f"admin:deposit:{item['id']}:detail")])
    toggle_label = "Menunggu Saja" if show_all else "Lihat Semua"
    toggle_data = "admin:menu:deposits" if show_all else "admin:menu:deposits:all"
    buttons.append([(toggle_label, toggle_data)])
    buttons.append([("🔄 Refresh", toggle_data if show_all else "admin:menu:deposits"), ("🏠 Menu Utama", "admin:menu:main")])
    return _telegram_inline_keyboard(buttons)


def _telegram_deposit_detail_markup(dep: dict) -> dict:
    data = serialize_deposit(dep)
    buttons = []
    if data.get("status") == "Menunggu Konfirmasi":
        buttons.extend(
            [
                [("✅ Konfirmasi", f"admin:deposit:{data['id']}:confirm")],
                [("❌ Tidak valid", f"admin:deposit:{data['id']}:reject:pembayaran_tidak_valid")],
                [("❌ Bukti tidak sesuai", f"admin:deposit:{data['id']}:reject:bukti_tidak_sesuai")],
                [("❌ Dibatalkan admin", f"admin:deposit:{data['id']}:reject:dibatalkan_admin")],
            ]
        )
    buttons.append([("⬅️ Kembali", "admin:menu:deposits"), ("🏠 Menu Utama", "admin:menu:main")])
    return _telegram_inline_keyboard(buttons)


def _telegram_users_list_markup(rows: list[dict]) -> dict:
    buttons = []
    for item in rows[:10]:
        status_label = "DIBAN" if bool(item.get("is_banned")) else "AKTIF"
        label = f"@{_truncate_telegram_text(item['username'], 12)} • {status_label}"
        buttons.append([(label, f"admin:user:{item['username']}:detail")])
    buttons.append([("🔄 Refresh", "admin:menu:users"), ("🏠 Menu Utama", "admin:menu:main")])
    return _telegram_inline_keyboard(buttons)


def _telegram_user_detail_markup(user: dict) -> dict:
    uname = str(user.get("username") or "").strip()
    is_banned = bool(user.get("is_banned"))
    ban_label = "✅ Unban User" if is_banned else "⛔ Ban User"
    ban_action = "unban" if is_banned else "ban"
    return _telegram_inline_keyboard(
        [
            [("➕ 10rb", f"admin:user:{uname}:saldo:add:10000"), ("➕ 50rb", f"admin:user:{uname}:saldo:add:50000"), ("➕ 100rb", f"admin:user:{uname}:saldo:add:100000")],
            [("✍️ + Saldo Bebas", f"admin:user:{uname}:saldo:add:input"), ("✍️ - Saldo Bebas", f"admin:user:{uname}:saldo:deduct:input")],
            [("➖ 10rb", f"admin:user:{uname}:saldo:deduct:10000"), ("➖ 50rb", f"admin:user:{uname}:saldo:deduct:50000"), ("➖ 100rb", f"admin:user:{uname}:saldo:deduct:100000")],
            [("🎟️ +1 Token", f"admin:user:{uname}:token:add:1"), ("🎟️ +5 Token", f"admin:user:{uname}:token:add:5"), ("🎟️ +10 Token", f"admin:user:{uname}:token:add:10")],
            [("🎟️ -1 Token", f"admin:user:{uname}:token:deduct:1"), ("🎟️ -5 Token", f"admin:user:{uname}:token:deduct:5"), ("🎟️ -10 Token", f"admin:user:{uname}:token:deduct:10")],
            [("✍️ + Token Bebas", f"admin:user:{uname}:token:add:input"), ("✍️ - Token Bebas", f"admin:user:{uname}:token:deduct:input")],
            [("🔐 Reset Sandi", f"admin:user:{uname}:resetpass:input"), (ban_label, f"admin:user:{uname}:{ban_action}")],
            [("⬅️ Kembali", "admin:menu:users"), ("🏠 Menu Utama", "admin:menu:main")],
        ]
    )


def _telegram_background_markup() -> dict:
    return _telegram_inline_keyboard(
        [
            [("🖼️ Refresh Info", "admin:menu:background")],
            [("📤 Upload Baru", "admin:bg:upload"), ("♻️ Reset", "admin:bg:reset")],
            [("🏠 Menu Utama", "admin:menu:main")],
        ]
    )


def _telegram_profit_markup() -> dict:
    return _telegram_inline_keyboard(
        [
            [("➕ Profit", "admin:profit:add:input"), ("➖ Profit", "admin:profit:deduct:input")],
            [("🔄 Refresh Profit", "admin:menu:profit")],
            [("🏠 Menu Utama", "admin:menu:main")],
        ]
    )


def _render_admin_orders_menu(app: Flask, chat_id: str, message_id: int | str | None = None):
    rows = [serialize_order(r) for r in list_all_orders(limit=10)]
    intro = "Pilih order yang mau dikelola."
    if rows:
        intro += "\nBisa lanjut ubah status, isi data akun premium, atau hapus order."
    else:
        intro += "\nBelum ada order."
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        intro,
        reply_markup=_telegram_orders_list_markup(rows),
        message_id=message_id,
    )


def _render_admin_order_detail(app: Flask, chat_id: str, order_id: int, message_id: int | str | None = None):
    order = get_order(order_id)
    if not order:
        return _send_or_edit_telegram_message(
            app,
            chat_id,
            "❌ Order tidak ditemukan.",
            reply_markup=_telegram_back_main_markup(),
            message_id=message_id,
        )
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        _build_admin_order_detail_message(order),
        reply_markup=_telegram_order_detail_markup(order),
        message_id=message_id,
    )


def _render_admin_deposits_menu(app: Flask, chat_id: str, show_all: bool = False, message_id: int | str | None = None):
    rows = [serialize_deposit(r) for r in list_deposits(status=None if show_all else "Menunggu Konfirmasi", limit=10)]
    title = "Pilih deposit yang mau dicek." if rows else "Tidak ada deposit untuk ditampilkan."
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        title,
        reply_markup=_telegram_deposits_list_markup(rows, show_all=show_all),
        message_id=message_id,
    )


def _render_admin_deposit_detail(app: Flask, chat_id: str, deposit_id: int, message_id: int | str | None = None):
    dep, _idx = _get_deposit_by_id(deposit_id)
    if not dep:
        return _send_or_edit_telegram_message(
            app,
            chat_id,
            "❌ Deposit tidak ditemukan.",
            reply_markup=_telegram_back_main_markup(),
            message_id=message_id,
        )
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        _build_admin_deposit_detail_message(dep),
        reply_markup=_telegram_deposit_detail_markup(dep),
        message_id=message_id,
    )


def _render_admin_users_menu(app: Flask, chat_id: str, message_id: int | str | None = None):
    rows = list_registered_accounts(limit=10)
    title = "Pilih user yang mau dikelola." if rows else "Belum ada user terdaftar."
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        title,
        reply_markup=_telegram_users_list_markup(rows),
        message_id=message_id,
    )


def _render_admin_user_detail(
    app: Flask,
    chat_id: str,
    username: str,
    message_id: int | str | None = None,
    intro: str | None = None,
):
    user = get_user_by_username(username)
    if not user or user.get("is_admin"):
        return _send_or_edit_telegram_message(
            app,
            chat_id,
            "❌ User tidak ditemukan.",
            reply_markup=_telegram_back_main_markup(),
            message_id=message_id,
        )
    text = _build_admin_user_info_message(user)
    if intro:
        text = f"{intro}\n\n{text}"
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        text,
        reply_markup=_telegram_user_detail_markup(user),
        message_id=message_id,
    )


def _render_admin_user_balance_input(
    app: Flask,
    chat_id: str,
    username: str,
    action: str,
    message_id: int | str | None = None,
    intro: str | None = None,
):
    action_value = str(action or "").strip().lower()
    action_label = "ditambahkan ke" if action_value == "add" else "dikurangi dari"
    lines = []
    if intro:
        lines.append(str(intro).strip())
        lines.append("")
    lines.extend(
        [
            f"💰 INPUT SALDO @{username}",
            "━━━━━━━━━━━━━━━",
            f"Kirim nominal yang mau {action_label} saldo user ini.",
            "Bebas isi angka seperti: 1, 20, 1000, atau Rp 25.000",
        ]
    )
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        "\n".join(lines),
        reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali ke Detail User", f"admin:user:{username}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
        message_id=message_id,
    )


def _render_admin_user_token_input(
    app: Flask,
    chat_id: str,
    username: str,
    action: str = "add",
    message_id: int | str | None = None,
    intro: str | None = None,
):
    action_value = str(action or "").strip().lower()
    is_add = action_value != "deduct"
    lines = []
    if intro:
        lines.append(str(intro).strip())
        lines.append("")
    lines.extend(
        [
            f"🎟️ INPUT TOKEN @{username}",
            "━━━━━━━━━━━━━━━",
            f"Kirim jumlah {SPIN_TOKEN_NAME} yang mau {'ditambahkan ke' if is_add else 'dikurangi dari'} user ini.",
            "Isi angka bulat seperti: 1, 5, 10, atau 25",
        ]
    )
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        "\n".join(lines),
        reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali ke Detail User", f"admin:user:{username}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
        message_id=message_id,
    )


def _render_admin_user_password_input(
    app: Flask,
    chat_id: str,
    username: str,
    message_id: int | str | None = None,
    intro: str | None = None,
):
    lines = []
    if intro:
        lines.append(str(intro).strip())
        lines.append("")
    lines.extend(
        [
            f"🔐 RESET SANDI @{username}",
            "━━━━━━━━━━━━━━━",
            "Kirim password baru untuk user ini.",
            "Minimal 4 karakter. Contoh: nexus123",
        ]
    )
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        "\n".join(lines),
        reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali ke Detail User", f"admin:user:{username}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
        message_id=message_id,
    )


def _render_admin_background_menu(app: Flask, chat_id: str, message_id: int | str | None = None, intro: str | None = None):
    text = _build_admin_background_message()
    if intro:
        text = f"{intro}\n\n{text}"
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        text,
        reply_markup=_telegram_background_markup(),
        message_id=message_id,
    )


def _render_admin_profit_menu(app: Flask, chat_id: str, message_id: int | str | None = None):
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        _build_admin_profit_message(),
        reply_markup=_telegram_profit_markup(),
        message_id=message_id,
    )


def _render_admin_profit_adjustment_input(
    app: Flask,
    chat_id: str,
    action: str,
    message_id: int | str | None = None,
    intro: str | None = None,
):
    action_value = _normalize_profit_adjustment_kind(action)
    is_add = action_value == "add"
    lines = []
    if intro:
        lines.append(str(intro).strip())
        lines.append("")
    lines.extend(
        [
            "➕ INPUT TAMBAH PROFIT" if is_add else "➖ INPUT POTONGAN PROFIT",
            "━━━━━━━━━━━━━━━",
            "Kirim nominal yang mau ditambahkan ke profit."
            if is_add
            else "Kirim nominal yang mau dikurangkan dari profit.",
            "Bisa isi bebas seperti: 1000, 25000, atau Rp 30.000",
        ]
    )
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        "\n".join(lines),
        reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali ke Profit", "admin:menu:profit")], [("🏠 Menu Utama", "admin:menu:main")]]),
        message_id=message_id,
    )


def _render_admin_profit_deduct_input(
    app: Flask,
    chat_id: str,
    message_id: int | str | None = None,
    intro: str | None = None,
):
    return _render_admin_profit_adjustment_input(app, chat_id, "deduct", message_id=message_id, intro=intro)


def _render_admin_profit_add_input(
    app: Flask,
    chat_id: str,
    message_id: int | str | None = None,
    intro: str | None = None,
):
    return _render_admin_profit_adjustment_input(app, chat_id, "add", message_id=message_id, intro=intro)


def _send_admin_promo_menu(app: Flask, chat_id: str, intro: str | None = None, message_id: int | str | None = None):
    lines = []
    if intro:
        lines.append(str(intro).strip())
    lines.append("Pilih menu admin promo di bawah ini.")
    lines.append("Gunakan /start <username> jika ingin menghubungkan akun website.")
    return _send_or_edit_telegram_message(
        app,
        chat_id,
        "\n".join([line for line in lines if line]),
        reply_markup=_telegram_admin_menu_markup(),
        message_id=message_id,
    )


def _handle_admin_promo_callback(
    app: Flask,
    chat_id: str,
    message_id: int | str,
    data: str,
    callback_query_id: str,
) -> bool:
    callback_data = str(data or "").strip()
    if not callback_data.startswith("promo:"):
        return False

    _answer_telegram_callback(app, callback_query_id)

    if callback_data == "promo:menu":
        clear_telegram_state(chat_id)
        _send_admin_promo_menu(app, chat_id, message_id=message_id)
        return True

    if callback_data == "promo:cancel":
        clear_telegram_state(chat_id)
        _send_admin_main_menu(app, chat_id, "✅ Proses dibatalkan.", message_id=message_id)
        return True

    if callback_data == "promo:create":
        set_telegram_state(chat_id, {"step": "promo_percent"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Pilih diskon promo berapa persen.",
            reply_markup=_telegram_promo_percent_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:check":
        set_telegram_state(chat_id, {"step": "promo_check_code"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Masukkan kode promo yang mau dicek.",
            reply_markup=_telegram_cancel_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:list":
        clear_telegram_state(chat_id)
        _send_or_edit_telegram_message(
            app,
            chat_id,
            _build_promo_list_message(list_promo_codes()),
            reply_markup=_telegram_admin_menu_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:redeem:list":
        clear_telegram_state(chat_id)
        _send_or_edit_telegram_message(
            app,
            chat_id,
            _build_redeem_code_list_message(list_redeem_codes()),
            reply_markup=_telegram_admin_menu_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:voucher:balance":
        set_telegram_state(chat_id, {"step": "redeem_value", "voucher_type": "balance"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Masukkan nominal Saldo S+ untuk code redeem.\nContoh: 1000 atau 25.000",
            reply_markup=_telegram_cancel_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:voucher:discount":
        set_telegram_state(chat_id, {"step": "redeem_value", "voucher_type": "discount"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Masukkan persen code redeem diskon.\nContoh: 2",
            reply_markup=_telegram_cancel_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:delete":
        set_telegram_state(chat_id, {"step": "promo_delete_code"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Masukkan kode promo yang ingin dihapus.",
            reply_markup=_telegram_cancel_markup(),
            message_id=message_id,
        )
        return True

    if callback_data == "promo:redeem:delete":
        set_telegram_state(chat_id, {"step": "redeem_delete_code"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Masukkan kode redeem yang ingin dihapus.",
            reply_markup=_telegram_cancel_markup(),
            message_id=message_id,
        )
        return True

    if callback_data.startswith("promo:percent:"):
        value = callback_data.split(":")[-1].strip()
        if value not in {"5", "10", "15"}:
            return True
        set_telegram_state(chat_id, {"step": "promo_quota", "percent": int(value)})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Kuota promo berapa?",
            reply_markup=_telegram_promo_quota_markup(),
            message_id=message_id,
        )
        return True

    if callback_data.startswith("promo:quota:"):
        value = callback_data.split(":")[-1].strip()
        if value not in {str(i) for i in range(1, 11)}:
            return True
        state = get_telegram_state(chat_id)
        if int(state.get("percent") or 0) <= 0:
            set_telegram_state(chat_id, {"step": "promo_percent"})
            _send_or_edit_telegram_message(
                app,
                chat_id,
                "Session promo sebelumnya hilang. Pilih diskon promo dulu.",
                reply_markup=_telegram_promo_percent_markup(),
                message_id=message_id,
            )
            return True
        state["quota"] = int(value)
        state["step"] = "promo_code"
        set_telegram_state(chat_id, state)
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Kode promo nya apa?\nContoh: RELEASE10",
            reply_markup=_telegram_cancel_markup(),
            message_id=message_id,
        )
        return True

    return True


def _handle_admin_callback(
    app: Flask,
    chat_id: str,
    message_id: int | str,
    data: str,
    callback_query_id: str,
) -> bool:
    callback_data = str(data or "").strip()
    if callback_data.startswith("promo:"):
        return _handle_admin_promo_callback(app, chat_id, message_id, callback_data, callback_query_id)
    if not callback_data.startswith("admin:"):
        return False

    _answer_telegram_callback(app, callback_query_id)

    if callback_data in {"admin:menu:main", "admin:cancel"}:
        _animate_telegram_panel_change(app, chat_id, message_id, "Kembali ke menu utama...")
        clear_telegram_state(chat_id)
        _send_admin_main_menu(app, chat_id, message_id=message_id)
        return True

    if callback_data == "admin:menu:orders":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka daftar order...")
        clear_telegram_state(chat_id)
        _render_admin_orders_menu(app, chat_id, message_id=message_id)
        return True

    if callback_data == "admin:menu:deposits":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka daftar deposit...")
        clear_telegram_state(chat_id)
        _render_admin_deposits_menu(app, chat_id, show_all=False, message_id=message_id)
        return True

    if callback_data == "admin:menu:deposits:all":
        _animate_telegram_panel_change(app, chat_id, message_id, "Memuat semua deposit...")
        clear_telegram_state(chat_id)
        _render_admin_deposits_menu(app, chat_id, show_all=True, message_id=message_id)
        return True

    if callback_data == "admin:menu:users":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka daftar user...")
        clear_telegram_state(chat_id)
        _render_admin_users_menu(app, chat_id, message_id=message_id)
        return True

    if callback_data == "admin:menu:background":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka panel background...")
        clear_telegram_state(chat_id)
        _render_admin_background_menu(app, chat_id, message_id=message_id)
        return True

    if callback_data == "admin:menu:profit":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka ringkasan profit...")
        clear_telegram_state(chat_id)
        _render_admin_profit_menu(app, chat_id, message_id=message_id)
        return True

    if callback_data == "admin:profit:add:input":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka input +profit...")
        set_telegram_state(chat_id, {"step": "profit_add_input", "panel_message_id": message_id})
        _render_admin_profit_add_input(app, chat_id, message_id=message_id)
        return True

    if callback_data == "admin:profit:deduct:input":
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka input -profit...")
        set_telegram_state(chat_id, {"step": "profit_deduct_input", "panel_message_id": message_id})
        _render_admin_profit_deduct_input(app, chat_id, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:order:(\d+):detail", callback_data)
    if m:
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka detail order...")
        clear_telegram_state(chat_id)
        _render_admin_order_detail(app, chat_id, int(m.group(1)), message_id=message_id)
        return True

    m = re.fullmatch(r"admin:order:(\d+):status:([a-z_]+)", callback_data)
    if m:
        clear_telegram_state(chat_id)
        order_id = int(m.group(1))
        status = m.group(2)
        _admin_set_order_status_by_id(app, chat_id, order_id, status, notify=False)
        _render_admin_order_detail(app, chat_id, order_id, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:order:(\d+):account", callback_data)
    if m:
        order_id = int(m.group(1))
        set_telegram_state(chat_id, {"step": "order_account_username", "order_id": order_id})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            f"Isi data akun untuk order #{order_id}.\n\nLangkah 1 dari 2\nKirim `akun` dulu.",
            parse_mode="Markdown",
            reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", f"admin:order:{order_id}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
            message_id=message_id,
        )
        return True

    m = re.fullmatch(r"admin:order:(\d+):delete", callback_data)
    if m:
        clear_telegram_state(chat_id)
        _admin_delete_order_by_id(app, chat_id, int(m.group(1)), notify=False)
        _render_admin_orders_menu(app, chat_id, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:deposit:(\d+):detail", callback_data)
    if m:
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka detail deposit...")
        clear_telegram_state(chat_id)
        _render_admin_deposit_detail(app, chat_id, int(m.group(1)), message_id=message_id)
        return True

    m = re.fullmatch(r"admin:deposit:(\d+):confirm", callback_data)
    if m:
        clear_telegram_state(chat_id)
        deposit_id = int(m.group(1))
        _admin_confirm_deposit_by_id(app, chat_id, deposit_id, notify=False)
        _render_admin_deposits_menu(app, chat_id, show_all=False, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:deposit:(\d+):reject:([a-z_]+)", callback_data)
    if m:
        clear_telegram_state(chat_id)
        deposit_id = int(m.group(1))
        reason_key = m.group(2)
        reason_map = {
            "pembayaran_tidak_valid": "Pembayaran tidak valid",
            "bukti_tidak_sesuai": "Bukti pembayaran tidak sesuai",
            "dibatalkan_admin": "Dibatalkan admin",
        }
        _admin_reject_deposit_by_id(app, chat_id, deposit_id, reason_map.get(reason_key, "Dibatalkan admin"), notify=False)
        _render_admin_deposits_menu(app, chat_id, show_all=False, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):detail", callback_data)
    if m:
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka detail user...")
        clear_telegram_state(chat_id)
        _render_admin_user_detail(app, chat_id, m.group(1), message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):saldo:(add|deduct):input", callback_data)
    if m:
        username = m.group(1)
        action = m.group(2)
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka input saldo...")
        set_telegram_state(
            chat_id,
            {
                "step": "user_balance_input",
                "username": username,
                "action": action,
                "panel_message_id": message_id,
            },
        )
        _render_admin_user_balance_input(app, chat_id, username, action, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):saldo:(add|deduct):(\d+)", callback_data)
    if m:
        clear_telegram_state(chat_id)
        username = m.group(1)
        action = m.group(2)
        amount = int(m.group(3))
        _admin_update_user_balance(app, chat_id, username, action, amount, notify=False)
        _render_admin_user_detail(app, chat_id, username, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):token:(add|deduct):input", callback_data)
    if m:
        username = m.group(1)
        action = m.group(2)
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka input token...")
        set_telegram_state(
            chat_id,
            {
                "step": "user_token_input",
                "username": username,
                "action": action,
                "panel_message_id": message_id,
            },
        )
        _render_admin_user_token_input(app, chat_id, username, action=action, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):token:(add|deduct):(\d+)", callback_data)
    if m:
        clear_telegram_state(chat_id)
        username = m.group(1)
        action = m.group(2)
        amount = int(m.group(3))
        _admin_update_user_spin_tokens(app, chat_id, username, amount, action=action, notify=False)
        _render_admin_user_detail(app, chat_id, username, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):resetpass:input", callback_data)
    if m:
        username = m.group(1)
        _animate_telegram_panel_change(app, chat_id, message_id, "Membuka reset sandi...")
        set_telegram_state(
            chat_id,
            {
                "step": "user_password_reset_input",
                "username": username,
                "panel_message_id": message_id,
            },
        )
        _render_admin_user_password_input(app, chat_id, username, message_id=message_id)
        return True

    m = re.fullmatch(r"admin:user:([^:]+):(ban|unban)", callback_data)
    if m:
        clear_telegram_state(chat_id)
        username = m.group(1)
        is_banned = m.group(2) == "ban"
        _admin_set_user_ban(app, chat_id, username, is_banned, notify=False)
        _render_admin_user_detail(app, chat_id, username, message_id=message_id)
        return True

    if callback_data == "admin:bg:upload":
        set_telegram_state(chat_id, {"step": "background_upload"})
        _send_or_edit_telegram_message(
            app,
            chat_id,
            "Kirim foto, video, atau dokumen untuk background website.\nFormat: JPG/PNG/WEBP/MP4/WEBM/OGV.",
            reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", "admin:menu:background")], [("🏠 Menu Utama", "admin:menu:main")]]),
            message_id=message_id,
        )
        return True

    if callback_data == "admin:bg:reset":
        clear_telegram_state(chat_id)
        set_setting("background_filename", None)
        set_setting("background_kind", None)
        _render_admin_background_menu(app, chat_id, message_id=message_id, intro="✅ Background website direset ke default.")
        return True

    return False


def _handle_admin_promo_conversation(app: Flask, chat_id: str, text: str) -> bool:
    normalized = str(text or "").strip()
    lower = normalized.lower()
    if not normalized:
        return False

    if normalized == "🎟️ Promo":
        clear_telegram_state(chat_id)
        _send_admin_promo_menu(app, chat_id)
        return True

    if normalized == "/promo":
        clear_telegram_state(chat_id)
        _send_admin_promo_menu(app, chat_id)
        return True

    if normalized in {"🎟️ Promo Diskon", "/promodiskon"}:
        set_telegram_state(chat_id, {"step": "promo_percent"})
        _send_telegram_message(
            app,
            chat_id,
            "Pilih diskon promo berapa persen.",
            reply_markup=_telegram_promo_percent_markup(),
        )
        return True

    if normalized in {"💸 Voucher S+", "💸 Code Redeem S+", "/codesaldo"}:
        set_telegram_state(chat_id, {"step": "redeem_value", "voucher_type": "balance"})
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan nominal Saldo S+ untuk code redeem.\nContoh: 1000 atau 25.000",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if normalized in {"🎫 Voucher Diskon", "🎫 Code Redeem Diskon", "/codediskon"}:
        set_telegram_state(chat_id, {"step": "redeem_value", "voucher_type": "discount"})
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan persen code redeem diskon.\nContoh: 2",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if normalized == "🔎 Cek Code" or lower == "/cekpromo":
        set_telegram_state(chat_id, {"step": "promo_check_code"})
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan kode promo yang mau dicek.",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if normalized == "📋 List Promo" or lower == "/listpromo":
        clear_telegram_state(chat_id)
        _send_telegram_message(
            app,
            chat_id,
            _build_promo_list_message(list_promo_codes()),
            reply_markup=_telegram_admin_menu_markup(),
        )
        return True

    if normalized == "📋 List Redeem" or lower == "/listredeem":
        clear_telegram_state(chat_id)
        _send_telegram_message(
            app,
            chat_id,
            _build_redeem_code_list_message(list_redeem_codes()),
            reply_markup=_telegram_admin_menu_markup(),
        )
        return True

    if normalized == "🗑️ Hapus Promo" or lower == "/hapuspromo":
        set_telegram_state(chat_id, {"step": "promo_delete_code"})
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan kode promo yang ingin dihapus.",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if normalized == "🗑️ Hapus Redeem" or lower == "/hapusredeem":
        set_telegram_state(chat_id, {"step": "redeem_delete_code"})
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan kode redeem yang ingin dihapus.",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if lower.startswith("/cekpromo "):
        code = normalized.split(maxsplit=1)[1].strip().upper()
        clear_telegram_state(chat_id)
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", code or ""):
            _send_admin_promo_menu(app, chat_id, "Kode promo tidak valid.")
            return True
        promo = get_local_promo(code)
        if not promo:
            _send_admin_promo_menu(app, chat_id, f"❌ Kode promo {code} tidak ditemukan.")
            return True
        _send_telegram_message(
            app,
            chat_id,
            _build_promo_check_message(promo),
            reply_markup=_telegram_admin_menu_markup(),
        )
        return True

    if lower.startswith("/hapuspromo "):
        code = normalized.split(maxsplit=1)[1].strip().upper()
        clear_telegram_state(chat_id)
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", code or ""):
            _send_admin_promo_menu(app, chat_id, "Kode promo tidak valid.")
            return True
        ok, res = delete_local_promo(code)
        if not ok:
            _send_admin_promo_menu(app, chat_id, str(res))
            return True
        _send_admin_promo_menu(app, chat_id, f"🗑️ Kode promo {res} berhasil dihapus.")
        return True

    if lower in {"/menu", "menu"}:
        clear_telegram_state(chat_id)
        _send_admin_promo_menu(app, chat_id)
        return True

    state = get_telegram_state(chat_id)
    step = str(state.get("step") or "").strip()

    if step == "promo_percent":
        choices = {"5%": 5, "10%": 10, "15%": 15}
        if normalized not in choices:
            _send_telegram_message(
                app,
                chat_id,
                "Pilih salah satu diskon: 5%, 10%, atau 15%.",
                reply_markup=_telegram_promo_percent_markup(),
            )
            return True
        state["percent"] = choices[normalized]
        state["step"] = "promo_quota"
        set_telegram_state(chat_id, state)
        _send_telegram_message(
            app,
            chat_id,
            "Kuota promo berapa?",
            reply_markup=_telegram_promo_quota_markup(),
        )
        return True

    if step == "promo_quota":
        if normalized not in {str(i) for i in range(1, 11)}:
            _send_telegram_message(
                app,
                chat_id,
                "Pilih kuota promo dari 1 sampai 10.",
                reply_markup=_telegram_promo_quota_markup(),
            )
            return True
        state["quota"] = int(normalized)
        state["step"] = "promo_code"
        set_telegram_state(chat_id, state)
        _send_telegram_message(
            app,
            chat_id,
            "Kode promo nya apa?\nContoh: RELEASE10",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if step == "promo_code":
        percent = int(state.get("percent") or 0)
        quota = int(state.get("quota") or 0)
        if percent <= 0:
            set_telegram_state(chat_id, {"step": "promo_percent"})
            _send_telegram_message(
                app,
                chat_id,
                "Session promo hilang di bagian diskon. Pilih diskon promo dulu.",
                reply_markup=_telegram_promo_percent_markup(),
            )
            return True
        if quota <= 0:
            set_telegram_state(chat_id, {"step": "promo_quota", "percent": percent})
            _send_telegram_message(
                app,
                chat_id,
                "Session promo hilang di bagian kuota. Pilih kuota promo dulu.",
                reply_markup=_telegram_promo_quota_markup(),
            )
            return True
        code = normalized.upper().replace(" ", "")
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", code or ""):
            _send_telegram_message(
                app,
                chat_id,
                "Kode promo harus 3-24 karakter dan hanya boleh A-Z, 0-9, atau underscore.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        if get_local_promo(code):
            _send_telegram_message(
                app,
                chat_id,
                "Kode promo sudah ada. Masukkan kode promo lain.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        state["code"] = code
        state["step"] = "promo_exp"
        set_telegram_state(chat_id, state)
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan exp promo code.\nContoh: 00:00/22/07/2027",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if step == "promo_exp":
        exp_iso = _parse_date_any(normalized)
        if not exp_iso:
            _send_telegram_message(
                app,
                chat_id,
                "Format exp tidak valid. Gunakan format HH:MM/DD/MM/YYYY, misal 00:00/22/07/2027.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        code = str(state.get("code") or "").strip().upper()
        percent = int(state.get("percent") or 0)
        quota = int(state.get("quota") or 0)
        if percent <= 0:
            set_telegram_state(chat_id, {"step": "promo_percent", "code": code, "quota": quota})
            _send_telegram_message(
                app,
                chat_id,
                "Session promo hilang di bagian diskon. Pilih diskon promo dulu.",
                reply_markup=_telegram_promo_percent_markup(),
            )
            return True
        if quota <= 0:
            set_telegram_state(chat_id, {"step": "promo_quota", "percent": percent, "code": code})
            _send_telegram_message(
                app,
                chat_id,
                "Session promo hilang di bagian kuota. Pilih kuota promo dulu.",
                reply_markup=_telegram_promo_quota_markup(),
            )
            return True
        ok, res = create_local_promo(code, percent, quota, normalized)
        clear_telegram_state(chat_id)
        if not ok:
            if "sudah ada" in str(res).lower():
                set_telegram_state(chat_id, {"step": "promo_code", "percent": percent, "quota": quota})
                _send_telegram_message(
                    app,
                    chat_id,
                    f"{res}\n\nMasukkan kode promo lain.",
                    reply_markup=_telegram_cancel_markup(),
                )
                return True
            _send_admin_promo_menu(app, chat_id, str(res))
            return True
        _send_telegram_message(
            app,
            chat_id,
            _build_promo_created_message(code, percent, quota, _format_date_id(exp_iso)),
            reply_markup=_telegram_admin_menu_markup(),
        )
        return True

    if step == "promo_check_code":
        code = normalized.upper().replace(" ", "")
        clear_telegram_state(chat_id)
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", code or ""):
            _send_admin_promo_menu(app, chat_id, "Kode promo tidak valid.")
            return True
        promo = get_local_promo(code)
        if not promo:
            _send_admin_promo_menu(app, chat_id, f"❌ Kode promo {code} tidak ditemukan.")
            return True
        _send_telegram_message(
            app,
            chat_id,
            _build_promo_check_message(promo),
            reply_markup=_telegram_admin_menu_markup(),
        )
        return True

    if step == "redeem_value":
        voucher_type = _normalize_voucher_type(state.get("voucher_type"))
        amount = _parse_discount_percent(normalized) if voucher_type == "discount" else _parse_rupiah_any(normalized)
        if amount <= 0:
            _send_telegram_message(
                app,
                chat_id,
                "Nilai voucher harus lebih dari 0.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        if voucher_type == "discount" and amount > 90:
            _send_telegram_message(
                app,
                chat_id,
                "Diskon voucher maksimal 90%.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        state["reward_value"] = amount
        state["step"] = "redeem_quota"
        set_telegram_state(chat_id, state)
        _send_telegram_message(
            app,
            chat_id,
            "Kuota kode redeem berapa?",
            reply_markup=_telegram_promo_quota_markup(),
        )
        return True

    if step == "redeem_quota":
        quota = _parse_rupiah_any(normalized)
        if quota <= 0:
            _send_telegram_message(
                app,
                chat_id,
                "Kuota kode redeem harus lebih dari 0.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        state["quota"] = quota
        state["step"] = "redeem_code"
        set_telegram_state(chat_id, state)
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan kode redeem custom.\nContoh: SPLUS1000"
            if _normalize_voucher_type(state.get("voucher_type")) == "balance"
            else "Masukkan kode redeem custom.\nContoh: DISC5",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if step == "redeem_code":
        reward_code = normalized.upper().replace(" ", "")
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", reward_code or ""):
            _send_telegram_message(
                app,
                chat_id,
                "Kode redeem harus 3-24 karakter dan hanya boleh A-Z, 0-9, atau underscore.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        if get_redeem_code(reward_code) or get_local_promo(reward_code):
            _send_telegram_message(
                app,
                chat_id,
                "Kode redeem sudah dipakai. Masukkan kode lain.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        state["code"] = reward_code
        state["step"] = "redeem_exp"
        set_telegram_state(chat_id, state)
        _send_telegram_message(
            app,
            chat_id,
            "Masukkan exp kode redeem.\nContoh: 23:59/22/07/2027",
            reply_markup=_telegram_cancel_markup(),
        )
        return True

    if step == "redeem_exp":
        exp_iso = _parse_date_any(normalized)
        if not exp_iso:
            _send_telegram_message(
                app,
                chat_id,
                "Format exp tidak valid. Gunakan format HH:MM/DD/MM/YYYY, misal 23:59/22/07/2027.",
                reply_markup=_telegram_cancel_markup(),
            )
            return True
        reward_code = str(state.get("code") or "").strip().upper()
        voucher_type = _normalize_voucher_type(state.get("voucher_type"))
        reward_value = int(state.get("reward_value") or 0)
        quota = int(state.get("quota") or 0)
        ok, res = create_redeem_code(
            reward_code,
            voucher_type,
            reward_value,
            quota,
            normalized,
        )
        clear_telegram_state(chat_id)
        if not ok:
            _send_admin_promo_menu(app, chat_id, str(res))
            return True
        _send_telegram_message(
            app,
            chat_id,
            _build_redeem_code_created_message(
                reward_code,
                voucher_type,
                reward_value,
                quota,
                _format_date_id(exp_iso),
            ),
            reply_markup=_telegram_admin_menu_markup(),
        )
        return True

    if step == "promo_delete_code":
        code = normalized.upper().replace(" ", "")
        clear_telegram_state(chat_id)
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", code or ""):
            _send_admin_promo_menu(app, chat_id, "Kode promo tidak valid.")
            return True
        ok, res = delete_local_promo(code)
        if not ok:
            _send_admin_promo_menu(app, chat_id, str(res))
            return True
        _send_admin_promo_menu(app, chat_id, f"🗑️ Kode promo {res} berhasil dihapus.")
        return True

    if step == "redeem_delete_code":
        code = normalized.upper().replace(" ", "")
        clear_telegram_state(chat_id)
        if not re.fullmatch(r"[A-Z0-9_]{3,24}", code or ""):
            _send_admin_promo_menu(app, chat_id, "Kode redeem tidak valid.")
            return True
        ok, res = delete_redeem_code(code)
        if not ok:
            _send_admin_promo_menu(app, chat_id, str(res))
            return True
        _send_admin_promo_menu(app, chat_id, f"🗑️ Kode redeem {res} berhasil dihapus.")
        return True

    return False
def _admin_confirm_deposit_by_id(app: Flask, chat_id: str, deposit_id: int, notify: bool = True) -> bool:
    dep, _idx = _get_deposit_by_id(deposit_id)
    if not dep:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Deposit tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    if str(dep.get("status") or "") != "Menunggu Konfirmasi":
        if notify:
            _send_telegram_message(app, chat_id, f"❌ Status deposit: {dep.get('status')}", reply_markup=_telegram_admin_main_inline_markup())
        return False
    username = str(dep.get("username") or "").strip()
    nominal = int(dep.get("nominal") or 0)
    user = get_user_by_username(username) if username else None
    if not user or nominal <= 0:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Data deposit tidak valid.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    ensure_user_saldo(username)
    new_balance = add_user_saldo(username, nominal)
    earned_tokens = calculate_spin_tokens(nominal)
    new_tokens = add_user_spin_tokens(username, earned_tokens) if earned_tokens > 0 else get_user_spin_tokens(username)
    _update_deposit(
        deposit_id,
        {
            "status": "Berhasil",
            "keterangan": "Dikonfirmasi admin (chat bot)",
            "resolved_at": datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
        },
    )
    try:
        user_chat_id = get_user_telegram_chat_id(username)
        if user_chat_id:
            _send_telegram_message(
                app,
                user_chat_id,
                f"✅ Deposit berhasil! Saldo Anda bertambah Rp{_format_rupiah(nominal)}\nSaldo sekarang: Rp{_format_rupiah(new_balance)}\n🎟️ {SPIN_TOKEN_NAME}: +{earned_tokens} (total {new_tokens})",
            )
    except Exception:
        app.logger.exception("Gagal kirim notifikasi Telegram ke user (deposit confirm chatbot).")
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Deposit #{deposit_id} untuk @{username} berhasil dikonfirmasi.\nSaldo sekarang user: Rp{_format_rupiah(new_balance)}\n🎟️ {SPIN_TOKEN_NAME}: +{earned_tokens} (total {new_tokens})",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_reject_deposit_by_id(app: Flask, chat_id: str, deposit_id: int, reason: str, notify: bool = True) -> bool:
    dep, _idx = _get_deposit_by_id(deposit_id)
    if not dep:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Deposit tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    reason_text = str(reason or "Dibatalkan admin").strip() or "Dibatalkan admin"
    username = str(dep.get("username") or "").strip()
    _update_deposit(
        deposit_id,
        {
            "status": "Dibatalkan",
            "keterangan": reason_text,
            "resolved_at": datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
        },
    )
    try:
        user_chat_id = get_user_telegram_chat_id(username) if username else None
        if user_chat_id:
            _send_telegram_message(app, user_chat_id, f"❌ Deposit dibatalkan.\nAlasan: {reason_text}")
    except Exception:
        app.logger.exception("Gagal kirim notifikasi Telegram ke user (deposit reject chatbot).")
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Deposit #{deposit_id} dibatalkan.\nAlasan: {reason_text}",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_set_order_status_by_id(app: Flask, chat_id: str, order_id: int, status: str, notify: bool = True) -> bool:
    status_value = str(status or "").strip()
    if status_value not in dict(STATUSES):
        if notify:
            _send_telegram_message(app, chat_id, "❌ Status tidak valid.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    order = get_order(order_id)
    if not order:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Order tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    update_order_status(order_id, status_value)
    label = dict(STATUSES).get(status_value, status_value)
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Order #{order_id} (@{order.get('username')}) diubah ke {label}.",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_set_order_account_data_by_id(app: Flask, chat_id: str, order_id: int, account_data: str, notify: bool = True) -> bool:
    order = get_order(order_id)
    if not order:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Order tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    if str(order.get("game") or "") != "Premium Account":
        if notify:
            _send_telegram_message(app, chat_id, "❌ Data akun hanya untuk order premium.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    payload = str(account_data or "").strip()
    if not payload:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Data akun wajib diisi.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    update_order_account_data(order_id, payload)
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Data akun order #{order_id} berhasil disimpan.",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_delete_order_by_id(app: Flask, chat_id: str, order_id: int, notify: bool = True) -> bool:
    order = get_order(order_id)
    if not order:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Order tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    delete_order(order_id)
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Order #{order_id} berhasil dihapus.",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_update_user_balance(app: Flask, chat_id: str, username: str, action: str, amount: int, notify: bool = True) -> bool:
    uname = str(username or "").strip()
    user = get_user_by_username(uname)
    if not user or user.get("is_admin"):
        if notify:
            _send_telegram_message(app, chat_id, "❌ User tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    if int(amount or 0) <= 0:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Nominal harus lebih dari 0.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    ensure_user_saldo(uname)
    if action == "add":
        new_balance = add_user_saldo(uname, amount)
        if notify:
            _send_telegram_message(
                app,
                chat_id,
                f"✅ Saldo @{uname} ditambah Rp {_format_rupiah(amount)}.\nSaldo sekarang: Rp {_format_rupiah(new_balance)}",
                reply_markup=_telegram_admin_main_inline_markup(),
            )
        return True
    if action == "deduct":
        ok, new_balance = deduct_user_saldo(uname, amount)
        if not ok:
            if notify:
                _send_telegram_message(
                    app,
                    chat_id,
                    f"❌ Saldo @{uname} tidak cukup.\nSaldo sekarang: Rp {_format_rupiah(new_balance)}",
                    reply_markup=_telegram_admin_main_inline_markup(),
                )
            return False
        if notify:
            _send_telegram_message(
                app,
                chat_id,
                f"✅ Saldo @{uname} dikurangi Rp {_format_rupiah(amount)}.\nSaldo sekarang: Rp {_format_rupiah(new_balance)}",
                reply_markup=_telegram_admin_main_inline_markup(),
            )
        return True
    if notify:
        _send_telegram_message(app, chat_id, "❌ Aksi saldo tidak valid.", reply_markup=_telegram_admin_main_inline_markup())
    return False


def _admin_update_user_spin_tokens(
    app: Flask,
    chat_id: str,
    username: str,
    amount: int,
    action: str = "add",
    notify: bool = True,
) -> bool:
    uname = str(username or "").strip()
    user = get_user_by_username(uname)
    if not user or user.get("is_admin"):
        if notify:
            _send_telegram_message(app, chat_id, "❌ User tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    if int(amount or 0) <= 0:
        if notify:
            _send_telegram_message(app, chat_id, "❌ Jumlah token harus lebih dari 0.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    action_value = str(action or "").strip().lower()
    if action_value == "deduct":
        ok, new_tokens = deduct_user_spin_tokens(uname, amount)
        if not ok:
            if notify:
                _send_telegram_message(
                    app,
                    chat_id,
                    f"❌ {SPIN_TOKEN_NAME} @{uname} tidak cukup.\nTotal token sekarang: {new_tokens}",
                    reply_markup=_telegram_admin_main_inline_markup(),
                )
            return False
        if notify:
            _send_telegram_message(
                app,
                chat_id,
                f"✅ {SPIN_TOKEN_NAME} @{uname} dikurangi {amount}.\nTotal token sekarang: {new_tokens}",
                reply_markup=_telegram_admin_main_inline_markup(),
            )
        return True
    new_tokens = add_user_spin_tokens(uname, amount)
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ {SPIN_TOKEN_NAME} @{uname} ditambah {amount}.\nTotal token sekarang: {new_tokens}",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_reset_user_password_from_bot(app: Flask, chat_id: str, username: str, new_password: str, notify: bool = True) -> bool:
    uname = str(username or "").strip()
    ok, msg = admin_reset_user_password(uname, new_password)
    if not ok:
        if notify:
            _send_telegram_message(app, chat_id, f"❌ {msg}", reply_markup=_telegram_admin_main_inline_markup())
        return False
    if notify:
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Password user @{uname} berhasil direset.",
            reply_markup=_telegram_admin_main_inline_markup(),
        )
    return True


def _admin_set_user_ban(app: Flask, chat_id: str, username: str, is_banned: bool, notify: bool = True) -> bool:
    uname = str(username or "").strip()
    user = get_user_by_username(uname)
    if not user or user.get("is_admin"):
        if notify:
            _send_telegram_message(app, chat_id, "❌ User tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
        return False
    ok, msg = set_user_ban_status(uname, is_banned)
    if not ok:
        if notify:
            _send_telegram_message(app, chat_id, f"❌ {msg}", reply_markup=_telegram_admin_main_inline_markup())
        return False
    result = "diban" if is_banned else "di-unban"
    if notify:
        _send_telegram_message(app, chat_id, f"✅ User @{uname} berhasil {result}.", reply_markup=_telegram_admin_main_inline_markup())
    return True


def _download_telegram_file(app: Flask, file_id: str) -> tuple[bytes | None, str | None]:
    payload = _telegram_api_post(app, "getFile", {"file_id": str(file_id or "").strip()}, timeout=10)
    if not payload or not payload.get("ok"):
        return None, None
    file_path = str((payload.get("result") or {}).get("file_path") or "").strip()
    if not file_path:
        return None, None
    try:
        res = requests.get(f"https://api.telegram.org/file/bot{TELEGRAM_BOT_TOKEN}/{file_path}", timeout=20)
        res.raise_for_status()
        return res.content, file_path
    except Exception:
        app.logger.exception("Gagal download file Telegram.")
        return None, None


def _extract_telegram_background_media(msg: dict) -> tuple[str | None, str | None, str | None]:
    photo = msg.get("photo") or []
    if photo:
        file_id = str((photo[-1] or {}).get("file_id") or "").strip()
        return file_id, ".jpg", "image"
    video = msg.get("video") or {}
    if video:
        file_id = str(video.get("file_id") or "").strip()
        file_name = str(video.get("file_name") or "").strip()
        ext = Path(file_name).suffix.lower() if file_name else ""
        if ext not in {".mp4", ".webm", ".ogv"}:
            ext = ".mp4"
        return file_id, ext, "video"
    document = msg.get("document") or {}
    if document:
        file_id = str(document.get("file_id") or "").strip()
        file_name = str(document.get("file_name") or "").strip()
        ext = Path(file_name).suffix.lower() if file_name else ""
        if ext in {".png", ".jpg", ".jpeg", ".webp"}:
            return file_id, ext, "image"
        if ext in {".mp4", ".webm", ".ogv"}:
            return file_id, ext, "video"
    return None, None, None


def _handle_admin_media_message(app: Flask, chat_id: str, msg: dict) -> bool:
    state = get_telegram_state(chat_id)
    if str(state.get("step") or "").strip() != "background_upload":
        return False
    file_id, ext, media_kind = _extract_telegram_background_media(msg)
    if not file_id or not ext or not media_kind:
        _send_telegram_message(
            app,
            chat_id,
            "Kirim file background berupa foto, video, atau dokumen dengan format JPG/PNG/WEBP/MP4/WEBM/OGV.",
            reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", "admin:menu:background")], [("🏠 Menu Utama", "admin:menu:main")]]),
        )
        return True
    file_bytes, _remote_path = _download_telegram_file(app, file_id)
    if not file_bytes:
        _send_telegram_message(app, chat_id, "❌ Gagal mengambil file dari Telegram.", reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", "admin:menu:background")], [("🏠 Menu Utama", "admin:menu:main")]]))
        return True
    saved_name = f"bg_{int(time.time())}{ext}"
    (UPLOAD_DIR / saved_name).write_bytes(file_bytes)
    set_setting("background_filename", saved_name)
    set_setting("background_kind", media_kind)
    clear_telegram_state(chat_id)
    _send_telegram_message(
        app,
        chat_id,
        f"✅ Background website berhasil diperbarui ke `{saved_name}`.",
        parse_mode="Markdown",
        reply_markup=_telegram_admin_main_inline_markup(),
    )
    return True


def _handle_admin_conversation(app: Flask, chat_id: str, text: str) -> bool:
    normalized = str(text or "").strip()
    lower = normalized.lower()
    if not normalized:
        return False

    if lower in {"/menu", "menu", "📋 menu"}:
        _send_admin_main_menu(app, chat_id)
        return True

    if _handle_admin_promo_conversation(app, chat_id, text):
        return True

    if normalized == "📦 Order":
        clear_telegram_state(chat_id)
        _render_admin_orders_menu(app, chat_id)
        return True

    if normalized == "🧾 Deposit":
        clear_telegram_state(chat_id)
        _render_admin_deposits_menu(app, chat_id, show_all=False)
        return True

    if normalized == "👥 User":
        clear_telegram_state(chat_id)
        _render_admin_users_menu(app, chat_id)
        return True

    if normalized == "🖼️ Background":
        clear_telegram_state(chat_id)
        _render_admin_background_menu(app, chat_id)
        return True

    if normalized == "📈 Profit":
        clear_telegram_state(chat_id)
        _render_admin_profit_menu(app, chat_id)
        return True

    if lower == "/orders":
        clear_telegram_state(chat_id)
        _render_admin_orders_menu(app, chat_id)
        return True

    if lower.startswith("/orderstatus "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /orderstatus <id> <status>", reply_markup=_telegram_admin_main_keyboard())
            return True
        try:
            order_id = int(parts[1])
        except Exception:
            _send_telegram_message(app, chat_id, "ID order harus angka.", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_set_order_status_by_id(app, chat_id, order_id, parts[2].strip())

    if lower.startswith("/orderdata "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /orderdata <id> <data akun>", reply_markup=_telegram_admin_main_keyboard())
            return True
        try:
            order_id = int(parts[1])
        except Exception:
            _send_telegram_message(app, chat_id, "ID order harus angka.", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_set_order_account_data_by_id(app, chat_id, order_id, parts[2])

    if lower.startswith("/deleteorder "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: /deleteorder <id>", reply_markup=_telegram_admin_main_keyboard())
            return True
        try:
            order_id = int(parts[1])
        except Exception:
            _send_telegram_message(app, chat_id, "ID order harus angka.", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_delete_order_by_id(app, chat_id, order_id)

    if lower == "/deposits":
        clear_telegram_state(chat_id)
        _render_admin_deposits_menu(app, chat_id, show_all=False)
        return True

    if lower == "/deposits all":
        clear_telegram_state(chat_id)
        _render_admin_deposits_menu(app, chat_id, show_all=True)
        return True

    if lower.startswith("/depositconfirm "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: /depositconfirm <id>", reply_markup=_telegram_admin_main_keyboard())
            return True
        try:
            deposit_id = int(parts[1])
        except Exception:
            _send_telegram_message(app, chat_id, "ID deposit harus angka.", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_confirm_deposit_by_id(app, chat_id, deposit_id)

    if lower.startswith("/depositreject "):
        parts = normalized.split(maxsplit=2)
        if len(parts) < 3:
            _send_telegram_message(app, chat_id, "Format: /depositreject <id> <alasan>", reply_markup=_telegram_admin_main_keyboard())
            return True
        try:
            deposit_id = int(parts[1])
        except Exception:
            _send_telegram_message(app, chat_id, "ID deposit harus angka.", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_reject_deposit_by_id(app, chat_id, deposit_id, parts[2])

    if lower == "/users":
        clear_telegram_state(chat_id)
        _render_admin_users_menu(app, chat_id)
        return True

    if lower.startswith("/userinfo "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: /userinfo <username>", reply_markup=_telegram_admin_main_keyboard())
            return True
        user = get_user_by_username(parts[1].strip())
        if not user or user.get("is_admin"):
            _send_telegram_message(app, chat_id, "❌ User tidak ditemukan.", reply_markup=_telegram_admin_main_inline_markup())
            return True
        _send_telegram_message(app, chat_id, _build_admin_user_info_message(user), reply_markup=_telegram_user_detail_markup(user))
        return True

    if lower.startswith("/addsaldo "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /addsaldo <username> <jumlah>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_update_user_balance(app, chat_id, parts[1], "add", _parse_rupiah_any(parts[2]))

    if lower.startswith("/deductsaldo "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /deductsaldo <username> <jumlah>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_update_user_balance(app, chat_id, parts[1], "deduct", _parse_rupiah_any(parts[2]))

    if lower.startswith("/addtoken "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /addtoken <username> <jumlah>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_update_user_spin_tokens(app, chat_id, parts[1], _parse_rupiah_any(parts[2]), action="add")

    if lower.startswith("/deducttoken ") or lower.startswith("/minustoken ") or lower.startswith("/kurangtoken "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /deducttoken <username> <jumlah>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_update_user_spin_tokens(app, chat_id, parts[1], _parse_rupiah_any(parts[2]), action="deduct")

    if lower.startswith("/resetpass ") or lower.startswith("/resetsandi "):
        parts = normalized.split(maxsplit=2)
        if len(parts) != 3:
            _send_telegram_message(app, chat_id, "Format: /resetpass <username> <password_baru>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_reset_user_password_from_bot(app, chat_id, parts[1], parts[2])

    if lower.startswith("/banuser "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: /banuser <username>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_set_user_ban(app, chat_id, parts[1], True)

    if lower.startswith("/unbanuser "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: /unbanuser <username>", reply_markup=_telegram_admin_main_keyboard())
            return True
        return _admin_set_user_ban(app, chat_id, parts[1], False)

    if lower == "/bginfo":
        clear_telegram_state(chat_id)
        _render_admin_background_menu(app, chat_id)
        return True

    if lower == "/bgupload":
        set_telegram_state(chat_id, {"step": "background_upload"})
        _send_telegram_message(
            app,
            chat_id,
            "Kirim foto, video, atau dokumen untuk background website.\nFormat: JPG/PNG/WEBP/MP4/WEBM/OGV.",
            reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", "admin:menu:background")], [("🏠 Menu Utama", "admin:menu:main")]]),
        )
        return True

    if lower == "/bgreset":
        set_setting("background_filename", None)
        set_setting("background_kind", None)
        clear_telegram_state(chat_id)
        _render_admin_background_menu(app, chat_id, intro="✅ Background website direset ke default.")
        return True

    if lower == "/profit":
        clear_telegram_state(chat_id)
        _render_admin_profit_menu(app, chat_id)
        return True

    if lower.startswith("+profit ") or lower.startswith("/plusprofit ") or lower.startswith("/addprofit "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: +profit <jumlah>", reply_markup=_telegram_admin_main_keyboard())
            return True
        amount = _parse_rupiah_any(parts[1])
        if amount <= 0:
            _send_telegram_message(app, chat_id, "Nominal +profit harus lebih dari 0.", reply_markup=_telegram_admin_main_keyboard())
            return True
        entry = add_profit_adjustment(amount, kind="add")
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Profit berhasil ditambah Rp {entry['amount_text']}.",
            reply_markup=_telegram_profit_markup(),
        )
        _render_admin_profit_menu(app, chat_id)
        return True

    if lower.startswith("-profit ") or lower.startswith("/minprofit ") or lower.startswith("/deductprofit "):
        parts = normalized.split(maxsplit=1)
        if len(parts) != 2:
            _send_telegram_message(app, chat_id, "Format: -profit <jumlah>", reply_markup=_telegram_admin_main_keyboard())
            return True
        amount = _parse_rupiah_any(parts[1])
        if amount <= 0:
            _send_telegram_message(app, chat_id, "Nominal -profit harus lebih dari 0.", reply_markup=_telegram_admin_main_keyboard())
            return True
        entry = add_profit_adjustment(amount)
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Profit berhasil dikurangi Rp {entry['amount_text']}.",
            reply_markup=_telegram_profit_markup(),
        )
        _render_admin_profit_menu(app, chat_id)
        return True

    state = get_telegram_state(chat_id)
    step = str(state.get("step") or "").strip()
    if step == "order_account_username":
        order_id = int(state.get("order_id") or 0)
        if not order_id:
            clear_telegram_state(chat_id)
            _send_admin_main_menu(app, chat_id, "❌ Session input data akun tidak valid.")
            return True
        akun = normalized.strip()
        if not akun:
            _send_telegram_message(
                app,
                chat_id,
                "Akun tidak boleh kosong.\n\nLangkah 1 dari 2\nKirim `akun` dulu.",
                parse_mode="Markdown",
                reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", f"admin:order:{order_id}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
            )
            return True
        set_telegram_state(chat_id, {"step": "order_account_password", "order_id": order_id, "akun": akun})
        _send_telegram_message(
            app,
            chat_id,
            f"Akun diterima: {akun}\n\nLangkah 2 dari 2\nSekarang kirim sandi.",
            reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", f"admin:order:{order_id}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
        )
        return True

    if step == "order_account_password":
        order_id = int(state.get("order_id") or 0)
        akun = str(state.get("akun") or "").strip()
        if not order_id or not akun:
            clear_telegram_state(chat_id)
            _send_admin_main_menu(app, chat_id, "❌ Session input data akun tidak valid.")
            return True
        sandi = normalized.strip()
        if not sandi:
            _send_telegram_message(
                app,
                chat_id,
                "Sandi tidak boleh kosong.\n\nLangkah 2 dari 2\nKirim `sandi` sekarang.",
                parse_mode="Markdown",
                reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", f"admin:order:{order_id}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
            )
            return True
        payload = f"akun: {akun}\nsandi: {sandi}"
        ok = _admin_set_order_account_data_by_id(app, chat_id, order_id, payload, notify=False)
        clear_telegram_state(chat_id)
        if ok:
            _send_telegram_message(
                app,
                chat_id,
                "✅ Data akun berhasil disimpan dengan format:\n\n"
                f"akun: {akun}\n"
                f"sandi: {sandi}",
                reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali ke Order", f"admin:order:{order_id}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
            )
            _render_admin_order_detail(app, chat_id, order_id)
        else:
            _send_telegram_message(
                app,
                chat_id,
                "❌ Data akun gagal disimpan. Coba isi lagi dari detail order.",
                reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali ke Order", f"admin:order:{order_id}:detail")], [("🏠 Menu Utama", "admin:menu:main")]]),
            )
        return True

    if step == "user_balance_input":
        username = str(state.get("username") or "").strip()
        action = str(state.get("action") or "").strip().lower()
        panel_message_id = state.get("panel_message_id")
        if not username or action not in {"add", "deduct"}:
            clear_telegram_state(chat_id)
            _send_admin_main_menu(app, chat_id, "❌ Session input saldo tidak valid.")
            return True
        amount = _parse_rupiah_any(normalized)
        if amount <= 0:
            _render_admin_user_balance_input(
                app,
                chat_id,
                username,
                action,
                message_id=panel_message_id,
                intro="❌ Nominal tidak valid. Masukkan angka lebih dari 0.",
            )
            return True
        ok = _admin_update_user_balance(app, chat_id, username, action, amount, notify=False)
        clear_telegram_state(chat_id)
        if ok:
            verb = "ditambah" if action == "add" else "dikurangi"
            _render_admin_user_detail(
                app,
                chat_id,
                username,
                message_id=panel_message_id,
                intro=f"✅ Saldo berhasil {verb} Rp {_format_rupiah(amount)}.",
            )
        else:
            _render_admin_user_balance_input(
                app,
                chat_id,
                username,
                action,
                message_id=panel_message_id,
                intro="❌ Gagal memproses saldo. Cek data user atau nominal lalu coba lagi.",
            )
        return True

    if step == "user_token_input":
        username = str(state.get("username") or "").strip()
        action = str(state.get("action") or "add").strip().lower()
        panel_message_id = state.get("panel_message_id")
        if not username or action not in {"add", "deduct"}:
            clear_telegram_state(chat_id)
            _send_admin_main_menu(app, chat_id, "❌ Session input token tidak valid.")
            return True
        amount = _parse_rupiah_any(normalized)
        if amount <= 0:
            _render_admin_user_token_input(
                app,
                chat_id,
                username,
                action=action,
                message_id=panel_message_id,
                intro="❌ Jumlah token tidak valid. Masukkan angka lebih dari 0.",
            )
            return True
        ok = _admin_update_user_spin_tokens(app, chat_id, username, amount, action=action, notify=False)
        clear_telegram_state(chat_id)
        if ok:
            _render_admin_user_detail(
                app,
                chat_id,
                username,
                message_id=panel_message_id,
                intro=f"✅ {SPIN_TOKEN_NAME} berhasil {'ditambah' if action == 'add' else 'dikurangi'} {amount}.",
            )
        else:
            _render_admin_user_token_input(
                app,
                chat_id,
                username,
                action=action,
                message_id=panel_message_id,
                intro=f"❌ Gagal {'menambahkan' if action == 'add' else 'mengurangi'} token. Cek data user lalu coba lagi.",
            )
        return True

    if step == "user_password_reset_input":
        username = str(state.get("username") or "").strip()
        panel_message_id = state.get("panel_message_id")
        if not username:
            clear_telegram_state(chat_id)
            _send_admin_main_menu(app, chat_id, "❌ Session reset sandi tidak valid.")
            return True
        new_password = normalized.strip()
        if len(new_password) < 4:
            _render_admin_user_password_input(
                app,
                chat_id,
                username,
                message_id=panel_message_id,
                intro="❌ Password baru minimal 4 karakter.",
            )
            return True
        ok = _admin_reset_user_password_from_bot(app, chat_id, username, new_password, notify=False)
        clear_telegram_state(chat_id)
        if ok:
            _render_admin_user_detail(
                app,
                chat_id,
                username,
                message_id=panel_message_id,
                intro="✅ Password user berhasil direset.",
            )
        else:
            _render_admin_user_password_input(
                app,
                chat_id,
                username,
                message_id=panel_message_id,
                intro="❌ Gagal reset password. Coba lagi.",
            )
        return True

    if step in {"profit_add_input", "profit_deduct_input"}:
        panel_message_id = state.get("panel_message_id")
        amount = _parse_rupiah_any(normalized)
        is_add = step == "profit_add_input"
        if amount <= 0:
            render_input = _render_admin_profit_add_input if is_add else _render_admin_profit_deduct_input
            render_input(app, chat_id, message_id=panel_message_id, intro="❌ Nominal tidak valid. Masukkan angka lebih dari 0.")
            return True
        entry = add_profit_adjustment(amount, kind="add" if is_add else "deduct")
        clear_telegram_state(chat_id)
        _render_admin_profit_menu(app, chat_id, message_id=panel_message_id)
        _send_telegram_message(
            app,
            chat_id,
            f"✅ Profit berhasil {'ditambah' if is_add else 'dikurangi'} Rp {entry['amount_text']}.",
            reply_markup=_telegram_inline_keyboard([[("📈 Lihat Profit", "admin:menu:profit")], [("🏠 Menu Utama", "admin:menu:main")]]),
        )
        return True

    if step == "background_upload":
        _send_telegram_message(
            app,
            chat_id,
            "Saya sedang menunggu file background. Kirim foto/video/dokumen atau ketik ❌ Batal.",
            reply_markup=_telegram_inline_keyboard([[("⬅️ Kembali", "admin:menu:background")], [("🏠 Menu Utama", "admin:menu:main")]]),
        )
        return True

    return False


def start_telegram_bot_polling(app: Flask):
    """
    Bot telegram untuk:
    - menerima notifikasi dari web (via sendMessage)
    - admin command /konfirmasi & /batalkan
    - admin bisa mengelola fitur admin panel dari chat bot
    - user bisa /start <username> untuk menghubungkan chat_id
    """
    if not TELEGRAM_BOT_TOKEN:
        return

    def worker():
        # Hindari dobel thread saat debug reloader
        if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
            return

        # Pastikan webhook dimatikan (kalau ada) agar getUpdates bisa jalan
        try:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteWebhook",
                json={"drop_pending_updates": False},
                timeout=6,
            )
        except Exception:
            pass

        warned_conflict = False
        offset_val = get_setting("telegram_last_update_id", "0") or "0"
        try:
            last_update_id = int(offset_val)
        except Exception:
            last_update_id = 0
        while True:
            try:
                params = {"timeout": 20, "offset": last_update_id + 1}
                res = requests.get(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
                    params=params,
                    timeout=25,
                )
                res.raise_for_status()
                data = res.json()
                if not data.get("ok"):
                    time.sleep(2)
                    continue

                has_new_update = False
                for upd in data.get("result", []) or []:
                    upd_id = int(upd.get("update_id") or 0)
                    if upd_id > last_update_id:
                        last_update_id = upd_id
                        has_new_update = True

                    callback = upd.get("callback_query") or {}
                    if callback:
                        cb_id = str(callback.get("id") or "").strip()
                        cb_data = str(callback.get("data") or "").strip()
                        cb_msg = callback.get("message") or {}
                        cb_chat = cb_msg.get("chat") or {}
                        cb_chat_id = str(cb_chat.get("id") or "").strip()
                        cb_message_id = cb_msg.get("message_id")
                        if cb_chat_id and cb_chat_id in TELEGRAM_CHAT_IDS:
                            if _handle_admin_callback(app, cb_chat_id, cb_message_id, cb_data, cb_id):
                                continue
                        if cb_id:
                            _answer_telegram_callback(app, cb_id)
                        continue

                    msg = upd.get("message") or upd.get("edited_message") or {}
                    chat = msg.get("chat") or {}
                    chat_id = str(chat.get("id") or "").strip()
                    text = (msg.get("text") or msg.get("caption") or "").strip()

                    if not chat_id:
                        continue

                    if chat_id in TELEGRAM_CHAT_IDS and _handle_admin_media_message(app, chat_id, msg):
                        continue

                    if text == "❌ Batal":
                        clear_telegram_state(chat_id)
                        if chat_id in TELEGRAM_CHAT_IDS:
                            _send_admin_main_menu(app, chat_id, "✅ Proses dibatalkan.")
                        else:
                            _send_telegram_message(app, chat_id, "✅ Proses dibatalkan.", reply_markup=_telegram_remove_keyboard())
                        continue

                    # USER link: /start <username>
                    if text.startswith("/start"):
                        parts = text.split(maxsplit=1)
                        if len(parts) == 2:
                            uname = parts[1].strip()
                            if uname and get_user_by_username(uname):
                                ensure_user_saldo(uname)
                                set_user_telegram_chat_id(uname, chat_id)
                                clear_telegram_state(chat_id)
                                _send_telegram_message(
                                    app,
                                    chat_id,
                                    f"✅ Akun '{uname}' berhasil terhubung.",
                                    reply_markup=_telegram_remove_keyboard(),
                                )
                            else:
                                _send_telegram_message(
                                    app,
                                    chat_id,
                                    "Kirim: /start <username> (username harus sama dengan akun di website).",
                                )
                        else:
                            clear_telegram_state(chat_id)
                            if chat_id in TELEGRAM_CHAT_IDS:
                                _send_admin_main_menu(app, chat_id)
                            else:
                                _send_telegram_message(
                                    app,
                                    chat_id,
                                    "Kirim: /start <username> untuk menghubungkan akun website.",
                                )
                        continue

                    if not text:
                        continue

                    # ADMIN only
                    if chat_id in TELEGRAM_CHAT_IDS and text.startswith("/konfirmasi"):
                        _handle_admin_konfirmasi(app, chat_id, text)
                        continue
                    if chat_id in TELEGRAM_CHAT_IDS and text.startswith("/batalkan"):
                        _handle_admin_batalkan(app, chat_id, text)
                        continue
                    if chat_id in TELEGRAM_CHAT_IDS and _handle_admin_conversation(app, chat_id, text):
                        continue

                if has_new_update:
                    set_setting("telegram_last_update_id", str(last_update_id))
            except Exception as exc:
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                if status_code == 409 and not warned_conflict:
                    warned_conflict = True
                    app.logger.warning(
                        "Telegram polling conflict (409). Pastikan hanya 1 instance bot yang polling, "
                        "atau matikan polling dengan TELEGRAM_POLLING_ENABLED=0."
                    )
                    # Stop agar tidak spam log terus-menerus
                    return
                app.logger.warning("Telegram polling error: %s", exc)
                time.sleep(3)

    threading.Thread(target=worker, daemon=True, name="telegram-bot-polling").start()


def get_background_media():
    filename = get_setting("background_filename")
    media_kind = get_setting("background_kind")
    if not filename or not media_kind:
        return None
    file_path = UPLOAD_DIR / filename
    if not file_path.exists():
        return None
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".ogv": "video/ogg",
    }
    return {
        "filename": filename,
        "kind": media_kind,
        "mime": mime_map.get(file_path.suffix.lower(), "application/octet-stream"),
    }


def list_user_orders(user_id: int):
    auto_complete_sent_orders()
    with connect_db() as conn:
        rows = conn.execute(
            """
            SELECT o.*, u.username, u.display_name
            FROM orders o
            JOIN users u ON u.id = o.user_id
            WHERE o.user_id = ?
            ORDER BY o.id DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_all_orders(limit: int | None = None):
    auto_complete_sent_orders()
    sql = """
            SELECT o.*, u.username, u.display_name
            FROM orders o
            JOIN users u ON u.id = o.user_id
            ORDER BY o.id DESC
            """
    params: tuple = ()
    if limit and int(limit) > 0:
        sql += "\nLIMIT ?"
        params = (int(limit),)
    with connect_db() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def _parse_any_datetime(value) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    local_tz = datetime.now().astimezone().tzinfo
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=local_tz)
        return dt.astimezone(local_tz)
    except Exception:
        pass
    for fmt in ("%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=local_tz)
        except Exception:
            continue
    return None


def _is_excluded_from_profit_recap(username: str) -> bool:
    uname = str(username or "").strip().lower()
    if not uname:
        return False
    if uname in {str(admin_name).strip().lower() for admin_name in ADMIN_ACCOUNTS.keys()}:
        return True
    if any(marker in uname for marker in ("test", "tester", "uji", "dummy")):
        return True
    user = get_user_by_username(uname)
    return bool(user and user.get("is_admin"))


def _normalize_nominal_key(value: str) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _infer_topup_game_slug(game_name: str) -> str | None:
    normalized = _normalize_nominal_key(game_name)
    if not normalized:
        return None
    if normalized in {"free fire", "free fire (ep ep)"}:
        return "freefire"
    if "mobile legends" in normalized:
        return "mlbb"
    if normalized == "roblox":
        return "roblox"
    return None


def _lookup_topup_profit_amount(game_slug: str, nominal: str) -> int:
    nominal_key = _normalize_nominal_key(nominal)
    if not nominal_key:
        return 0
    for category in list_topup_catalog(game_slug):
        for item in category.get("items") or []:
            if _normalize_nominal_key(item.get("nominal") or "") == nominal_key:
                return int(item.get("profit_amount") or 0)
    return 0


def _get_order_profit_amount(order: dict) -> int:
    slug = _infer_topup_game_slug(order.get("game") or order.get("game_name") or "")
    if slug:
        profit_amount = _lookup_topup_profit_amount(slug, order.get("nominal") or "")
        if profit_amount > 0:
            return profit_amount
    return int(order.get("charged_amount") or 0) or _parse_rupiah_any(order.get("price_text") or "")


def _build_profit_bucket(label: str, orders: list[dict], deposits: list[dict], adjustments: list[dict] | None = None) -> dict:
    clean_orders = [o for o in orders if not _is_excluded_from_profit_recap(o.get("username") or "")]
    clean_deposits = [d for d in deposits if not _is_excluded_from_profit_recap(d.get("username") or "")]
    manual_additions = [a for a in (adjustments or []) if _normalize_profit_adjustment_kind(a.get("kind")) == "add"]
    manual_deductions = [a for a in (adjustments or []) if _normalize_profit_adjustment_kind(a.get("kind")) == "deduct"]

    product_orders = [o for o in clean_orders if str(o.get("status") or "") != "canceled"]
    delivered_orders = [o for o in clean_orders if str(o.get("status") or "") in {"sent", "done_wait", "done"}]
    successful_deposits = [d for d in clean_deposits if str(d.get("status") or "") == "Berhasil"]

    product_total = sum(_get_order_profit_amount(o) for o in product_orders)
    delivered_total = sum(_get_order_profit_amount(o) for o in delivered_orders)
    deposit_fee_total = sum(int(d.get("admin_fee") or 0) for d in successful_deposits)
    deposit_nominal_total = sum(int(d.get("nominal") or 0) for d in successful_deposits)
    manual_addition_total = sum(int(a.get("amount") or 0) for a in manual_additions)
    manual_deduction_total = sum(int(a.get("amount") or 0) for a in manual_deductions)
    combined_total = (product_total + deposit_fee_total + manual_addition_total) - manual_deduction_total

    return {
        "label": label,
        "product_order_count": len(product_orders),
        "product_order_total": product_total,
        "product_order_total_text": _format_rupiah(product_total),
        "delivered_order_count": len(delivered_orders),
        "delivered_order_total": delivered_total,
        "delivered_order_total_text": _format_rupiah(delivered_total),
        "deposit_success_count": len(successful_deposits),
        "deposit_fee_total": deposit_fee_total,
        "deposit_fee_total_text": _format_rupiah(deposit_fee_total),
        "deposit_nominal_total": deposit_nominal_total,
        "deposit_nominal_total_text": _format_rupiah(deposit_nominal_total),
        "manual_addition_count": len(manual_additions),
        "manual_addition_total": manual_addition_total,
        "manual_addition_total_text": _format_rupiah(manual_addition_total),
        "manual_deduction_count": len(manual_deductions),
        "manual_deduction_total": manual_deduction_total,
        "manual_deduction_total_text": _format_rupiah(manual_deduction_total),
        "combined_total": combined_total,
        "combined_total_text": _format_rupiah(combined_total),
    }


def get_profit_recap() -> dict:
    orders = list_all_orders()
    all_deposits = list_deposits(status=None)
    adjustments = list_profit_adjustments(limit=None)
    all_time = _build_profit_bucket("Semua waktu", orders, all_deposits, adjustments)

    now_local = datetime.now().astimezone()
    today_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_3_days_start = today_start - timedelta(days=2)
    last_7_days_start = today_start - timedelta(days=6)

    def filter_orders_since(start_dt: datetime) -> list[dict]:
        filtered = []
        for order in orders:
            created_dt = _parse_any_datetime(order.get("created_at"))
            if created_dt and created_dt >= start_dt:
                filtered.append(order)
        return filtered

    def filter_deposits_since(start_dt: datetime) -> list[dict]:
        filtered = []
        for deposit in all_deposits:
            reference_dt = _parse_any_datetime(deposit.get("resolved_at") or deposit.get("waktu"))
            if reference_dt and reference_dt >= start_dt:
                filtered.append(deposit)
        return filtered

    def filter_adjustments_since(start_dt: datetime) -> list[dict]:
        filtered = []
        for item in adjustments:
            created_dt = _parse_any_datetime(item.get("created_at"))
            if created_dt and created_dt >= start_dt:
                filtered.append(item)
        return filtered

    periods = [
        _build_profit_bucket("Hari ini", filter_orders_since(today_start), filter_deposits_since(today_start), filter_adjustments_since(today_start)),
        _build_profit_bucket("3 hari terakhir", filter_orders_since(last_3_days_start), filter_deposits_since(last_3_days_start), filter_adjustments_since(last_3_days_start)),
        _build_profit_bucket("7 hari terakhir", filter_orders_since(last_7_days_start), filter_deposits_since(last_7_days_start), filter_adjustments_since(last_7_days_start)),
        _build_profit_bucket("Bulan ini", filter_orders_since(month_start), filter_deposits_since(month_start), filter_adjustments_since(month_start)),
    ]

    all_time["periods"] = periods
    all_time["adjustments"] = adjustments[:5]
    return all_time


def get_order(order_id: int):
    auto_complete_sent_orders()
    with connect_db() as conn:
        row = conn.execute(
            """
            SELECT o.*, u.username, u.display_name
            FROM orders o
            JOIN users u ON u.id = o.user_id
            WHERE o.id = ?
            """,
            (order_id,),
        ).fetchone()
        return dict(row) if row else None


def update_order_status(order_id: int, status: str):
    now = datetime.now(timezone.utc).isoformat()
    order = get_order(order_id)
    if not order:
        return False

    old_status = str(order.get("status") or "")
    refund_processed = int(order.get("refund_processed") or 0) == 1
    with connect_db() as conn:
        conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?", (status, now, order_id))
        conn.commit()
    if status == "canceled" and old_status != "canceled" and not refund_processed:
        username = str(order.get("username") or "").strip()
        user = get_user_by_username(username) if username else None
        premium_product_code = str(order.get("premium_product_code") or "").strip().lower()
        if premium_product_code:
            restore_premium_stock(premium_product_code)
        if user and not user.get("is_admin"):
            refund_amount = int(order.get("charged_amount") or 0) or _parse_rupiah_any(order.get("price_text") or "")
            if refund_amount > 0:
                ensure_user_saldo(username)
                add_user_saldo(username, refund_amount)
        with connect_db() as conn:
            conn.execute("UPDATE orders SET refund_processed = 1 WHERE id = ?", (order_id,))
            conn.commit()
    return True


def user_confirm_order_done(order_id: int) -> bool:
    order = get_order(order_id)
    if not order or order.get("status") not in {"done_wait", "done"}:
        return False
    update_order_status(order_id, "done")
    return True


def update_order_account_data(order_id: int, account_data: str):
    now = datetime.now(timezone.utc).isoformat()
    order = get_order(order_id)
    if not order:
        return None
    with connect_db() as conn:
        conn.execute(
            "UPDATE orders SET game_account_name = ?, updated_at = ? WHERE id = ?",
            (str(account_data or "").strip(), now, order_id),
        )
        conn.commit()
    return get_order(order_id)


def delete_order(order_id: int):
    with connect_db() as conn:
        conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))
        conn.commit()


def mark_order_wa_sent(order_id: int):
    with connect_db() as conn:
        conn.execute("UPDATE orders SET wa_sent = 1 WHERE id = ?", (order_id,))
        conn.commit()


def serialize_order(o: dict):
    status_map = dict(STATUSES)
    is_premium = str(o.get("game") or "") == "Premium Account"
    game_id_display = str(o.get("game_id") or "").strip() or "-"
    game_account_name = str(o.get("game_account_name") or "").strip()
    game_account_name_display = game_account_name or ("Menunggu data akun dari admin" if is_premium else "-")
    return {
        "id": o["id"],
        "user_id": o["user_id"],
        "username": o["username"],
        "display_name": o["display_name"],
        "game": o["game"],
        "nominal": o["nominal"],
        "price_text": o["price_text"],
        "game_id": o["game_id"],
        "game_account_name": o["game_account_name"],
        "game_id_display": game_id_display,
        "game_account_name_display": game_account_name_display,
        "is_premium": is_premium,
        "status": o["status"],
        "status_label": status_map.get(o["status"], o["status"]),
        "wa_sent": bool(o["wa_sent"]),
        "created_at": o["created_at"],
        "updated_at": o["updated_at"],
    }


def create_app():
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "nxs-secret-key-change-me")
    app.permanent_session_lifetime = timedelta(days=30)
    app.jinja_loader = DictLoader(TEMPLATES)
    app.config["MAX_CONTENT_LENGTH"] = 3 * 1024 * 1024

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    delete_expired_local_promos()
    expire_outdated_redeem_codes()
    expire_outdated_user_vouchers()
    for u, p in ADMIN_ACCOUNTS.items():
        ensure_admin_seed(u, p)

    def current_user():
        user_id = session.get("user_id")
        if not user_id:
            return None
        return get_user_by_id(int(user_id))

    def banned_user_message() -> str:
        return "MOHON HUBUNGI ADMIN UNTUK AJU BANDING: 6283175295081 / 6285220281878"

    def is_banned_user(user: dict | None = None) -> bool:
        u = user or current_user()
        if not u or u.get("is_admin"):
            return False
        return bool(u.get("is_banned"))

    def banned_user_guard(user: dict | None = None):
        return None

    def flash_once(message: str, category: str = "error"):
        flashes = session.get("_flashes", [])
        if not any(cat == category and msg == message for cat, msg in flashes):
            flash(message, category)

    def login_required():
        u = current_user()
        if not u:
            flash_once("Wajib login dulu untuk melihat harga dan memesan.", "error")
            return redirect(url_for("login"))
        return None

    def admin_required():
        u = current_user()
        if not u or not u.get("is_admin"):
            flash("Akses admin saja.", "error")
            return redirect(url_for("admin_login"))
        return None

    def is_apk_request() -> bool:
        """
        Mode APK khusus cocok untuk wrapper seperti freewebtoapk.

        Aturan:
        - Browser biasa tetap pakai tampilan lama.
        - APK bisa membuka URL awal dengan ?apk=1 lalu mode disimpan ke session.
        - Untuk mematikan paksa, buka ?apk=0.
        - Kalau WebView terdeteksi dari header / user-agent, mode juga ikut tersimpan.
        """
        try:
            apk_flag = str(request.args.get("apk") or "").strip().lower()
            if apk_flag in {"0", "false", "off", "no"}:
                session.pop("apk_mode", None)
                return False
            if apk_flag in {"1", "true", "on", "yes"}:
                session["apk_mode"] = "1"
                return True

            # Header yang sering dipakai aplikasi wrapper
            # - X-Requested-With sering berisi nama package Android
            # - X-App-Client / X-From-APK bisa Anda tambahkan dari APK sendiri
            xrw = str(request.headers.get("X-Requested-With") or "")
            xclient = str(request.headers.get("X-App-Client") or "")
            xfrom = str(request.headers.get("X-From-APK") or "")
            if xfrom.strip() == "1":
                session["apk_mode"] = "1"
                return True
            if xclient.strip().lower() in {"apk", "android", "webview"}:
                session["apk_mode"] = "1"
                return True
            if xrw and "." in xrw and "android" in xrw.lower():
                session["apk_mode"] = "1"
                return True

            ua = str(request.headers.get("User-Agent") or "").lower()
            # Android WebView biasanya mengandung "; wv" atau "version/".
            if "android" in ua and ("; wv" in ua or " webview" in ua):
                session["apk_mode"] = "1"
                return True
            if "android" in ua and "version/" in ua and "chrome/" in ua and "mobile" in ua and "; wv" in ua:
                session["apk_mode"] = "1"
                return True
            if str(session.get("apk_mode") or "") == "1":
                return True
        except Exception:
            return False
        return False

    @app.context_processor
    def inject_globals():
        u = current_user()
        saldo_text = "0"
        if u and u.get("username"):
            try:
                if u.get("is_admin"):
                    saldo_text = "∞"
                else:
                    ensure_user_saldo(u["username"])
                    saldo_text = _format_rupiah(get_user_saldo(u["username"]))
            except Exception:
                saldo_text = "0"
        spin_tokens = 0
        if u and u.get("username") and not u.get("is_admin"):
            try:
                spin_tokens = get_user_spin_tokens(u["username"])
            except Exception:
                spin_tokens = 0
        return {
            "brand_name": BRAND_NAME,
            "brand_short": BRAND_SHORT,
            "current_user": u,
            "is_logged_in": u is not None,
            "is_admin": bool(u and u.get("is_admin")),
            "is_apk": is_apk_request(),
            "current_path": str(getattr(request, "path", "") or ""),
            "admin_contacts": ADMIN_CONTACTS,
            "is_banned_user": is_banned_user(u),
            "banned_overlay_message": banned_user_message(),
            "deposit_admin_fee_percent": DEPOSIT_ADMIN_FEE_PERCENT,
            "status_map": dict(STATUSES),
            "statuses": STATUSES,
            "background_media": get_background_media(),
            "cs_link": CS_LINK,
            "saldo_text": saldo_text,
            "spin_tokens": spin_tokens,
            "spin_token_name": SPIN_TOKEN_NAME,
        }

    @app.get("/assets/style.css")
    def style_css():
        return Response(STYLE_CSS, mimetype="text/css")

    @app.get("/assets/main.js")
    def main_js():
        return Response(MAIN_JS, mimetype="text/javascript")

    @app.get("/uploads/<path:filename>")
    def uploaded_file(filename: str):
        return send_from_directory(UPLOAD_DIR, filename)

    @app.get("/")
    def landing():
        u = current_user()
        banned_guard = banned_user_guard(u)
        if banned_guard:
            return banned_guard
        if u:
            return redirect(url_for("home"))
        return render_template("landing.html")

    @app.get("/beranda")
    def home():
        guard = login_required()
        if guard:
            return guard
        menus = []
        for slug, title, available in HOME_MENUS:
            if available and slug == "topup":
                url = url_for("topup")
            elif available and slug == "premium":
                url = url_for("premium")
            elif available and slug == "spin":
                url = url_for("spin_wheel")
            else:
                url = url_for("feature", slug=slug)
            menus.append(
                {
                    "slug": slug,
                    "title": title,
                    "available": available,
                    "url": url,
                    "desc": "Buka menu sekarang." if available else "Belum ada fitur ini ya mohon maaf.",
                }
            )
        return render_template("home.html", menus=menus)

    @app.get("/fitur/<slug>")
    def feature(slug: str):
        guard = login_required()
        if guard:
            return guard
        if slug == "premium":
            return redirect(url_for("premium"))
        if slug in {"spin", "voucher"}:
            return redirect(url_for("voucher_center" if slug == "voucher" else "spin_wheel"))
        title_map = {
            "topup": "Top Up",
            "spin": "Spin & Voucher",
            "voucher": "Voucher",
            "joki": "Joki",
            "jasa": "Jasa",
            "premium": "Premium Account",
            "nokos": "Nokos",
        }
        title = title_map.get(slug, slug.replace("-", " ").title())
        message = "Belum ada fitur ini ya mohon maaf."
        if slug in {"joki", "jasa", "premium"}:
            message = "Maaf belum ada stock untuk saat ini."
        return render_template("unavailable.html", title=title, message=message)

    @app.get("/stok")
    def stock():
        guard = login_required()
        if guard:
            return guard
        jenis = (request.args.get("jenis") or "Fitur").strip()
        item = (request.args.get("item") or "").strip()
        title = f"{jenis} {item}".strip() if item else jenis
        message = "Maaf ya belum ada stock untuk saat ini."
        return render_template("unavailable.html", title=title, message=message)

    @app.route("/daftar", methods=["GET", "POST"])
    def register():
        u = current_user()
        banned_guard = banned_user_guard(u)
        if banned_guard:
            return banned_guard
        if u:
            return redirect(url_for("home"))
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            email = (request.form.get("email") or "").strip()
            password = request.form.get("password") or ""

            if not username or not email or not password:
                flash("Semua field wajib diisi.", "error")
                return render_template("register.html")

            if username.lower() in {x.lower() for x in ADMIN_ACCOUNTS.keys()} or get_user_by_username(username):
                flash("Username sudah digunakan", "error")
                return render_template("register.html")

            user_id = create_user(username, email, password)
            session.clear()
            session.permanent = True
            session["user_id"] = user_id
            flash("Akun berhasil dibuat. Selamat datang di NEXUS STORE!", "success")
            return redirect(url_for("home"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        u = current_user()
        banned_guard = banned_user_guard(u)
        if banned_guard:
            return banned_guard
        if u:
            return redirect(url_for("home"))
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""

            user = get_user_by_username(username)
            if not user or user.get("is_admin") or not check_password_hash(user["password_hash"], password):
                flash("Username atau password salah.", "error")
                return render_template("login.html")
            if bool(user.get("is_banned")):
                flash(banned_user_message(), "error")
                return render_template("login.html")

            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            flash("Login berhasil.", "success")
            return redirect(url_for("home"))
        return render_template("login.html")

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if current_user() and current_user().get("is_admin"):
            return redirect(url_for("admin_panel"))
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""

            if username not in ADMIN_ACCOUNTS or password != ADMIN_ACCOUNTS[username]:
                flash("Username atau password admin salah.", "error")
                return render_template("admin_login.html")

            admin = get_user_by_username(username)
            if not admin:
                ensure_admin_seed(username, ADMIN_ACCOUNTS[username])
                admin = get_user_by_username(username)

            session.clear()
            session.permanent = True
            session["user_id"] = admin["id"]
            flash("Login admin berhasil.", "success")
            return redirect(url_for("admin_panel"))
        return render_template("admin_login.html")

    @app.get("/logout")
    def logout():
        session.clear()
        flash("Kamu sudah logout.", "success")
        return redirect(url_for("landing"))

    @app.get("/topup")
    def topup():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        game = (request.args.get("game") or "freefire").strip().lower()
        topup_method = (request.args.get("method") or "").strip().lower()
        if game == "roblox":
            # Saat ini hanya mode "5hari" yang aktif (via login dinonaktifkan sesuai request)
            if topup_method not in {"5hari"}:
                topup_method = "5hari"
        else:
            topup_method = ""
        games = list_topup_games()
        available_games = {g["slug"]: bool(g["available"]) for g in games}
        if not available_games.get(game):
            return render_template(
                "unavailable.html",
                title="Top Up",
                message="Maaf ya belum ada stock untuk saat ini.",
            )
        topup_game = get_topup_game_config(game) or get_topup_game_config("freefire") or {}
        topup_game["slug"] = game
        if topup_game.get("custom_pricing"):
            custom_cfg = dict(topup_game.get("custom_pricing") or {})
            default_qty = int(custom_cfg.get("default_qty") or 1)
            default_total = (default_qty * int(custom_cfg.get("unit_price") or 0)) + int(custom_cfg.get("service_fee") or 0)
            custom_cfg["default_total_text"] = _format_rupiah(default_total)
            topup_game["custom_pricing"] = custom_cfg
        return render_template(
            "topup.html",
            catalog=list_topup_catalog(game),
            games=games,
            topup_game=topup_game,
            topup_method=topup_method,
            prefill_code=(request.args.get("code") or "").strip().upper(),
            prefill_voucher=(request.args.get("voucher") or "").strip().upper(),
            checkout_vouchers=list_checkout_discount_vouchers(int(u["id"])),
        )

    @app.get("/topup/roblox/5hari")
    def roblox_robux_5hari():
        guard = login_required()
        if guard:
            return guard

        # Flatten catalog Roblox dari data website
        flat_items: list[dict] = []
        for grp in ROBLOX_FIXED_PRICE_CATALOG:
            for it in (grp.get("items") or []):
                received = _extract_first_number(str(it.get("nominal") or ""))
                must_set = _robux_gamepass_price_for_received(received)
                flat_items.append(
                    {
                        "received": received,
                        "received_text": f"{received:,}".replace(",", "."),
                        "must_set": must_set,
                        "must_set_text": f"{must_set:,}".replace(",", "."),
                        "price_text": str(it.get("price") or "").strip() or "-",
                    }
                )
        # Sort agar rapi dari kecil ke besar
        flat_items.sort(key=lambda x: int(x.get("received") or 0))

        def pick_items_allowed(allowed: set[int] | None = None, min_rbx: int | None = None, max_rbx: int | None = None) -> list[dict]:
            out = []
            for x in flat_items:
                r = int(x.get("received") or 0)
                if allowed is not None and r not in allowed:
                    continue
                if min_rbx is not None and r < min_rbx:
                    continue
                if max_rbx is not None and r > max_rbx:
                    continue
                out.append(x)
            return out

        fixed_categories = [
            {"title": "🟢 KATEGORI KECIL", "items": pick_items_allowed(allowed={100})},
            {"title": "🟡 KATEGORI MENENGAH", "items": pick_items_allowed(min_rbx=500, max_rbx=5000)},
            {"title": "🔵 KATEGORI BESAR", "items": pick_items_allowed(min_rbx=6000, max_rbx=10000)},
        ]
        # Filter kosong (kalau suatu saat catalog berubah)
        fixed_categories = [c for c in fixed_categories if c.get("items")]

        return render_template("robux_5hari.html", fixed_categories=fixed_categories)

    @app.get("/premium")
    def premium():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        return render_template(
            "premium.html",
            products=list_premium_products(),
            prefill_code=(request.args.get("code") or "").strip().upper(),
            prefill_voucher=(request.args.get("voucher") or "").strip().upper(),
            checkout_vouchers=list_checkout_discount_vouchers(int(u["id"])),
        )

    @app.get("/spin")
    def spin_wheel():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""
        ensure_user_saldo(username)
        spin_tokens = get_user_spin_tokens(username)
        wheel_labels = []
        total = len(SPIN_WHEEL_SEGMENTS)
        for idx, item in enumerate(SPIN_WHEEL_SEGMENTS):
            angle = (360 / total) * idx + (360 / total / 2)
            wheel_labels.append(
                {
                    "name": item["name"],
            "transform": f"translate(-50%, -50%) rotate({angle}deg) translateY(-108px) rotate({-angle}deg)",
                }
            )
        return render_template(
            "spin.html",
            spin_segments=SPIN_WHEEL_SEGMENTS,
            wheel_labels=wheel_labels,
            spin_tokens=spin_tokens,
        )

    @app.post("/api/spin/play")
    def api_spin_play():
        guard = login_required()
        if guard:
            return jsonify({"ok": False, "error": "Wajib login dulu."}), 401
        u = current_user()
        username = u.get("username") or ""
        ensure_user_saldo(username)
        ok, msg, result = perform_spin_for_user(int(u["id"]), username)
        if not ok or not result:
            return jsonify(
                {
                    "ok": False,
                    "error": msg or "Spin gagal diproses.",
                    "spin_tokens": get_user_spin_tokens(username),
                    "spin_cost": SPIN_COST_PER_ROLL,
                }
            ), 400
        return jsonify({"ok": True, **result})

    @app.get("/voucher")
    def voucher_center():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""
        ensure_user_saldo(username)
        vouchers = list_user_vouchers(int(u["id"]))
        vouchers_active = [item for item in vouchers if item.get("status") == "active"]
        vouchers_history = [item for item in vouchers if item.get("status") != "active"]
        return render_template(
            "voucher.html",
            vouchers_active=vouchers_active,
            vouchers_history=vouchers_history,
            active_count=len(vouchers_active),
        )

    @app.post("/voucher/redeem-code")
    def voucher_claim_code():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        redeem_code = (request.form.get("redeem_code") or "").strip().upper()
        ok, msg, voucher = claim_redeem_code_for_user(int(u["id"]), redeem_code)
        if not ok:
            flash(msg, "error")
            return redirect(url_for("voucher_center"))
        flash(
            f"✅ Kode berhasil disimpan ke Voucher: {voucher.get('reward_name')} | Kode: {voucher.get('code')}",
            "success",
        )
        return redirect(url_for("voucher_center"))

    @app.post("/voucher/<int:voucher_id>/redeem")
    def voucher_redeem_item(voucher_id: int):
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""
        ok, msg, new_balance = redeem_balance_voucher(voucher_id, int(u["id"]), username)
        if not ok:
            flash(msg, "error")
            return redirect(url_for("voucher_center"))
        flash(f"✅ Voucher berhasil ditukar. Saldo sekarang Rp {_format_rupiah(new_balance)}", "success")
        return redirect(url_for("voucher_center"))

    @app.post("/topup/pesan")
    def submit_order():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        game = (request.form.get("game") or "freefire").strip().lower()
        product_code = (request.form.get("product_code") or "").strip().lower()
        account_id = ((request.form.get("account_id") or request.form.get("ff_id")) or "").strip()
        account_name = ((request.form.get("account_name") or request.form.get("ff_name")) or "").strip()
        order_qty = _parse_rupiah_any(request.form.get("order_qty") or "") or 1
        order_qty = max(1, min(50, int(order_qty or 1)))
        custom_quantity = _parse_rupiah_any(request.form.get("custom_quantity") or "") or 1
        promo_code = (request.form.get("promo_code") or "").strip().upper()
        voucher_code = (request.form.get("voucher_code") or "").strip().upper()
        client_final_amount = _parse_rupiah_any(request.form.get("final_price_amount") or "")
        games = {g["slug"]: g for g in list_topup_games()}
        if not games.get(game, {}).get("available"):
            flash("Game top up ini belum tersedia.", "error")
            return redirect(url_for("topup"))
        topup_game = get_topup_game_config(game) or {}
        order_payload = build_topup_order_payload(game, product_code, custom_quantity=custom_quantity, order_qty=order_qty)
        if not order_payload:
            flash("Pilih nominal yang valid dulu.", "error")
            return redirect(url_for("topup", game=game))

        if not account_id:
            flash("Lengkapi data pesanan dulu.", "error")
            return redirect(url_for("topup", game=game))
        if not bool(topup_game.get("show_account_name", True)):
            account_name = account_id
        if bool(topup_game.get("show_account_name", True)) and not account_name:
            flash("Lengkapi data pesanan dulu.", "error")
            return redirect(url_for("topup", game=game))

        # Sistem saldo: otomatis kurangi saldo saat transaksi
        username = u.get("username") or ""
        ensure_user_saldo(username)
        price_amount_original = int(order_payload.get("price_amount") or 0)
        price_amount_final = price_amount_original

        discount_source = None
        discount_code = voucher_code or promo_code
        if discount_code:
            ok_discount, msg_discount, discount_percent, discount_source = resolve_checkout_discount(
                discount_code,
                username,
                int(u["id"]),
            )
            if not ok_discount:
                flash(msg_discount or ("Voucher tidak valid." if voucher_code else "Kode promo tidak valid."), "error")
                return redirect(url_for("topup", game=game))
            if voucher_code and discount_source != "voucher":
                flash("Voucher yang dipilih sudah tidak valid.", "error")
                return redirect(url_for("topup", game=game))
            price_amount_final = _apply_percent_discount(
                price_amount_original,
                int(discount_percent or 0),
                max_discount_amount=_get_checkout_discount_cap(discount_source),
            )

        # Optional: sanity check dari client (tidak wajib, tapi membantu deteksi mismatch)
        if discount_code and client_final_amount and client_final_amount != price_amount_final:
            # tetap pakai hasil server
            pass

        # Admin: saldo dianggap ∞ (tidak dibatasi)
        if not u.get("is_admin"):
            cur_balance = get_user_saldo(username)
            if cur_balance < price_amount_final:
                flash("❌ Saldo tidak mencukupi, silakan deposit melalui situs web", "error")
                return redirect(url_for("deposit", nominal=price_amount_final))

        display_price_text = f"Rp {_format_rupiah(price_amount_final)}"
        new_order = create_order(
            u["id"],
            str(order_payload.get("nominal") or "").strip(),
            display_price_text,
            account_id,
            account_name,
            charged_amount=price_amount_final,
            service_name=str(topup_game.get("name") or order_payload.get("service_name") or "Top Up"),
        )
        # Deduct setelah order berhasil dibuat (kecuali admin)
        if not u.get("is_admin"):
            ok, _new_balance = deduct_user_saldo(username, price_amount_final)
            if not ok:
                delete_order(int(new_order["id"]))
                flash("❌ Saldo tidak mencukupi, silakan deposit melalui situs web", "error")
                return redirect(url_for("deposit", nominal=price_amount_final))
        if discount_code:
            okc, msgc = consume_checkout_discount(discount_code, username, int(u["id"]), discount_source)
            if not okc:
                if not u.get("is_admin") and price_amount_final > 0:
                    ensure_user_saldo(username)
                    add_user_saldo(username, price_amount_final)
                delete_order(int(new_order["id"]))
                flash(msgc or ("Voucher gagal dipakai. Coba lagi." if voucher_code else "Promo gagal dipakai. Coba lagi."), "error")
                return redirect(url_for("topup", game=game))
        try:
            send_new_order_telegram_notifications_async(app, new_order, u)
        except Exception:
            app.logger.exception("Terjadi error saat mengirim notifikasi Telegram order baru.")
        flash("Pesanan terkirim. Tunggu admin konfirmasi.", "success")
        return redirect(url_for("orders"))

    @app.post("/premium/pesan")
    def submit_premium_order():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        product_code = (request.form.get("product_code") or "").strip()
        promo_code = (request.form.get("promo_code") or "").strip().upper()
        voucher_code = (request.form.get("voucher_code") or "").strip().upper()
        client_final_amount = _parse_rupiah_any(request.form.get("final_price_amount") or "")

        product = get_premium_product(product_code)
        if not product:
            flash("Pilih produk premium dulu.", "error")
            return redirect(url_for("premium"))
        if not product.get("available"):
            flash("Produk premium ini sedang habis.", "error")
            return redirect(url_for("premium"))

        username = u.get("username") or ""
        ensure_user_saldo(username)
        price_amount_original = int(product.get("price_amount") or 0)
        price_amount_final = price_amount_original

        discount_source = None
        discount_code = voucher_code or promo_code
        if discount_code:
            ok_discount, msg_discount, discount_percent, discount_source = resolve_checkout_discount(
                discount_code,
                username,
                int(u["id"]),
            )
            if not ok_discount:
                flash(msg_discount or ("Voucher tidak valid." if voucher_code else "Kode promo tidak valid."), "error")
                return redirect(url_for("premium"))
            if voucher_code and discount_source != "voucher":
                flash("Voucher yang dipilih sudah tidak valid.", "error")
                return redirect(url_for("premium"))
            price_amount_final = _apply_percent_discount(
                price_amount_original,
                int(discount_percent or 0),
                max_discount_amount=_get_checkout_discount_cap(discount_source),
            )

        if discount_code and client_final_amount and client_final_amount != price_amount_final:
            pass

        if not u.get("is_admin"):
            cur_balance = get_user_saldo(username)
            if cur_balance < price_amount_final:
                flash("❌ Saldo tidak mencukupi, silakan deposit melalui situs web", "error")
                return redirect(url_for("deposit", nominal=price_amount_final))

        stock_ok, _stock_left = claim_premium_stock(product_code)
        if not stock_ok:
            flash("Produk premium ini baru saja habis. Coba pilih produk lain.", "error")
            return redirect(url_for("premium"))

        display_price_text = f"Rp {_format_rupiah(price_amount_final)}"
        try:
            new_order = create_order(
                u["id"],
                product["name"],
                display_price_text,
                product.get("app_name") or "Premium",
                "",
                charged_amount=price_amount_final,
                service_name="Premium Account",
                premium_product_code=product_code,
            )
        except Exception:
            restore_premium_stock(product_code)
            raise
        if not u.get("is_admin"):
            ok, _new_balance = deduct_user_saldo(username, price_amount_final)
            if not ok:
                delete_order(int(new_order["id"]))
                restore_premium_stock(product_code)
                flash("❌ Saldo tidak mencukupi, silakan deposit melalui situs web", "error")
                return redirect(url_for("deposit", nominal=price_amount_final))
        if discount_code:
            okc, msgc = consume_checkout_discount(discount_code, username, int(u["id"]), discount_source)
            if not okc:
                if not u.get("is_admin") and price_amount_final > 0:
                    ensure_user_saldo(username)
                    add_user_saldo(username, price_amount_final)
                delete_order(int(new_order["id"]))
                restore_premium_stock(product_code)
                flash(msgc or ("Voucher gagal dipakai. Coba lagi." if voucher_code else "Promo gagal dipakai. Coba lagi."), "error")
                return redirect(url_for("premium"))
        try:
            send_new_order_telegram_notifications_async(app, new_order, u)
        except Exception:
            app.logger.exception("Terjadi error saat mengirim notifikasi Telegram order premium.")
        flash("Pembelian premium berhasil dibuat. Tunggu admin konfirmasi.", "success")
        return redirect(url_for("orders"))

    @app.post("/api/promo/check")
    def api_promo_check():
        guard = login_required()
        if guard:
            return jsonify({"valid": False, "pesan": "Wajib login dulu."}), 401
        u = current_user()
        username = u.get("username") or ""
        kode = ((request.json or {}).get("kode_promo") or "").strip().upper()
        if not kode:
            return jsonify({"valid": False, "pesan": "Masukkan kode promo / voucher."}), 400
        okv, msgv, percent, discount_source = resolve_checkout_discount(kode, username, int(u["id"]))
        return jsonify(
            {
                "valid": bool(okv),
                "pesan": "" if okv else (msgv or "Kode promo tidak valid."),
                "nilai_diskon": int(percent or 0),
                "discount_source": str(discount_source or ""),
                "max_discount_amount": _get_checkout_discount_cap(discount_source),
            }
        )

    @app.route("/deposit", methods=["GET", "POST"])
    def deposit():
        guard = login_required()
        if guard:
            return guard

        u = current_user()
        username = u.get("username") or ""
        ensure_user_saldo(username)

        nominal_value = (request.args.get("nominal") or "").strip()
        if request.method == "POST":
            nominal_value = (request.form.get("nominal") or "").strip()
            nominal_int = _parse_rupiah_any(nominal_value)
            if nominal_int < 1000:
                flash("Nominal minimal Rp 1.000", "error")
                return redirect(url_for("deposit"))

            dep = create_deposit_request(username=username, nominal=nominal_int, expires_in_seconds=600)
            return redirect(url_for("deposit_qris", deposit_id=int(dep["id"])))

        nominal_int = _parse_rupiah_any(nominal_value)
        return render_template(
            "deposit.html",
            nominal_value=str(nominal_int) if nominal_int else "",
        )

    @app.get("/deposit/qris/<int:deposit_id>")
    def deposit_qris(deposit_id: int):
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""

        dep, _idx = _get_deposit_by_id(deposit_id)
        if not dep or str(dep.get("username") or "").strip().lower() != username.strip().lower():
            flash("Deposit tidak ditemukan.", "error")
            return redirect(url_for("deposit"))

        if dep.get("status") in {"Dibatalkan", "Kadaluarsa", "Berhasil"}:
            flash(f"Status deposit: {dep.get('status')}", "error")
            return redirect(url_for("deposit"))

        if dep.get("status") == "Menunggu Konfirmasi":
            flash("Deposit sudah dikirim, menunggu konfirmasi admin.", "success")
            return redirect(url_for("deposit"))

        if _is_deposit_expired(dep):
            _update_deposit(deposit_id, {"status": "Kadaluarsa", "keterangan": "Waktu pembayaran habis"})
            flash("❌ Waktu pembayaran habis, permintaan dibatalkan", "error")
            return redirect(url_for("deposit"))

        exp_dt = _parse_dt_local(dep.get("expires_at") or "")
        remaining = int((exp_dt - datetime.now()).total_seconds()) if exp_dt else 0
        if remaining < 0:
            remaining = 0
        mm = remaining // 60
        ss = remaining % 60
        pricing = _deposit_price_breakdown(dep.get("nominal") or 0)
        return render_template(
            "deposit_qris.html",
            deposit=dep,
            nominal_text=pricing["nominal_text"],
            admin_fee_percent=int(dep.get("admin_fee_percent") or pricing["admin_fee_percent"]),
            admin_fee_text=_format_rupiah(int(dep.get("admin_fee") or pricing["admin_fee"])),
            total_transfer_text=_format_rupiah(int(dep.get("total_transfer") or pricing["total_transfer"])),
            qris_image_url=QRIS_IMAGE_URL,
            remaining_seconds=remaining,
            countdown_text=f"{mm:02d}:{ss:02d}",
        )

    @app.get("/deposit/qris/<int:deposit_id>/expire")
    def deposit_qris_expire(deposit_id: int):
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""
        dep, _idx = _get_deposit_by_id(deposit_id)
        if dep and str(dep.get("username") or "").strip().lower() == username.strip().lower():
            if dep.get("status") == "Menunggu Pembayaran":
                _update_deposit(deposit_id, {"status": "Kadaluarsa", "keterangan": "Waktu pembayaran habis"})
        flash("❌ Waktu pembayaran habis, permintaan dibatalkan", "error")
        return redirect(url_for("deposit"))

    @app.post("/deposit/qris/<int:deposit_id>/paid")
    def deposit_qris_paid(deposit_id: int):
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""
        dep, _idx = _get_deposit_by_id(deposit_id)
        if not dep or str(dep.get("username") or "").strip().lower() != username.strip().lower():
            flash("Deposit tidak ditemukan.", "error")
            return redirect(url_for("deposit"))

        if dep.get("status") != "Menunggu Pembayaran":
            flash(f"Status deposit: {dep.get('status')}", "error")
            return redirect(url_for("deposit"))

        if _is_deposit_expired(dep):
            _update_deposit(deposit_id, {"status": "Kadaluarsa", "keterangan": "Waktu pembayaran habis"})
            flash("❌ Waktu pembayaran habis, permintaan dibatalkan", "error")
            return redirect(url_for("deposit"))

        updated = _update_deposit(deposit_id, {"status": "Menunggu Konfirmasi"})
        try:
            send_deposit_telegram_notifications_async(app, updated)
        except Exception:
            app.logger.exception("Terjadi error saat mengirim notifikasi Telegram deposit.")

        flash("Permintaan deposit diterima, menunggu konfirmasi admin.", "success")
        return redirect(url_for("deposit"))

    @app.post("/deposit/qris/<int:deposit_id>/cancel")
    def deposit_qris_cancel(deposit_id: int):
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        username = u.get("username") or ""
        dep, _idx = _get_deposit_by_id(deposit_id)
        if dep and str(dep.get("username") or "").strip().lower() == username.strip().lower():
            if dep.get("status") == "Menunggu Pembayaran":
                _update_deposit(deposit_id, {"status": "Dibatalkan", "keterangan": "Dibatalkan oleh pengguna"})
        flash("ℹ️ Pembayaran dibatalkan", "success")
        return redirect(url_for("deposit"))

    @app.get("/riwayat")
    def orders():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        rows = list_user_orders(u["id"])
        return render_template("orders.html", orders=rows, wa_links=WA_LINKS)

    @app.route("/profil", methods=["GET", "POST"])
    def profile():
        guard = login_required()
        if guard:
            return guard
        u = current_user()
        ensure_user_saldo(u.get("username") or "")

        if request.method == "POST":
            display_name = (request.form.get("display_name") or "").strip()
            email = (request.form.get("email") or "").strip()
            photo = request.files.get("photo")

            photo_filename = None
            if photo and photo.filename:
                filename = secure_filename(photo.filename)
                ext = Path(filename).suffix.lower()
                if ext not in [".png", ".jpg", ".jpeg", ".webp"]:
                    flash("Format foto harus PNG/JPG/JPEG/WEBP.", "error")
                    return redirect(url_for("profile"))
                photo_filename = f"user_{u['id']}_{int(time.time())}{ext}"
                (UPLOAD_DIR / photo_filename).write_bytes(photo.read())

            update_user_profile(
                u["id"],
                display_name=display_name or u["display_name"],
                email=email or u["email"],
                new_password=None,
                photo_filename=photo_filename,
            )
            flash("Profil berhasil diperbarui.", "success")
            return redirect(url_for("profile"))

        u = current_user()
        reset_text = quote(f"bang saya mau reset sandi {u.get('username') or ''} tolong dibantu")
        reset_admin_contacts = []
        for admin in ADMIN_CONTACTS:
            admin_item = dict(admin)
            admin_item["reset_link"] = f"{admin_item.get('link')}?text={reset_text}"
            reset_admin_contacts.append(admin_item)
        return render_template(
            "profile.html",
            user=u,
            saldo_text="∞" if u.get("is_admin") else _format_rupiah(get_user_saldo(u.get("username") or "")),
            reset_admin_contacts=reset_admin_contacts,
        )

    @app.get("/admin")
    def admin_panel():
        guard = admin_required()
        if guard:
            return guard
        rows = list_all_orders()
        accounts = list_registered_accounts()
        deposits = list_deposits(status="Menunggu Konfirmasi")
        promos = list_promo_codes()
        redeem_codes = list_redeem_codes()
        profit_recap = get_profit_recap()
        return render_template("admin_panel.html", orders=rows, accounts=accounts, deposits=deposits, promos=promos, redeem_codes=redeem_codes, profit_recap=profit_recap)

    @app.post("/admin/profit")
    def admin_profit_adjustment():
        guard = admin_required()
        if guard:
            return guard
        kind = _normalize_profit_adjustment_kind(request.form.get("kind"))
        amount = _parse_rupiah_any(request.form.get("amount") or "")
        note = (request.form.get("note") or "").strip()
        if amount <= 0:
            flash("Nominal penyesuaian profit harus lebih dari 0.", "error")
            return redirect(url_for("admin_panel"))
        entry = add_profit_adjustment(amount, note, kind=kind)
        suffix = f" Catatan: {entry['note']}" if entry.get("note") else ""
        verb = "ditambah" if kind == "add" else "dikurangi"
        flash(f"✅ Profit berhasil {verb} Rp {entry['amount_text']}.{suffix}", "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/background")
    def admin_background():
        guard = admin_required()
        if guard:
            return guard

        if request.form.get("reset_background") == "1":
            set_setting("background_filename", None)
            set_setting("background_kind", None)
            flash("Background website berhasil direset ke default.", "success")
            return redirect(url_for("admin_panel"))

        media = request.files.get("background_media")
        if not media or not media.filename:
            flash("Pilih file background dulu.", "error")
            return redirect(url_for("admin_panel"))

        filename = secure_filename(media.filename)
        ext = Path(filename).suffix.lower()
        image_exts = {".png", ".jpg", ".jpeg", ".webp"}
        video_exts = {".mp4", ".webm", ".ogv"}
        if ext not in image_exts | video_exts:
            flash("Format background harus JPG/PNG/WEBP/MP4/WEBM/OGV.", "error")
            return redirect(url_for("admin_panel"))

        saved_name = f"bg_{int(time.time())}{ext}"
        (UPLOAD_DIR / saved_name).write_bytes(media.read())
        set_setting("background_filename", saved_name)
        set_setting("background_kind", "video" if ext in video_exts else "image")
        flash("Background website berhasil diperbarui.", "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/promo/create")
    def admin_create_promo():
        guard = admin_required()
        if guard:
            return guard
        code = (request.form.get("code") or "").strip().upper()
        percent = _parse_rupiah_any(request.form.get("percent") or "")
        quota = _parse_rupiah_any(request.form.get("quota") or "")
        exp = (request.form.get("expires_on") or "").strip()

        ok, res = create_local_promo(code, percent, quota, exp)
        if not ok:
            flash(res, "error")
            return redirect(url_for("admin_panel"))

        msg = "\n".join(
            [
                f"✅ Kode promo {res} berhasil dibuat!",
                f"💰 Diskon: {int(percent or 0)}%",
                f"📊 Kuota: {int(quota or 0)}",
                f"🗓️ Exp: {_format_date_id(_parse_date_any(exp) or exp)}",
            ]
        )
        flash(msg, "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/promo/<code>/delete")
    def admin_delete_promo(code: str):
        guard = admin_required()
        if guard:
            return guard
        ok, res = delete_local_promo(code)
        if not ok:
            flash(res, "error")
            return redirect(url_for("admin_panel"))
        flash(f"🗑️ Kode promo {res} berhasil dihapus.", "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/redeem-code/create")
    def admin_create_redeem_code():
        guard = admin_required()
        if guard:
            return guard
        voucher_type = (request.form.get("voucher_type") or "balance").strip().lower()
        code_value = (request.form.get("code") or "").strip().upper()
        raw_value = request.form.get("value") or ""
        reward_value = _parse_discount_percent(raw_value) if voucher_type == "discount" else _parse_rupiah_any(raw_value)
        quota = _parse_rupiah_any(request.form.get("quota") or "")
        reward_name = (request.form.get("reward_name") or "").strip()
        expires_on = (request.form.get("expires_on") or "").strip()
        ok, res = create_redeem_code(code_value, voucher_type, reward_value, quota, expires_on, reward_name=reward_name)
        if not ok:
            flash(res, "error")
            return redirect(url_for("admin_panel"))
        created = get_redeem_code(res) or {}
        flash(
            f"✅ Kode redeem {res} berhasil dibuat! Hadiah: {created.get('reward_name') or _build_reward_name(voucher_type, reward_value, reward_name)}",
            "success",
        )
        return redirect(url_for("admin_panel"))

    @app.post("/admin/redeem-code/<code>/delete")
    def admin_delete_redeem_code(code: str):
        guard = admin_required()
        if guard:
            return guard
        ok, res = delete_redeem_code(code)
        if not ok:
            flash(res, "error")
            return redirect(url_for("admin_panel"))
        flash(f"🗑️ Kode redeem {res} berhasil dihapus.", "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/user/<username>/saldo")
    def admin_update_user_saldo(username: str):
        guard = admin_required()
        if guard:
            return guard

        action = (request.form.get("action") or "").strip().lower()
        amount = _parse_rupiah_any(request.form.get("amount") or "")
        user = get_user_by_username(username)

        if not user or user.get("is_admin"):
            flash("User tidak ditemukan.", "error")
            return redirect(url_for("admin_panel"))

        if amount <= 0:
            flash("Nominal saldo harus lebih dari 0.", "error")
            return redirect(url_for("admin_panel"))

        ensure_user_saldo(username)
        display_name = user.get("display_name") or user.get("username") or username

        if action == "add":
            new_balance = add_user_saldo(username, amount)
            flash(
                f"✅ Saldo {display_name} berhasil ditambah Rp {_format_rupiah(amount)}. Saldo sekarang Rp {_format_rupiah(new_balance)}",
                "success",
            )
            return redirect(url_for("admin_panel"))

        if action == "deduct":
            ok, new_balance = deduct_user_saldo(username, amount)
            if not ok:
                flash(
                    f"Saldo {display_name} tidak cukup. Saldo saat ini Rp {_format_rupiah(new_balance)}",
                    "error",
                )
                return redirect(url_for("admin_panel"))
            flash(
                f"✅ Saldo {display_name} berhasil dikurangi Rp {_format_rupiah(amount)}. Saldo sekarang Rp {_format_rupiah(new_balance)}",
                "success",
            )
            return redirect(url_for("admin_panel"))

        flash("Aksi saldo tidak valid.", "error")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/user/<username>/reset-password")
    def admin_reset_user_password_route(username: str):
        guard = admin_required()
        if guard:
            return guard
        user = get_user_by_username(username)
        if not user or user.get("is_admin"):
            flash("User tidak ditemukan.", "error")
            return redirect(url_for("admin_panel"))
        new_password = (request.form.get("new_password") or "").strip()
        ok, msg = admin_reset_user_password(username, new_password)
        if not ok:
            flash(msg, "error")
            return redirect(url_for("admin_panel"))
        flash(f"✅ Password user @{username} berhasil direset.", "success")
        return redirect(url_for("admin_panel"))

    @app.post("/admin/user/<username>/ban")
    def admin_toggle_user_ban(username: str):
        guard = admin_required()
        if guard:
            return guard
        action = (request.form.get("action") or "").strip().lower()
        user = get_user_by_username(username)
        if not user or user.get("is_admin"):
            flash("User tidak ditemukan.", "error")
            return redirect(url_for("admin_panel"))
        if action == "ban":
            ok, msg = set_user_ban_status(username, True)
            if not ok:
                flash(msg, "error")
                return redirect(url_for("admin_panel"))
            flash(f"User @{username} berhasil diban.", "success")
            return redirect(url_for("admin_panel"))
        if action == "unban":
            ok, msg = set_user_ban_status(username, False)
            if not ok:
                flash(msg, "error")
                return redirect(url_for("admin_panel"))
            flash(f"User @{username} berhasil di-unban.", "success")
            return redirect(url_for("admin_panel"))
        flash("Aksi ban tidak valid.", "error")
        return redirect(url_for("admin_panel"))

    # -------------------- APIs (real-time polling) --------------------
    @app.get("/api/statuses")
    def api_statuses():
        return jsonify([{"value": k, "label": v} for k, v in STATUSES])

    @app.get("/api/user/orders")
    def api_user_orders():
        guard = login_required()
        if guard:
            return jsonify([]), 401
        u = current_user()
        rows = list_user_orders(u["id"])
        return jsonify([serialize_order(r) for r in rows])

    @app.get("/api/user/saldo")
    def api_user_saldo():
        guard = login_required()
        if guard:
            return jsonify({"ok": False}), 401
        u = current_user()
        username = u.get("username") or ""
        if u.get("is_admin"):
            return jsonify({"ok": True, "saldo": ADMIN_DEFAULT_SALDO, "saldo_text": "∞", "spin_tokens": ADMIN_FIXED_SPIN_TOKENS})
        ensure_user_saldo(username)
        saldo = get_user_saldo(username)
        return jsonify({"ok": True, "saldo": saldo, "saldo_text": _format_rupiah(saldo), "spin_tokens": get_user_spin_tokens(username)})

    @app.post("/api/user/order/<int:order_id>/mark-wa-sent")
    def api_mark_wa_sent(order_id: int):
        guard = login_required()
        if guard:
            return jsonify({"ok": False}), 401
        u = current_user()
        order = get_order(order_id)
        if not order or order["user_id"] != u["id"]:
            return jsonify({"ok": False}), 404
        mark_order_wa_sent(order_id)
        return jsonify({"ok": True})

    @app.post("/api/user/order/<int:order_id>/confirm-done")
    def api_user_confirm_done(order_id: int):
        guard = login_required()
        if guard:
            return jsonify({"ok": False}), 401
        u = current_user()
        order = get_order(order_id)
        if not order or order["user_id"] != u["id"]:
            return jsonify({"ok": False}), 404
        if order["status"] not in {"done_wait", "done"}:
            return jsonify({"ok": False, "error": "Belum bisa dikonfirmasi"}), 400
        if not user_confirm_order_done(order_id):
            return jsonify({"ok": False, "error": "Pesanan gagal dikonfirmasi"}), 400
        return jsonify({"ok": True})

    @app.get("/api/admin/orders")
    def api_admin_orders():
        guard = admin_required()
        if guard:
            return jsonify([]), 401
        rows = list_all_orders()
        return jsonify([serialize_order(r) for r in rows])

    @app.get("/api/admin/deposits")
    def api_admin_deposits():
        guard = admin_required()
        if guard:
            return jsonify([]), 401
        status = (request.args.get("status") or "Menunggu Konfirmasi").strip()
        if status.lower() == "all":
            deps = list_deposits(status=None)
        else:
            deps = list_deposits(status=status)
        return jsonify([serialize_deposit(d) for d in deps])

    @app.post("/api/admin/deposit/<int:deposit_id>/confirm")
    def api_admin_confirm_deposit(deposit_id: int):
        guard = admin_required()
        if guard:
            return jsonify({"ok": False}), 401

        dep, _idx = _get_deposit_by_id(deposit_id)
        if not dep:
            return jsonify({"ok": False, "error": "Deposit tidak ditemukan"}), 404
        if str(dep.get("status") or "") != "Menunggu Konfirmasi":
            return jsonify({"ok": False, "error": f"Status deposit: {dep.get('status')}"}), 400

        username = str(dep.get("username") or "").strip()
        nominal = int(dep.get("nominal") or 0)
        if not username or nominal <= 0:
            return jsonify({"ok": False, "error": "Data deposit tidak valid"}), 400

        user = get_user_by_username(username)
        if not user:
            return jsonify({"ok": False, "error": "User deposit tidak ditemukan"}), 400

        ensure_user_saldo(username)
        new_balance = add_user_saldo(username, nominal)
        earned_tokens = calculate_spin_tokens(nominal)
        new_tokens = add_user_spin_tokens(username, earned_tokens) if earned_tokens > 0 else get_user_spin_tokens(username)
        updated = _update_deposit(
            deposit_id,
            {
                "status": "Berhasil",
                "keterangan": "Dikonfirmasi admin (web)",
                "resolved_at": datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
            },
        )

        # Optional: notify user via Telegram jika user sudah connect chat_id
        try:
            user_chat_id = get_user_telegram_chat_id(username)
            if user_chat_id:
                _send_telegram_message(
                    app,
                    user_chat_id,
                    f"✅ Deposit berhasil! Saldo Anda bertambah Rp{_format_rupiah(nominal)}\nSaldo sekarang: Rp{_format_rupiah(new_balance)}\n🎟️ {SPIN_TOKEN_NAME}: +{earned_tokens} (total {new_tokens})",
                )
        except Exception:
            app.logger.exception("Gagal kirim notifikasi Telegram ke user (deposit confirm).")

        return jsonify(
            {
                "ok": True,
                "deposit": serialize_deposit(updated or dep),
                "new_balance": new_balance,
            }
        )

    @app.post("/api/admin/deposit/<int:deposit_id>/reject")
    def api_admin_reject_deposit(deposit_id: int):
        guard = admin_required()
        if guard:
            return jsonify({"ok": False}), 401

        dep, _idx = _get_deposit_by_id(deposit_id)
        if not dep:
            return jsonify({"ok": False, "error": "Deposit tidak ditemukan"}), 404

        reason = str((request.json or {}).get("reason") or "Dibatalkan admin").strip()
        updated = _update_deposit(
            deposit_id,
            {
                "status": "Dibatalkan",
                "keterangan": reason,
                "resolved_at": datetime.now().strftime("%d-%m-%Y %H:%M:%S"),
            },
        )

        # Optional: notify user via Telegram jika user sudah connect chat_id
        try:
            username = str(dep.get("username") or "").strip()
            user_chat_id = get_user_telegram_chat_id(username) if username else None
            if user_chat_id:
                _send_telegram_message(app, user_chat_id, f"❌ Deposit dibatalkan.\nAlasan: {reason}")
        except Exception:
            app.logger.exception("Gagal kirim notifikasi Telegram ke user (deposit reject).")

        return jsonify({"ok": True, "deposit": serialize_deposit(updated or dep)})

    @app.post("/api/admin/order/<int:order_id>/status")
    def api_admin_set_status(order_id: int):
        guard = admin_required()
        if guard:
            return jsonify({"ok": False}), 401
        status = (request.json or {}).get("status")
        if status not in dict(STATUSES):
            return jsonify({"ok": False, "error": "Status tidak valid"}), 400
        ok = update_order_status(order_id, status)
        if not ok:
            return jsonify({"ok": False, "error": "Order tidak ditemukan"}), 404
        return jsonify({"ok": True})

    @app.post("/api/admin/order/<int:order_id>/account-data")
    def api_admin_set_account_data(order_id: int):
        guard = admin_required()
        if guard:
            return jsonify({"ok": False}), 401
        order = get_order(order_id)
        if not order:
            return jsonify({"ok": False, "error": "Order tidak ditemukan"}), 404
        if str(order.get("game") or "") != "Premium Account":
            return jsonify({"ok": False, "error": "Data akun khusus pesanan premium"}), 400
        account_data = str((request.json or {}).get("account_data") or "").strip()
        if not account_data:
            return jsonify({"ok": False, "error": "Data akun wajib diisi"}), 400
        updated = update_order_account_data(order_id, account_data)
        return jsonify({"ok": True, "order": serialize_order(updated or order)})

    @app.post("/api/admin/order/<int:order_id>/delete")
    def api_admin_delete(order_id: int):
        guard = admin_required()
        if guard:
            return jsonify({"ok": False}), 401
        delete_order(order_id)
        return jsonify({"ok": True})

    # Mulai listener bot Telegram (admin command /konfirmasi & /batalkan)
    if TELEGRAM_POLLING_ENABLED:
        try:
            start_telegram_bot_polling(app)
        except Exception:
            app.logger.exception("Gagal memulai Telegram bot polling.")

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
