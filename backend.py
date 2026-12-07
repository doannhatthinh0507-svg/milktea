"""Backend cho Atelier Tea POS: SQLite, Argon2, RBAC, Tinh tien, Hoa don PDF & Bao cao Excel."""
from datetime import datetime
from io import BytesIO
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import sqlite3
from zoneinfo import ZoneInfo

try:
    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerifyMismatchError
    _ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
except ImportError:
    _ph = None
import pandas as pd
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("MILKTEA_DB_PATH", BASE_DIR / "milktea.db"))
ASSETS_DIR = BASE_DIR / "assets"
PRODUCTS_DIR = ASSETS_DIR / "products"
RECEIPTS_DIR = BASE_DIR / "receipts"
BACKUP_DIR = BASE_DIR / "backups"

LOGO_IMG = ASSETS_DIR / "logo.png"
BANNER_IMG = ASSETS_DIR / "banner_brown_sugar.png"
LOGIN_HERO_IMG = ASSETS_DIR / "login_hero.png"
DEFAULT_IMG = ASSETS_DIR / "default_product.png"

TIMEZONE = "Asia/Ho_Chi_Minh"
STORE_NAME = "Atelier Tea — Milk Tea & More"
STORE_ADDRESS = "123 Nguyễn Huệ, Quận 1, TP. Hồ Chí Minh"
STORE_PHONE = "0901 234 567"

SUGAR_LEVELS = ["0%", "30%", "50%", "70%", "100%"]
ICE_LEVELS = ["Không đá", "Ít đá", "Bình thường"]
ORDER_TYPES = {"dine_in": "Tại quầy", "takeaway": "Mang đi", "delivery": "Giao hàng"}
PAYMENT_METHODS = {"cash": "Tiền mặt", "bank_transfer": "Chuyển khoản", "card": "Thẻ"}
ORDER_STATUS_LABELS = {"paid": "Đã thanh toán", "refunded": "Đã hoàn tiền", "cancelled": "Đã hủy"}
ROLE_LABELS = {"admin": "Quản trị viên", "staff": "Nhân viên"}

PAGE_PERMISSIONS = {
    "pos": {"admin", "staff"},
    "orders": {"admin", "staff"},
    "revenue": {"admin"},
    "products": {"admin"},
    "inventory": {"admin", "staff"},
    "employees": {"admin"},
}
PAGE_LABELS = {
    "pos": "Bán hàng",
    "orders": "Hóa đơn",
    "revenue": "Doanh thu",
    "products": "Sản phẩm",
    "inventory": "Tồn kho",
    "employees": "Nhân viên",
}
TOPBAR_PAGES = ["pos", "orders", "revenue", "products"]

_FONTS_READY = False


class PermissionErrorDenied(PermissionError):
    pass


def now_iso() -> str:
    return datetime.now(ZoneInfo(TIMEZONE)).isoformat(timespec="seconds")


def money(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + "đ"


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def _find_font_pair() -> tuple[str | None, str | None]:
    candidates = [
        (BASE_DIR / "DejaVuSans.ttf", BASE_DIR / "DejaVuSans-Bold.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
    ]
    for reg, bold in candidates:
        if reg.exists() and bold.exists():
            return str(reg), str(bold)
    return None, None


def ensure_assets() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    if LOGO_IMG.exists() and BANNER_IMG.exists() and LOGIN_HERO_IMG.exists() and (PRODUCTS_DIR / "ts01.png").exists():
        return

    reg_f, bold_f = _find_font_pair()
    f_h1 = ImageFont.truetype(bold_f, 32) if bold_f else ImageFont.load_default()
    f_sub = ImageFont.truetype(reg_f, 17) if reg_f else ImageFont.load_default()
    f_bold = ImageFont.truetype(bold_f, 24) if bold_f else ImageFont.load_default()

    if not LOGIN_HERO_IMG.exists():
        lh = Image.new("RGB", (620, 760), (15, 30, 54))
        ld = ImageDraw.Draw(lh)
        for y in range(760):
            t = y / 760
            r = int(15 + 32 * t)
            g = int(30 + 24 * t)
            bl = int(54 - 16 * t)
            ld.line([(0, y), (620, y)], fill=(r, g, bl))
        ld.ellipse((90, 220, 530, 660), fill=(52, 38, 28))
        ld.ellipse((140, 270, 480, 610), fill=(78, 56, 38))
        ld.polygon([(345, 210), (364, 210), (344, 300), (326, 300)], fill=(35, 25, 20))
        ld.polygon([(220, 295), (400, 295), (370, 580), (250, 580)], fill=(235, 210, 178), outline=(212, 175, 106), width=4)
        ld.polygon([(224, 299), (396, 299), (388, 365), (232, 365)], fill=(249, 242, 232))
        for sx in [255, 292, 330, 365]:
            ld.line([(sx, 360), (sx + 6, 540)], fill=(120, 62, 28), width=6)
        for px, py in [(268, 554), (294, 562), (320, 555), (346, 560), (282, 536), (310, 538), (336, 535)]:
            ld.ellipse((px - 10, py - 10, px + 10, py + 10), fill=(32, 20, 14))
        ld.text((195, 78), "Atelier Tea", fill=(230, 201, 140), font=f_h1)
        ld.text((225, 122), "MILK TEA & MORE", fill=(217, 185, 155), font=f_sub)
        ld.text((178, 172), "A little luxury in every cup.", fill=(240, 234, 224), font=f_sub)
        ld.text((255, 435), "Atelier Tea", fill=(70, 45, 30), font=f_sub)
        lh.save(LOGIN_HERO_IMG, "PNG", optimize=True)

    if not LOGO_IMG.exists():
        logo = Image.new("RGBA", (240, 240), (15, 30, 54, 0))
        ld = ImageDraw.Draw(logo)
        ld.rounded_rectangle([12, 12, 228, 228], radius=48, fill=(15, 30, 54, 255), outline=(212, 175, 106, 255), width=4)
        ld.ellipse((95, 58, 125, 118), fill=(212, 175, 106, 255))
        ld.ellipse((118, 68, 148, 124), fill=(230, 201, 140, 255))
        ld.line([(120, 110), (120, 175)], fill=(212, 175, 106, 255), width=6)
        logo.save(LOGO_IMG, "PNG")

    if not BANNER_IMG.exists():
        b = Image.new("RGB", (1100, 250), (26, 20, 16))
        bd = ImageDraw.Draw(b)
        bd.ellipse((560, -40, 960, 310), fill=(68, 48, 32))
        bd.polygon([(745, 0), (762, 0), (752, 55), (735, 55)], fill=(35, 25, 20))
        bd.polygon([(685, 50), (835, 50), (812, 232), (708, 232)], fill=(232, 208, 178), outline=(197, 155, 86), width=3)
        bd.polygon([(688, 53), (832, 53), (826, 102), (694, 102)], fill=(248, 240, 228))
        for px, py in [(724, 212), (744, 217), (764, 213), (784, 216), (798, 210)]:
            bd.ellipse((px - 8, py - 8, px + 8, py + 8), fill=(32, 20, 14))
        bd.text((52, 48), "BROWN SUGAR", fill=(230, 201, 140), font=f_h1)
        bd.text((52, 90), "MILK TEA", fill=(230, 201, 140), font=f_h1)
        bd.text((52, 146), "Hương vị kinh điển, đậm đà và cuốn hút.", fill=(240, 234, 224), font=f_sub)
        b.save(BANNER_IMG, "PNG", optimize=True)

    def _draw_cup(path: Path, bg, cup, top, pearls, label: str):
        if path.exists():
            return
        img = Image.new("RGB", (600, 600), bg)
        d = ImageDraw.Draw(img)
        d.ellipse((90, 60, 510, 480), fill=tuple(max(0, c - 12) for c in bg))
        d.polygon([(330, 85), (350, 85), (320, 210), (300, 210)], fill=(118, 83, 65))
        d.polygon([(195, 190), (405, 190), (375, 440), (225, 440)], fill=cup, outline=(118, 83, 65), width=4)
        if top:
            d.polygon([(198, 192), (402, 192), (396, 250), (204, 250)], fill=top)
        d.rounded_rectangle([185, 172, 415, 196], radius=10, fill=(255, 255, 255), outline=(118, 83, 65), width=3)
        if pearls:
            for px, py in [(248, 408), (275, 415), (302, 405), (330, 414), (354, 406)]:
                d.ellipse((px - 11, py - 11, px + 11, py + 11), fill=pearls)
        bbox = d.textbbox((0, 0), label, font=f_bold)
        d.text(((600 - (bbox[2] - bbox[0])) / 2, 480), label, fill=(32, 33, 36), font=f_bold)
        img.save(path, "PNG", optimize=True)

    specs = [
        ("ts01.png", (247, 241, 234), (217, 185, 155), (245, 232, 215), (58, 38, 28), "TRÀ SỮA ĐƯỜNG ĐEN"),
        ("ts02.png", (236, 244, 234), (132, 181, 114), (245, 248, 242), (62, 42, 32), "MATCHA LATTE"),
        ("ts03.png", (248, 236, 240), (235, 175, 192), (252, 236, 242), (245, 245, 245), "TRÀ SỮA DÂU"),
        ("ts04.png", (246, 239, 230), (196, 146, 102), (245, 232, 216), (58, 38, 28), "TRÀ SỮA Ô LONG"),
        ("tt01.png", (252, 241, 232), (238, 178, 65), (254, 215, 120), None, "TRÀ XOÀI NHIỆT ĐỚI"),
        ("tt02.png", (252, 238, 242), (240, 178, 192), (255, 235, 240), (250, 250, 250), "TRÀ VẢI HOA NHÀI"),
        ("tt03.png", (252, 247, 228), (238, 194, 58), (254, 226, 120), (65, 45, 20), "TRÀ CHANH DÂY"),
        ("dx01.png", (238, 236, 235), (136, 98, 78), (250, 248, 246), (40, 38, 38), "SOCOLA ĐÁ XAY"),
        ("tn01.png", (246, 236, 230), (168, 86, 46), (210, 128, 78), None, "CÀ PHÊ SỮA ĐÁ"),
        ("tn02.png", (244, 244, 232), (206, 186, 98), (234, 220, 150), None, "HỒNG TRÀ SỮA"),
        ("mc01.png", (247, 240, 232), (176, 102, 62), (255, 252, 245), None, "SET KEM CHEESE"),
        ("sk01.png", (246, 242, 236), (250, 248, 244), (215, 180, 145), (52, 32, 22), "BẠC XỈU KEM MUỐI"),
    ]
    for fn, bg, cup, top, pr, lbl in specs:
        _draw_cup(PRODUCTS_DIR / fn, bg, cup, top, pr, lbl)
    _draw_cup(DEFAULT_IMG, (245, 246, 248), (217, 185, 155), (242, 232, 220), (75, 50, 38), "ATELIER TEA")


def init_db_and_seed(db_path: Path | None = None) -> None:
    ensure_assets()
    schema = """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'staff')),
        can_discount INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        sort_order INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sku TEXT NOT NULL UNIQUE,
        category_id INTEGER NOT NULL,
        name TEXT NOT NULL UNIQUE,
        description TEXT NOT NULL DEFAULT '',
        base_price INTEGER NOT NULL CHECK (base_price >= 0),
        cost_price INTEGER NOT NULL DEFAULT 0 CHECK (cost_price >= 0),
        image_path TEXT NOT NULL DEFAULT '',
        badge TEXT NOT NULL DEFAULT '',
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE RESTRICT
    );
    CREATE TABLE IF NOT EXISTS sizes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        extra_price INTEGER NOT NULL DEFAULT 0,
        sort_order INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS toppings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        price INTEGER NOT NULL CHECK (price >= 0),
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_code TEXT NOT NULL UNIQUE,
        idempotency_key TEXT NOT NULL UNIQUE,
        user_id INTEGER,
        cashier_name_snapshot TEXT NOT NULL,
        order_type TEXT NOT NULL DEFAULT 'dine_in',
        subtotal INTEGER NOT NULL,
        discount_amount INTEGER NOT NULL DEFAULT 0,
        promo_code TEXT NOT NULL DEFAULT '',
        surcharge_amount INTEGER NOT NULL DEFAULT 0,
        total INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'paid' CHECK (status IN ('paid', 'refunded', 'cancelled')),
        refund_reason TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        product_id INTEGER,
        product_name_snapshot TEXT NOT NULL,
        size_code TEXT NOT NULL,
        sugar_level TEXT NOT NULL DEFAULT '100%',
        ice_level TEXT NOT NULL DEFAULT 'Bình thường',
        base_price_snapshot INTEGER NOT NULL,
        cost_price_snapshot INTEGER NOT NULL DEFAULT 0,
        size_extra_snapshot INTEGER NOT NULL DEFAULT 0,
        topping_total_snapshot INTEGER NOT NULL DEFAULT 0,
        unit_price INTEGER NOT NULL,
        qty INTEGER NOT NULL,
        line_total INTEGER NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS order_item_toppings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_item_id INTEGER NOT NULL,
        topping_id INTEGER,
        topping_name_snapshot TEXT NOT NULL,
        topping_price_snapshot INTEGER NOT NULL,
        FOREIGN KEY (order_item_id) REFERENCES order_items(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        method TEXT NOT NULL CHECK (method IN ('cash', 'bank_transfer', 'card')),
        amount_due INTEGER NOT NULL,
        amount_tendered INTEGER NOT NULL DEFAULT 0,
        change_amount INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'completed',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS promo_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT NOT NULL UNIQUE,
        discount_type TEXT NOT NULL CHECK (discount_type IN ('percent', 'amount')),
        discount_value INTEGER NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS inventory_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sku TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL UNIQUE,
        unit TEXT NOT NULL,
        quantity REAL NOT NULL DEFAULT 0,
        min_quantity REAL NOT NULL DEFAULT 5,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT NOT NULL DEFAULT '',
        action TEXT NOT NULL,
        entity_type TEXT NOT NULL DEFAULT '',
        entity_id TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    );
    """
    ts = now_iso()
    with get_conn(db_path) as conn:
        conn.executescript(schema)
        if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO categories (name, sort_order, active, created_at, updated_at) VALUES (?, ?, 1, ?, ?)",
                [(n, i + 1, ts, ts) for i, n in enumerate(["Trà sữa", "Trà trái cây", "Matcha", "Cà phê", "Đá xay", "Topping"])],
            )
        if conn.execute("SELECT COUNT(*) FROM sizes").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO sizes (code, name, extra_price, sort_order, active, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
                [("S", "Nhỏ (S)", 0, 1, ts, ts), ("M", "Vừa (M)", 5000, 2, ts, ts), ("L", "Lớn (L)", 12000, 3, ts, ts)],
            )
        if conn.execute("SELECT COUNT(*) FROM toppings").fetchone()[0] == 0:
            tops = [("Trân châu đen", 5000), ("Trân châu trắng", 7000), ("Pudding", 7000), ("Thạch trái cây", 5000), ("Kem cheese", 10000), ("Thạch phô mai", 8000)]
            conn.executemany("INSERT INTO toppings (name, price, active, created_at, updated_at) VALUES (?, ?, 1, ?, ?)", [(n, p, ts, ts) for n, p in tops])
        if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            cm = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM categories").fetchall()}
            prods = [
                ("TS01", "Trà sữa", "Trà sữa đường đen", 45000, 16000, "assets/products/ts01.png", "Bán chạy"),
                ("MC01", "Matcha", "Matcha Latte", 49000, 18000, "assets/products/ts02.png", "Bán chạy"),
                ("TS02", "Trà sữa", "Trà sữa dâu", 48000, 17000, "assets/products/ts03.png", "Mới"),
                ("TS03", "Trà sữa", "Trà sữa ô long", 42000, 15000, "assets/products/ts04.png", ""),
                ("TT01", "Trà trái cây", "Trà xoài nhiệt đới", 52000, 18000, "assets/products/tt01.png", "Mới"),
                ("TT02", "Trà trái cây", "Trà chanh dây", 49000, 16000, "assets/products/tt03.png", ""),
                ("DX01", "Đá xay", "Socola đá xay", 55000, 20000, "assets/products/dx01.png", "Bán chạy"),
                ("TT03", "Trà trái cây", "Trà vải hoa nhài", 52000, 18000, "assets/products/tt02.png", "Bán chạy"),
                ("CF01", "Cà phê", "Cà phê sữa đá", 35000, 11000, "assets/products/tn01.png", ""),
                ("CF02", "Cà phê", "Bạc xỉu kem muối", 42000, 14000, "assets/products/sk01.png", ""),
                ("TP01", "Topping", "Set Kem Cheese", 15000, 5000, "assets/products/mc01.png", ""),
                ("TS04", "Trà sữa", "Hồng trà sữa cổ điển", 39000, 14000, "assets/products/tn02.png", ""),
            ]
            conn.executemany(
                "INSERT INTO products (sku, category_id, name, base_price, cost_price, image_path, badge, active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                [(s, cm[c], n, bp, cp, im, bg, ts, ts) for s, c, n, bp, cp, im, bg in prods],
            )
        if conn.execute("SELECT COUNT(*) FROM promo_codes").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO promo_codes (code, discount_type, discount_value, active, created_at, updated_at) VALUES (?, ?, ?, 1, ?, ?)",
                [("ATELIER10", "percent", 10, ts, ts), ("GIAM20K", "amount", 20000, ts, ts)],
            )
        if conn.execute("SELECT COUNT(*) FROM inventory_items").fetchone()[0] == 0:
            inv = [
                ("NL01", "Trà đen thượng hạng", "kg", 12.5, 3.0),
                ("NL02", "Bột Matcha Uji", "kg", 4.2, 2.0),
                ("NL03", "Sữa tươi thanh trùng", "lít", 28.0, 10.0),
                ("NL04", "Đường đen Hàn Quốc", "kg", 3.5, 5.0),
                ("NL05", "Trân châu đen", "kg", 15.0, 5.0),
                ("NL06", "Kem phô mai (Cheese)", "hộp", 8.0, 3.0),
            ]
            conn.executemany(
                "INSERT INTO inventory_items (sku, name, unit, quantity, min_quantity, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                [(s, n, u, q, m, ts) for s, n, u, q, m in inv],
            )


def hash_password(password: str) -> str:
    if not password or len(password) < 6:
        raise ValueError("Mật khẩu phải có ít nhất 6 ký tự.")
    if _ph is not None:
        return _ph.hash(password)
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if stored_hash.startswith("pbkdf2$"):
        try:
            _, salt, expected = stored_hash.split("$", 2)
        except ValueError:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
        return hmac.compare_digest(dk.hex(), expected)
    if _ph is None:
        return False
    try:
        return _ph.verify(stored_hash, password)
    except Exception:
        return False


def has_any_admin(db_path: Path | None = None) -> bool:
    with get_conn(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0] > 0


def bootstrap_admin_from_env(db_path: Path | None = None) -> bool:
    if has_any_admin(db_path):
        return True
    u = os.environ.get("MILKTEA_ADMIN_USER", "").strip()
    p = os.environ.get("MILKTEA_ADMIN_PASSWORD", "")
    n = os.environ.get("MILKTEA_ADMIN_NAME", "Quản trị viên").strip()
    if not u or not p:
        try:
            u = str(st.secrets.get("MILKTEA_ADMIN_USER", "")).strip()
            p = str(st.secrets.get("MILKTEA_ADMIN_PASSWORD", ""))
        except Exception:
            pass
    if u and len(p) >= 6:
        create_user_account(u, p, n, "admin", can_discount=True, db_path=db_path)
        return True
    return False


def create_user_account(username: str, password: str, full_name: str, role: str = "staff", can_discount: bool = False, db_path: Path | None = None) -> int:
    uname, fname = username.strip(), full_name.strip()
    if len(uname) < 3 or not fname:
        raise ValueError("Tên đăng nhập (>=3 ký tự) và họ tên không được để trống.")
    ts = now_iso()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, full_name, role, can_discount, active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
            (uname, hash_password(password), fname, role, 1 if (role == "admin" or can_discount) else 0, ts, ts),
        )
        return int(cur.lastrowid)


def authenticate(username: str, password: str, db_path: Path | None = None) -> dict | None:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT id, username, password_hash, full_name, role, can_discount, active FROM users WHERE username = ?", (username.strip(),)).fetchone()
    if not row or not row["active"] or not verify_password(password, row["password_hash"]):
        return None
    return {"id": row["id"], "username": row["username"], "full_name": row["full_name"], "role": row["role"], "can_discount": bool(row["can_discount"])}


def require_authenticated(user: dict | None, db_path: Path | None = None) -> dict:
    if not user:
        raise PermissionErrorDenied("Phiên đăng nhập không hợp lệ.")
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT id, username, full_name, role, can_discount, active FROM users WHERE id = ?", (user.get("id"),)).fetchone()
    if not row or not row["active"]:
        raise PermissionErrorDenied("Tài khoản đã bị khóa hoặc không tồn tại.")
    res = dict(row)
    res["can_discount"] = bool(res["can_discount"])
    return res


def require_admin(user: dict | None, db_path: Path | None = None) -> dict:
    fresh = require_authenticated(user, db_path=db_path)
    if fresh["role"] != "admin":
        raise PermissionErrorDenied("Chỉ Quản trị viên mới có quyền thực hiện thao tác này.")
    return fresh


def can_access(role: str, page: str) -> bool:
    return role in PAGE_PERMISSIONS.get(page, set())


def allowed_pages(role: str) -> list[str]:
    return [p for p, roles in PAGE_PERMISSIONS.items() if role in roles]


def save_validated_product_image(filename: str, raw_bytes: bytes) -> str:
    if not filename or "." not in filename or filename.rsplit(".", 1)[-1].lower() not in {"png", "jpg", "jpeg", "webp"}:
        raise ValueError("Chỉ chấp nhận ảnh PNG, JPG, JPEG hoặc WEBP.")
    if len(raw_bytes) > 2 * 1024 * 1024:
        raise ValueError("Dung lượng ảnh tối đa 2 MB.")
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            s = min(w, h)
            resized = rgb.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2)).resize((600, 600), Image.Resampling.LANCZOS)
            out_name = f"prod_{secrets.token_hex(6)}.png"
            PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)
            resized.save(PRODUCTS_DIR / out_name, format="PNG", optimize=True)
            return f"assets/products/{out_name}"
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Tệp tải lên không phải ảnh hợp lệ.") from exc


def resolve_product_image(image_path: str | None) -> str:
    if image_path:
        cand = BASE_DIR / image_path
        if cand.exists():
            return str(cand)
    return str(DEFAULT_IMG) if DEFAULT_IMG.exists() else ""


def calc_discount_amount(subtotal: int, mode: str, val: int) -> int:
    v = int(val or 0)
    if v < 0:
        raise ValueError("Giảm giá không được âm.")
    if mode == "percent":
        return (int(subtotal) * min(100, v)) // 100
    return min(int(subtotal), v)


def calc_bill_totals(line_totals: list[int], discount_amount: int = 0, amount_tendered: int = 0, payment_method: str = "cash") -> dict:
    subtotal = sum(int(x) for x in line_totals)
    disc = max(0, min(subtotal, int(discount_amount or 0)))
    total = max(0, subtotal - disc)
    tendered = total if payment_method in ("bank_transfer", "card") else max(0, int(amount_tendered or 0))
    return {
        "subtotal": subtotal,
        "discount_amount": disc,
        "total": total,
        "amount_tendered": tendered,
        "change_amount": max(0, tendered - total),
        "shortfall": max(0, total - tendered),
    }


def lookup_promo_discount(code: str, subtotal: int, db_path: Path | None = None) -> tuple[int, str]:
    clean = code.strip().upper()
    if not clean:
        return 0, ""
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT code, discount_type, discount_value, active FROM promo_codes WHERE code = ?", (clean,)).fetchone()
    if not row or not row["active"]:
        raise ValueError("Mã giảm giá không hợp lệ.")
    return calc_discount_amount(subtotal, row["discount_type"], row["discount_value"]), row["code"]


def log_activity(user: dict | None, action: str, entity_type: str = "", entity_id: str = "", detail: str = "", db_path: Path | None = None) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO activity_logs (user_id, username, action, entity_type, entity_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user.get("id") if user else None, user.get("username", "") if user else "", action, entity_type, str(entity_id), detail, now_iso()),
        )


def create_order(user: dict, cart: list[dict], payment_method: str, amount_tendered: int = 0, discount_amount: int = 0, promo_code: str = "", order_type: str = "dine_in", idempotency_key: str | None = None, db_path: Path | None = None) -> dict:
    fresh = require_authenticated(user, db_path=db_path)
    if not cart:
        raise ValueError("Giỏ hàng trống.")
    idem = idempotency_key or secrets.token_hex(12)
    ts = now_iso()

    with get_conn(db_path) as conn:
        ex = conn.execute("SELECT id FROM orders WHERE idempotency_key = ?", (idem,)).fetchone()
        if ex:
            return get_order_detail(ex["id"], fresh, db_path=db_path)

        items_calc = []
        for raw in cart:
            prod = conn.execute("SELECT id, name, base_price, cost_price, active FROM products WHERE id = ?", (raw["product_id"],)).fetchone()
            if not prod or not prod["active"]:
                raise ValueError(f"Sản phẩm {raw.get('product_name', '')} hiện ngừng kinh doanh.")
            sz = conn.execute("SELECT code, extra_price, active FROM sizes WHERE code = ?", (raw["size_code"],)).fetchone()
            if not sz or not sz["active"]:
                raise ValueError("Size không hợp lệ.")
            top_snaps = []
            if raw.get("topping_ids"):
                ph = ",".join("?" for _ in raw["topping_ids"])
                for tr in conn.execute(f"SELECT id, name, price FROM toppings WHERE id IN ({ph}) AND active = 1", raw["topping_ids"]).fetchall():
                    top_snaps.append({"topping_id": tr["id"], "topping_name_snapshot": tr["name"], "topping_price_snapshot": int(tr["price"])})
            top_sum = sum(t["topping_price_snapshot"] for t in top_snaps)
            unit = int(prod["base_price"]) + int(sz["extra_price"]) + top_sum
            qty = int(raw["qty"])
            items_calc.append({
                "product_id": prod["id"], "product_name_snapshot": prod["name"], "size_code": sz["code"],
                "sugar_level": raw.get("sugar_level", "100%"), "ice_level": raw.get("ice_level", "Bình thường"),
                "base_price_snapshot": int(prod["base_price"]), "cost_price_snapshot": int(prod["cost_price"]),
                "size_extra_snapshot": int(sz["extra_price"]), "topping_total_snapshot": top_sum,
                "unit_price": unit, "qty": qty, "line_total": unit * qty, "note": raw.get("note", ""), "toppings": top_snaps,
            })

        subtotal = sum(i["line_total"] for i in items_calc)
        final_promo, final_disc = "", int(discount_amount or 0)
        if promo_code.strip():
            final_disc, final_promo = lookup_promo_discount(promo_code, subtotal, db_path=db_path)
        elif final_disc > 0 and fresh["role"] != "admin" and not fresh["can_discount"]:
            raise PermissionErrorDenied("Bạn chưa có quyền giảm giá thủ công.")

        totals = calc_bill_totals([i["line_total"] for i in items_calc], final_disc, amount_tendered, payment_method)
        if payment_method == "cash" and totals["shortfall"] > 0:
            raise ValueError("Tiền khách đưa chưa đủ.")

        code = f"HD{datetime.now(ZoneInfo(TIMEZONE)).strftime('%y%m%d%H%M%S')}{secrets.token_hex(1).upper()}"
        cur = conn.execute(
            "INSERT INTO orders (order_code, idempotency_key, user_id, cashier_name_snapshot, order_type, subtotal, discount_amount, promo_code, surcharge_amount, total, status, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'paid', '', ?, ?)",
            (code, idem, fresh["id"], fresh["full_name"], order_type, totals["subtotal"], totals["discount_amount"], final_promo, totals["total"], ts, ts),
        )
        oid = cur.lastrowid
        for it in items_calc:
            ic = conn.execute(
                "INSERT INTO order_items (order_id, product_id, product_name_snapshot, size_code, sugar_level, ice_level, base_price_snapshot, cost_price_snapshot, size_extra_snapshot, topping_total_snapshot, unit_price, qty, line_total, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (oid, it["product_id"], it["product_name_snapshot"], it["size_code"], it["sugar_level"], it["ice_level"], it["base_price_snapshot"], it["cost_price_snapshot"], it["size_extra_snapshot"], it["topping_total_snapshot"], it["unit_price"], it["qty"], it["line_total"], it["note"], ts, ts),
            )
            for tp in it["toppings"]:
                conn.execute("INSERT INTO order_item_toppings (order_item_id, topping_id, topping_name_snapshot, topping_price_snapshot) VALUES (?, ?, ?, ?)", (ic.lastrowid, tp["topping_id"], tp["topping_name_snapshot"], tp["topping_price_snapshot"]))
        conn.execute("INSERT INTO payments (order_id, method, amount_due, amount_tendered, change_amount, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'completed', ?, ?)", (oid, payment_method, totals["total"], totals["amount_tendered"], totals["change_amount"], ts, ts))

    log_activity(fresh, "CREATE_ORDER", "order", str(oid), f"Đơn {code} - {money(totals['total'])}", db_path=db_path)
    return get_order_detail(oid, fresh, db_path=db_path)


def get_order_detail(order_id: int, user: dict, db_path: Path | None = None) -> dict | None:
    fresh = require_authenticated(user, db_path=db_path)
    with get_conn(db_path) as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            return None
        if fresh["role"] != "admin" and order["user_id"] != fresh["id"]:
            raise PermissionErrorDenied("Không có quyền xem hóa đơn nhân viên khác.")
        items = [dict(r) for r in conn.execute("SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()]
        for it in items:
            it["toppings"] = [dict(t) for t in conn.execute("SELECT * FROM order_item_toppings WHERE order_item_id = ?", (it["id"],)).fetchall()]
        pay = conn.execute("SELECT * FROM payments WHERE order_id = ? ORDER BY id DESC LIMIT 1", (order_id,)).fetchone()
    return {"order": dict(order), "items": items, "payment": dict(pay) if pay else {"method": "cash", "amount_tendered": order["total"], "change_amount": 0}}


def generate_receipt_pdf(order: dict, items: list[dict], payment: dict, out_dir: Path | None = None) -> Path:
    global _FONTS_READY
    if not _FONTS_READY:
        reg, bold = _find_font_pair()
        if reg and bold:
            pdfmetrics.registerFont(TTFont("MT_Reg", reg))
            pdfmetrics.registerFont(TTFont("MT_Bold", bold))
            _FONTS_READY = True
    f_reg = "MT_Reg" if _FONTS_READY else "Helvetica"
    f_bold = "MT_Bold" if _FONTS_READY else "Helvetica-Bold"

    target = out_dir or RECEIPTS_DIR
    target.mkdir(parents=True, exist_ok=True)
    pdf_path = target / f"BILL_{order['order_code']}.pdf"
    w = 80 * mm
    h = max(145 * mm, (32 + len(items) * 14) * mm)
    c = canvas.Canvas(str(pdf_path), pagesize=(w, h))
    y, left, right, center = h - 8 * mm, 5 * mm, w - 5 * mm, w / 2

    if LOGO_IMG.exists():
        c.drawImage(str(LOGO_IMG), center - 6 * mm, y - 12 * mm, width=12 * mm, height=12 * mm, mask="auto")
        y -= 15 * mm
    c.setFont(f_bold, 10)
    c.drawCentredString(center, y, STORE_NAME); y -= 4.2 * mm
    c.setFont(f_reg, 7.5)
    c.drawCentredString(center, y, STORE_ADDRESS); y -= 3.8 * mm
    c.drawCentredString(center, y, f"ĐT: {STORE_PHONE}"); y -= 4.5 * mm
    c.line(left, y, right, y); y -= 4.5 * mm
    c.setFont(f_bold, 9.5)
    c.drawCentredString(center, y, "HÓA ĐƠN BÁN HÀNG"); y -= 4.5 * mm
    c.setFont(f_reg, 8)
    c.drawString(left, y, f"Mã HĐ: {order['order_code']}"); y -= 3.8 * mm
    c.drawString(left, y, f"Ngày : {order['created_at'][:19].replace('T', ' ')}"); y -= 3.8 * mm
    c.drawString(left, y, f"Thu ngân: {order['cashier_name_snapshot']}"); y -= 4 * mm
    c.line(left, y, right, y); y -= 4.2 * mm

    for it in items:
        c.setFont(f_bold, 8)
        c.drawString(left, y, f"{it['product_name_snapshot']} ({it['size_code']})"); y -= 3.6 * mm
        c.setFont(f_reg, 7.5)
        c.drawString(left + 2 * mm, y, f"Đường {it['sugar_level']} · Đá {it['ice_level']}"); y -= 3.5 * mm
        if it.get("toppings"):
            c.drawString(left + 2 * mm, y, "Topping: " + ", ".join(t["topping_name_snapshot"] for t in it["toppings"])); y -= 3.5 * mm
        c.drawString(left + 2 * mm, y, f"{it['qty']} x {money(it['unit_price'])}")
        c.drawRightString(right, y, money(it["line_total"])); y -= 4.4 * mm

    c.line(left, y, right, y); y -= 4.5 * mm
    c.setFont(f_reg, 8)
    c.drawString(left, y, "Tạm tính:"); c.drawRightString(right, y, money(order["subtotal"])); y -= 4 * mm
    if order["discount_amount"] > 0:
        c.drawString(left, y, "Giảm giá:"); c.drawRightString(right, y, f"-{money(order['discount_amount'])}"); y -= 4 * mm
    c.setFont(f_bold, 9.5)
    c.drawString(left, y, "TỔNG THANH TOÁN:"); c.drawRightString(right, y, money(order["total"])); y -= 4.5 * mm
    c.setFont(f_reg, 8)
    c.drawString(left, y, f"Thanh toán: {PAYMENT_METHODS.get(payment['method'], payment['method'])}"); y -= 3.8 * mm
    c.drawString(left, y, "Khách đưa:"); c.drawRightString(right, y, money(payment["amount_tendered"])); y -= 3.8 * mm
    c.drawString(left, y, "Tiền thừa:"); c.drawRightString(right, y, money(payment["change_amount"])); y -= 6 * mm
    c.setFont(f_bold, 8.5)
    c.drawCentredString(center, y, "Cảm ơn quý khách và hẹn gặp lại!")
    c.save()
    return pdf_path


def get_analytics_bundle(user: dict, start_date: str, end_date: str, db_path: Path | None = None) -> dict:
    require_admin(user, db_path=db_path)
    with get_conn(db_path) as conn:
        orders_df = pd.read_sql_query(
            "SELECT o.id, o.order_code, o.cashier_name_snapshot AS cashier, o.total, o.created_at, COALESCE(p.method, 'cash') AS payment_method FROM orders o LEFT JOIN payments p ON p.order_id = o.id WHERE o.status = 'paid' AND substr(o.created_at, 1, 10) BETWEEN ? AND ? ORDER BY o.created_at DESC",
            conn, params=(start_date, end_date),
        )
        items_df = pd.read_sql_query(
            "SELECT oi.product_name_snapshot AS product_name, COALESCE(c.name, 'Khác') AS category_name, oi.qty, oi.line_total, (oi.cost_price_snapshot * oi.qty) AS cost_total FROM order_items oi JOIN orders o ON o.id = oi.order_id LEFT JOIN products pr ON pr.id = oi.product_id LEFT JOIN categories c ON c.id = pr.category_id WHERE o.status = 'paid' AND substr(o.created_at, 1, 10) BETWEEN ? AND ?",
            conn, params=(start_date, end_date),
        )
    rev = int(orders_df["total"].sum()) if not orders_df.empty else 0
    cnt = int(len(orders_df))
    cups = int(items_df["qty"].sum()) if not items_df.empty else 0
    cost = int(items_df["cost_total"].sum()) if not items_df.empty else 0
    if not orders_df.empty:
        orders_df["day"] = orders_df["created_at"].str.slice(0, 10)
    top_df = items_df.groupby("product_name", as_index=False).agg(total_qty=("qty", "sum"), total_revenue=("line_total", "sum")).sort_values("total_qty", ascending=False).head(10) if not items_df.empty else pd.DataFrame(columns=["product_name", "total_qty", "total_revenue"])
    cat_df = items_df.groupby("category_name", as_index=False).agg(total_qty=("qty", "sum"), total_revenue=("line_total", "sum")) if not items_df.empty else pd.DataFrame(columns=["category_name", "total_qty", "total_revenue"])
    return {"kpis": {"total_revenue": rev, "total_orders": cnt, "avg_order": rev // cnt if cnt else 0, "total_cups": cups, "total_profit": rev - cost}, "orders_df": orders_df, "top_products": top_df, "category_revenue": cat_df}


def export_report_excel(bundle: dict) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame([bundle["kpis"]]).to_excel(w, sheet_name="TongQuan", index=False)
        bundle["orders_df"].to_excel(w, sheet_name="HoaDon", index=False)
        bundle["top_products"].to_excel(w, sheet_name="BanChay", index=False)
    return buf.getvalue()


def backup_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    dest = BACKUP_DIR / f"milktea_backup_{datetime.now(ZoneInfo(TIMEZONE)).strftime('%Y%m%d_%H%M%S')}.db"
    with get_conn() as src, sqlite3.connect(dest) as dst:
        src.backup(dst)
    return dest
