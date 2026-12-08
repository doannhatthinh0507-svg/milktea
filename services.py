"""Business Logic Layer for Atelier Tea POS."""
import base64
from datetime import datetime, timedelta
from functools import lru_cache
import hashlib
import hmac
from io import BytesIO
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import time

try:
    from argon2 import PasswordHasher
    _ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)
except ImportError:
    _ph = None

import html
import pandas as pd
from PIL import Image, ImageFilter, UnidentifiedImageError
from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import code128, createBarcodeDrawing
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker, selectinload
import streamlit as st

from models import (
    ASSETS_DIR,
    BACKUP_DIR,
    BASE_DIR,
    DEFAULT_SQLITE_PATH,
    FONTS_DIR,
    LOGOS_DIR,
    PRODUCTS_DIR,
    RECEIPTS_DIR,
    AuditLog,
    Category,
    Inventory,
    InventoryTransaction,
    Order,
    OrderItem,
    OrderItemTopping,
    Product,
    ProductRecipe,
    ProductSize,
    StoreSetting,
    Topping,
    User,
    UserSession,
    now_vn,
)

STORE_NAME = "Atelier Tea – Milk Tea & More"
STORE_ADDRESS = "123 Nguyễn Huệ, Quận 1, TP. Hồ Chí Minh"
STORE_PHONE = "0901 234 567"

TOPPING_INGREDIENT_MAP = [
    ("trân châu", "Trân châu", 40.0),
    ("thạch", "Thạch", 40.0),
    ("kem cheese", "Kem cheese", 35.0),
    ("pudding", "Sữa đặc", 20.0),
]


def to_vn_dt(dt: datetime) -> datetime:
    vn_tz = now_vn().tzinfo
    if dt.tzinfo is not None:
        return dt.astimezone(vn_tz)
    return dt.replace(tzinfo=vn_tz)

SUGAR_LEVELS = ["0%", "30%", "50%", "70%", "100%"]
ICE_LEVELS = ["Không đá", "Ít đá", "Bình thường", "Nhiều đá"]
ORDER_TYPES = ["Tại quầy", "Mang đi", "Giao hàng"]
PAYMENT_METHODS = ["Tiền mặt", "Chuyển khoản", "Thẻ"]
ROLE_LABELS = {"admin": "Admin", "staff": "Nhân viên"}

PAGE_PERMISSIONS = {
    "pos": {"admin", "staff"},
    "orders": {"admin", "staff"},
    "revenue": {"admin"},
    "products": {"admin"},
    "inventory": {"admin"},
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

_LOGIN_FAILURES: dict[str, list[float]] = {}
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
_FONTS_REGISTERED = False


class PermissionDeniedError(PermissionError):
    pass


def money(amount: int) -> str:
    return f"{int(amount):,}".replace(",", ".") + "đ"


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


def check_login_rate_limit(username: str) -> None:
    key = username.strip().lower()
    now = time.time()
    recent = [t for t in _LOGIN_FAILURES.get(key, []) if now - t < LOCKOUT_SECONDS]
    _LOGIN_FAILURES[key] = recent
    if len(recent) >= MAX_LOGIN_ATTEMPTS:
        raise ValueError("Đăng nhập sai quá 5 lần. Vui lòng thử lại sau 5 phút.")


def record_login_failure(username: str) -> None:
    key = username.strip().lower()
    _LOGIN_FAILURES.setdefault(key, []).append(time.time())


def clear_login_failures(username: str) -> None:
    _LOGIN_FAILURES.pop(username.strip().lower(), None)


def has_any_admin(SessionFactory: sessionmaker) -> bool:
    with SessionFactory() as db:
        return db.scalar(select(User.id).where(User.role == "admin").limit(1)) is not None


DEMO_ADMIN_USER = "admin"
DEMO_ADMIN_ALT_USER = "admin_demo"
DEMO_ADMIN_PASS = "Admin@123"


def bootstrap_admin_from_env(SessionFactory: sessionmaker) -> bool:
    if not has_any_admin(SessionFactory):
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
            create_user(SessionFactory, u, p, n, "", "admin")
            return True
        if os.environ.get("MILKTEA_DISABLE_DEMO_BOOTSTRAP") != "1":
            create_user(SessionFactory, DEMO_ADMIN_USER, DEMO_ADMIN_PASS, "Quản trị viên", "", "admin")
            return True
        return False
    return True


def get_demo_admin_credentials(SessionFactory: sessionmaker) -> tuple[str, str] | None:
    if os.environ.get("MILKTEA_DISABLE_DEMO_BOOTSTRAP") == "1":
        return None
    with SessionFactory() as db:
        u_main = db.scalar(select(User).where(User.username == DEMO_ADMIN_USER))
        if u_main is None:
            pass
        elif u_main.is_active and u_main.role == "admin" and verify_password(DEMO_ADMIN_PASS, u_main.password_hash):
            return (DEMO_ADMIN_USER, DEMO_ADMIN_PASS)
        else:
            u_alt = db.scalar(select(User).where(User.username == DEMO_ADMIN_ALT_USER))
            if u_alt is not None:
                if u_alt.is_active and u_alt.role == "admin" and verify_password(DEMO_ADMIN_PASS, u_alt.password_hash):
                    return (DEMO_ADMIN_ALT_USER, DEMO_ADMIN_PASS)
                return None
            create_user(SessionFactory, DEMO_ADMIN_ALT_USER, DEMO_ADMIN_PASS, "Admin Demo", "", "admin")
            return (DEMO_ADMIN_ALT_USER, DEMO_ADMIN_PASS)

    create_user(SessionFactory, DEMO_ADMIN_USER, DEMO_ADMIN_PASS, "Quản trị viên", "", "admin")
    return (DEMO_ADMIN_USER, DEMO_ADMIN_PASS)


def has_demo_admin_ready(SessionFactory: sessionmaker) -> bool:
    return get_demo_admin_credentials(SessionFactory) is not None


def create_user(
    SessionFactory: sessionmaker,
    username: str,
    password: str,
    full_name: str,
    phone: str = "",
    role: str = "staff",
    actor: dict | None = None,
) -> int:
    uname, fname = username.strip(), full_name.strip()
    if len(uname) < 3 or not fname:
        raise ValueError("Tên đăng nhập (>=3 ký tự) và họ tên không được để trống.")
    if role not in ("admin", "staff"):
        raise ValueError("Vai trò không hợp lệ.")
    with SessionFactory() as db:
        if db.scalar(select(User.id).where(User.username == uname)):
            raise ValueError(f"Tên đăng nhập '{uname}' đã tồn tại.")
        u = User(
            username=uname,
            password_hash=hash_password(password),
            full_name=fname,
            phone=phone.strip(),
            role=role,
            is_active=True,
        )
        db.add(u)
        db.flush()
        db.add(
            AuditLog(
                user_id=actor["id"] if actor else u.id,
                action="CREATE_USER",
                entity_type="user",
                entity_id=str(u.id),
                description=f"Tạo tài khoản {uname} ({role})",
            )
        )
        db.commit()
        return u.id


def authenticate(SessionFactory: sessionmaker, username: str, password: str) -> dict | None:
    uname = username.strip()
    check_login_rate_limit(uname)
    with SessionFactory() as db:
        u = db.scalar(select(User).where(User.username == uname))
        if not u or not u.is_active or not verify_password(password, u.password_hash):
            record_login_failure(uname)
            return None
        clear_login_failures(uname)
        db.add(AuditLog(user_id=u.id, action="LOGIN", entity_type="user", entity_id=str(u.id), description=f"Đăng nhập {u.username}"))
        db.commit()
        return {"id": u.id, "username": u.username, "full_name": u.full_name, "phone": u.phone, "role": u.role}


def create_session_token(SessionFactory: sessionmaker, user_id: int, remember_me: bool = True) -> str:
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    ttl = timedelta(days=7) if remember_me else timedelta(hours=12)
    expires_at = now_vn() + ttl
    with SessionFactory() as db:
        db.add(UserSession(token_hash=token_hash, user_id=user_id, expires_at=expires_at))
        db.commit()
    return raw_token


def verify_session_token(SessionFactory: sessionmaker, raw_token: str | None) -> dict | None:
    if not raw_token or len(raw_token) < 16:
        return None
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    cur_vn = now_vn()
    with SessionFactory() as db:
        sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
        if not sess:
            return None
        exp = sess.expires_at
        if exp.tzinfo is not None:
            exp = exp.astimezone(cur_vn.tzinfo)
        if exp.replace(tzinfo=None) <= cur_vn.replace(tzinfo=None):
            db.delete(sess)
            db.commit()
            return None
        u = db.get(User, sess.user_id)
        if not u or not u.is_active:
            return None
        return {"id": u.id, "username": u.username, "full_name": u.full_name, "phone": u.phone, "role": u.role}


def revoke_session_token(SessionFactory: sessionmaker, raw_token: str | None) -> None:
    if not raw_token:
        return
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    with SessionFactory() as db:
        sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
        if sess:
            db.delete(sess)
            db.commit()


def require_authenticated(SessionFactory: sessionmaker, user: dict | None) -> dict:
    if not user or not user.get("id"):
        raise PermissionDeniedError("Phiên đăng nhập không hợp lệ.")
    with SessionFactory() as db:
        u = db.get(User, user["id"])
        if not u or not u.is_active:
            raise PermissionDeniedError("Tài khoản đã bị khóa hoặc không tồn tại.")
        return {"id": u.id, "username": u.username, "full_name": u.full_name, "phone": u.phone, "role": u.role}


def require_admin(SessionFactory: sessionmaker, user: dict | None) -> dict:
    fresh = require_authenticated(SessionFactory, user)
    if fresh["role"] != "admin":
        raise PermissionDeniedError("Chỉ Quản trị viên (Admin) mới có quyền thực hiện thao tác này.")
    return fresh


def can_access(role: str, page: str) -> bool:
    return role in PAGE_PERMISSIONS.get(page, set())


def allowed_pages(role: str) -> list[str]:
    return [p for p, roles in PAGE_PERMISSIONS.items() if role in roles]


def log_audit(SessionFactory: sessionmaker, user_id: int | None, action: str, entity_type: str, entity_id: str, description: str) -> None:
    with SessionFactory() as db:
        db.add(AuditLog(user_id=user_id, action=action, entity_type=entity_type, entity_id=str(entity_id), description=description))
        db.commit()


def save_uploaded_image(filename: str, raw_bytes: bytes) -> str:
    if not filename or "." not in filename or filename.rsplit(".", 1)[-1].lower() not in {"png", "jpg", "jpeg", "webp"}:
        raise ValueError("Chỉ chấp nhận ảnh PNG, JPG, JPEG hoặc WEBP.")
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise ValueError("Dung lượng ảnh tối đa 5 MB.")
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            s = min(w, h)
            target = min(900, max(600, s))
            cropped = rgb.crop(((w - s) // 2, (h - s) // 2, (w + s) // 2, (h + s) // 2)).resize((target, target), Image.Resampling.LANCZOS)
            cropped = cropped.filter(ImageFilter.UnsharpMask(radius=0.8, percent=95, threshold=2))
            PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)
            out_name = f"prod_{secrets.token_hex(6)}.webp"
            cropped.save(PRODUCTS_DIR / out_name, format="WEBP", quality=92, method=6)
            return f"assets/products/{out_name}"
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Tệp tải lên không phải hình ảnh hợp lệ.") from exc


def _drink_palette(label: str) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    low = (label or "").lower()
    if "matcha" in low:
        return (239, 246, 236), (130, 180, 108), (58, 42, 28)
    if "dâu" in low or "dau" in low:
        return (251, 239, 242), (236, 165, 182), (248, 248, 248)
    if "xoài" in low or "xoai" in low or "chanh" in low:
        return (252, 245, 228), (240, 188, 62), (72, 48, 20)
    if "socola" in low or "cà phê" in low or "cafe" in low:
        return (242, 238, 235), (140, 94, 68), (42, 26, 18)
    if "đào" in low or "dao" in low or "vải" in low or "vai" in low:
        return (252, 241, 233), (232, 148, 86), (250, 245, 240)
    return (247, 243, 236), (217, 185, 155), (38, 24, 16)


def _ensure_fallback_image(filename: str, label: str = "Atelier Tea") -> str:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    safe_key = hashlib.md5((filename + label).encode("utf-8")).hexdigest()[:8]
    out = ASSETS_DIR / f"fallback_{safe_key}.png"
    if not out.exists():
        from PIL import ImageDraw
        bg, cup, pearls = _drink_palette(label)
        img = Image.new("RGB", (480, 480), bg)
        d = ImageDraw.Draw(img)
        d.ellipse((70, 50, 410, 400), fill=tuple(max(0, c - 10) for c in bg))
        d.polygon([(265, 65), (282, 65), (258, 165), (242, 165)], fill=(20, 43, 70))
        d.polygon([(155, 155), (325, 155), (300, 365), (180, 365)], fill=cup, outline=(179, 138, 80), width=4)
        d.polygon([(158, 158), (322, 158), (316, 205), (164, 205)], fill=(252, 248, 242))
        d.rounded_rectangle([146, 140, 334, 160], radius=8, fill=(255, 255, 255), outline=(179, 138, 80), width=3)
        for px, py in [(200, 340), (222, 346), (244, 339), (266, 345), (284, 338)]:
            d.ellipse((px - 9, py - 9, px + 9, py + 9), fill=pearls)
        img.save(out, format="PNG", optimize=True)
    return str(out)


def resolve_image(rel_path: str | None, label: str = "Atelier Tea") -> str:
    if rel_path:
        p = BASE_DIR / rel_path
        webp_cand = p.with_suffix(".webp")
        if webp_cand.exists() and webp_cand.is_file():
            return str(webp_cand)
        if p.exists() and p.is_file():
            return str(p)
    if not rel_path:
        for fallback in (ASSETS_DIR / "default_product.webp", ASSETS_DIR / "default_product.png"):
            if fallback.exists() and fallback.is_file():
                return str(fallback)
    return _ensure_fallback_image(rel_path or "default", label)


@lru_cache(maxsize=64)
def _file_to_data_uri_cached(abs_path: str, _mtime: int) -> str:
    ext = Path(abs_path).suffix.lower().lstrip(".") or "png"
    if ext == "jpg":
        ext = "jpeg"
    b64 = base64.b64encode(Path(abs_path).read_bytes()).decode("ascii")
    return f"data:image/{ext};base64,{b64}"


def _file_to_data_uri(abs_path: str) -> str:
    try:
        mtime = int(Path(abs_path).stat().st_mtime)
    except OSError:
        mtime = 0
    return _file_to_data_uri_cached(abs_path, mtime)


def image_data_uri(rel_path: str | None, label: str = "Atelier Tea") -> str:
    return _file_to_data_uri(resolve_image(rel_path, label=label))


def hero_banner_uri() -> str:
    for candidate in (
        ASSETS_DIR / "banner_brown_sugar.webp",
        ASSETS_DIR / "banner_brown_sugar.png",
        ASSETS_DIR / "banner_signature.png",
    ):
        if candidate.exists() and candidate.is_file():
            return _file_to_data_uri(str(candidate))
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    out = ASSETS_DIR / "fallback_banner.png"
    if not out.exists():
        from PIL import ImageDraw, ImageFont
        b = Image.new("RGB", (1120, 250), (20, 43, 70))
        bd = ImageDraw.Draw(b)
        bd.ellipse((620, -40, 1020, 310), fill=(48, 38, 30))
        bd.polygon([(780, 50), (920, 50), (898, 230), (802, 230)], fill=(232, 208, 178), outline=(179, 138, 80), width=3)
        bd.text((52, 54), "BROWN SUGAR MILK TEA", fill=(232, 203, 145), font=ImageFont.load_default(size=32))
        bd.text((52, 115), "Huong vi kinh dien, dam da va cuon hut.", fill=(240, 234, 224), font=ImageFont.load_default(size=18))
        b.save(out, "PNG", optimize=True)
    return _file_to_data_uri(str(out))


def login_hero_uri() -> str:
    for cand in (ASSETS_DIR / "login_hero.webp", ASSETS_DIR / "login_hero.png"):
        if cand.exists() and cand.is_file():
            return _file_to_data_uri(str(cand))
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    out = ASSETS_DIR / "fallback_login_hero.png"
    if not out.exists():
        from PIL import ImageDraw, ImageFont
        lh = Image.new("RGB", (620, 760), (20, 43, 70))
        ld = ImageDraw.Draw(lh)
        ld.ellipse((110, 260, 510, 640), fill=(52, 38, 28))
        ld.polygon([(220, 295), (400, 295), (370, 580), (250, 580)], fill=(235, 210, 178), outline=(179, 138, 80), width=4)
        ld.text((195, 86), "Atelier Tea", fill=(232, 203, 145), font=ImageFont.load_default(size=36))
        ld.text((178, 145), "A little luxury in every cup.", fill=(240, 234, 224), font=ImageFont.load_default(size=20))
        lh.save(out, "PNG", optimize=True)
    return _file_to_data_uri(str(out))


def calc_bill_totals(line_totals: list[int], discount: int = 0, delivery_fee: int = 0, amount_tendered: int = 0, payment_method: str = "Tiền mặt") -> dict:
    subtotal = sum(int(x) for x in line_totals)
    disc = max(0, int(discount or 0))
    fee = max(0, int(delivery_fee or 0))
    if disc > subtotal + fee:
        disc = subtotal + fee
    total = max(0, subtotal - disc + fee)
    tendered = total if payment_method != "Tiền mặt" else max(0, int(amount_tendered or 0))
    return {
        "subtotal": subtotal,
        "discount": disc,
        "delivery_fee": fee,
        "total": total,
        "amount_tendered": tendered,
        "change_amount": max(0, tendered - total),
        "shortfall": max(0, total - tendered),
    }


def _next_order_code(db) -> str:
    today_str = now_vn().strftime("%Y%m%d")
    prefix = f"AT-{today_str}-"
    count_today = db.scalar(select(func.count(Order.id)).where(Order.order_code.like(f"{prefix}%"))) or 0
    seq = count_today + 1
    while db.scalar(select(Order.id).where(Order.order_code == f"{prefix}{seq:05d}")):
        seq += 1
    return f"{prefix}{seq:05d}"


def create_order(
    SessionFactory: sessionmaker,
    user: dict,
    cart: list[dict],
    order_type: str = "Tại quầy",
    payment_method: str = "Tiền mặt",
    amount_tendered: int = 0,
    discount: int = 0,
    delivery_fee: int = 0,
    customer_name: str = "Khách lẻ",
    note: str = "",
    idempotency_key: str | None = None,
) -> Order:
    fresh = require_authenticated(SessionFactory, user)
    if not cart:
        raise ValueError("Giỏ hàng đang trống.")
    if order_type not in ORDER_TYPES:
        raise ValueError("Loại đơn hàng không hợp lệ.")
    if payment_method not in PAYMENT_METHODS:
        raise ValueError("Phương thức thanh toán không hợp lệ.")

    idem = idempotency_key or secrets.token_hex(12)

    with SessionFactory() as db:
        existing = db.scalar(
            select(Order)
            .options(selectinload(Order.items).selectinload(OrderItem.toppings))
            .where(Order.idempotency_key == idem)
        )
        if existing:
            return existing

        computed_items = []
        for raw in cart:
            prod = db.scalar(select(Product).options(selectinload(Product.sizes), selectinload(Product.recipes)).where(Product.id == raw["product_id"]))
            if not prod or not prod.is_active:
                raise ValueError(f"Sản phẩm '{raw.get('product_name', '')}' hiện ngừng kinh doanh.")

            size_obj = next((s for s in prod.sizes if s.size_name == raw["size_name"]), None)
            size_extra = int(size_obj.additional_price) if size_obj else 0

            top_ids = raw.get("topping_ids", [])
            top_snaps = []
            if top_ids:
                tops = db.scalars(select(Topping).where(Topping.id.in_(top_ids))).all()
                if len(tops) != len(set(top_ids)):
                    raise ValueError("Có topping không tồn tại.")
                for t in tops:
                    if not t.is_active:
                        raise ValueError(f"Topping '{t.name}' hiện tạm hết.")
                    top_snaps.append((t.id, t.name, int(t.price)))

            top_total = sum(p for _, _, p in top_snaps)
            qty = int(raw["quantity"])
            if qty <= 0:
                raise ValueError("Số lượng phải lớn hơn 0.")
            unit_price = int(prod.base_price) + size_extra + top_total
            line_total = unit_price * qty

            computed_items.append({
                "product": prod,
                "size_name": raw["size_name"],
                "size_extra": size_extra,
                "sugar_level": raw.get("sugar_level", "70%"),
                "ice_level": raw.get("ice_level", "Bình thường"),
                "quantity": qty,
                "topping_total": top_total,
                "line_total": line_total,
                "top_snaps": top_snaps,
            })

        totals = calc_bill_totals(
            [i["line_total"] for i in computed_items],
            discount=discount,
            delivery_fee=delivery_fee if order_type == "Giao hàng" else 0,
            amount_tendered=amount_tendered,
            payment_method=payment_method,
        )
        if payment_method == "Tiền mặt" and totals["shortfall"] > 0:
            raise ValueError("Số tiền khách đưa nhỏ hơn tổng thanh toán.")

        order_code = _next_order_code(db)
        order = Order(
            order_code=order_code,
            idempotency_key=idem,
            customer_name=customer_name.strip() or "Khách lẻ",
            staff_id=fresh["id"],
            staff_name_snapshot=fresh["full_name"],
            order_type=order_type,
            subtotal=totals["subtotal"],
            discount=totals["discount"],
            delivery_fee=totals["delivery_fee"],
            total=totals["total"],
            payment_method=payment_method,
            payment_status="Đã thanh toán",
            order_status="Hoàn thành",
            note=note.strip(),
        )
        db.add(order)
        db.flush()

        for it in computed_items:
            prod = it["product"]
            oi = OrderItem(
                order_id=order.id,
                product_id=prod.id,
                product_name_snapshot=prod.name,
                size_name=it["size_name"],
                base_price_snapshot=int(prod.base_price),
                cost_price_snapshot=int(prod.cost_price),
                size_extra_snapshot=it["size_extra"],
                quantity=it["quantity"],
                sugar_level=it["sugar_level"],
                ice_level=it["ice_level"],
                topping_total=it["topping_total"],
                line_total=it["line_total"],
            )
            db.add(oi)
            db.flush()
            for tid, tname, tprice in it["top_snaps"]:
                db.add(OrderItemTopping(order_item_id=oi.id, topping_id=tid, topping_name_snapshot=tname, topping_price_snapshot=tprice))

            # Auto-deduct inventory from product recipes
            for rec in prod.recipes:
                inv = db.get(Inventory, rec.inventory_id)
                if inv:
                    deduct = float(rec.quantity_required) * it["quantity"]
                    inv.quantity = max(0.0, float(inv.quantity) - deduct)
                    db.add(
                        InventoryTransaction(
                            inventory_id=inv.id,
                            transaction_type="AUTO_SALE",
                            quantity=-deduct,
                            reference_order_id=order.id,
                            note=f"Bán {it['quantity']}x {prod.name} ({order_code})",
                            created_by=fresh["full_name"],
                        )
                    )

            # Auto-deduct topping ingredients when toppings are ordered
            for _tid, tname, _tprice in it["top_snaps"]:
                low_t = tname.lower()
                for kw, ing_name, per_cup in TOPPING_INGREDIENT_MAP:
                    if kw in low_t:
                        inv = db.scalar(select(Inventory).where(Inventory.ingredient_name == ing_name))
                        if inv:
                            deduct = float(per_cup) * it["quantity"]
                            inv.quantity = max(0.0, float(inv.quantity) - deduct)
                            db.add(
                                InventoryTransaction(
                                    inventory_id=inv.id,
                                    transaction_type="AUTO_SALE",
                                    quantity=-deduct,
                                    reference_order_id=order.id,
                                    note=f"Topping {tname} x{it['quantity']} ({order_code})",
                                    created_by=fresh["full_name"],
                                )
                            )
                        break

        db.add(
            AuditLog(
                user_id=fresh["id"],
                action="CREATE_ORDER",
                entity_type="order",
                entity_id=str(order.id),
                description=f"Tạo hóa đơn {order_code} tổng {money(totals['total'])}",
            )
        )
        db.commit()
        return db.scalar(
            select(Order).options(selectinload(Order.items).selectinload(OrderItem.toppings)).where(Order.id == order.id)
        )


def get_order_inventory_deductions(SessionFactory: sessionmaker, order_id: int) -> list[dict]:
    with SessionFactory() as db:
        txs = db.scalars(
            select(InventoryTransaction)
            .where(InventoryTransaction.reference_order_id == order_id, InventoryTransaction.transaction_type == "AUTO_SALE")
            .order_by(InventoryTransaction.id)
        ).all()
        if not txs:
            return []
        inv_map = {i.id: i for i in db.scalars(select(Inventory)).all()}
        agg: dict[int, float] = {}
        for tx in txs:
            agg[tx.inventory_id] = agg.get(tx.inventory_id, 0.0) + abs(float(tx.quantity))
        out = []
        for iid, deducted in agg.items():
            inv = inv_map.get(iid)
            if inv:
                out.append({
                    "ingredient_name": inv.ingredient_name,
                    "unit": inv.unit,
                    "deducted": round(deducted, 2),
                    "remaining": round(float(inv.quantity), 2),
                    "minimum": round(float(inv.minimum_quantity), 2),
                })
        return out


def cancel_order(SessionFactory: sessionmaker, order_id: int, reason: str, user: dict) -> None:
    admin = require_admin(SessionFactory, user)
    if not reason.strip():
        raise ValueError("Vui lòng nhập lý do hủy hóa đơn.")
    with SessionFactory() as db:
        order = db.get(Order, order_id)
        if not order:
            raise ValueError("Không tìm thấy hóa đơn.")
        if order.order_status == "Đã hủy":
            raise ValueError("Hóa đơn này đã bị hủy trước đó.")
        order.order_status = "Đã hủy"
        order.payment_status = "Đã hoàn tiền"
        order.cancel_reason = reason.strip()
        order.cancelled_by = admin["full_name"]
        order.cancelled_at = now_vn()

        # Restore auto-deducted inventory when order is cancelled
        sale_txs = db.scalars(
            select(InventoryTransaction)
            .where(InventoryTransaction.reference_order_id == order.id, InventoryTransaction.transaction_type == "AUTO_SALE")
        ).all()
        for tx in sale_txs:
            inv = db.get(Inventory, tx.inventory_id)
            if inv:
                ret_qty = abs(float(tx.quantity))
                inv.quantity = float(inv.quantity) + ret_qty
                db.add(
                    InventoryTransaction(
                        inventory_id=inv.id,
                        transaction_type="CANCEL_RETURN",
                        quantity=ret_qty,
                        reference_order_id=order.id,
                        note=f"Hoàn kho hủy đơn {order.order_code}",
                        created_by=admin["full_name"],
                    )
                )

        db.add(
            AuditLog(
                user_id=admin["id"],
                action="CANCEL_ORDER",
                entity_type="order",
                entity_id=str(order.id),
                description=f"Hủy hóa đơn {order.order_code}: {reason.strip()}",
            )
        )
        db.commit()


def get_store_settings(SessionFactory: sessionmaker) -> dict[str, str]:
    defaults = {
        "store_name": STORE_NAME,
        "store_address": STORE_ADDRESS,
        "store_phone": STORE_PHONE,
        "bank_name": "Vietcombank",
        "bank_bin": "970436",
        "account_number": "1058815854",
        "account_holder": "DOAN NHAT THINH",
        "bank_qr_image_url": "",
    }
    with SessionFactory() as db:
        rows = db.scalars(select(StoreSetting)).all()
        for r in rows:
            defaults[r.key] = r.value
    return defaults


def update_store_settings(SessionFactory: sessionmaker, user: dict, updates: dict[str, str]) -> None:
    admin = require_admin(SessionFactory, user)
    with SessionFactory() as db:
        for k, v in updates.items():
            row = db.get(StoreSetting, k)
            if row:
                row.value = str(v).strip()
            else:
                db.add(StoreSetting(key=k, value=str(v).strip()))
        db.add(AuditLog(user_id=admin["id"], action="UPDATE_SETTINGS", entity_type="settings", entity_id="store", description="Cập nhật thông tin cửa hàng & ngân hàng"))
        db.commit()


def _crc16_ccitt(data: str) -> str:
    crc = 0xFFFF
    for b in data.encode("utf-8"):
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _emv_tlv(tag: str, val: str) -> str:
    return f"{tag}{len(val):02d}{val}"


def build_vietqr_payload(bank_bin: str, account_number: str, amount: int, description: str = "ATELIER TEA") -> str:
    bin_clean = "".join(ch for ch in (bank_bin or "970436") if ch.isdigit()) or "970436"
    acct_clean = "".join(ch for ch in (account_number or "1058815854") if ch.isalnum()) or "1058815854"
    desc_clean = "".join(ch for ch in (description or "").upper() if ch.isalnum() or ch == " ")[:25].strip()

    bank_info = _emv_tlv("00", bin_clean) + _emv_tlv("01", acct_clean)
    merchant_acct = _emv_tlv("00", "A000000727") + _emv_tlv("01", bank_info) + _emv_tlv("02", "QRIBFTTA")
    payload = (
        _emv_tlv("00", "01")
        + _emv_tlv("01", "12" if amount > 0 else "11")
        + _emv_tlv("38", merchant_acct)
        + _emv_tlv("53", "704")
    )
    if amount > 0:
        payload += _emv_tlv("54", str(int(amount)))
    payload += _emv_tlv("58", "VN")
    if desc_clean:
        payload += _emv_tlv("62", _emv_tlv("08", desc_clean))
    payload += "6304"
    return payload + _crc16_ccitt(payload)


def generate_qr_data_uri(payload: str, size: int = 160) -> str:
    from reportlab.graphics.barcode import qr
    from reportlab.graphics.shapes import Drawing, Group, Rect
    from reportlab.lib import colors

    qw = qr.QrCodeWidget(payload or "ATELIER-TEA", barLevel="M")
    minx, miny, maxx, maxy = qw.getBounds()
    w, h = max(1, maxx - minx), max(1, maxy - miny)
    pad = 10
    scale = (size - 2 * pad) / max(w, h)
    d = Drawing(size, size)
    d.add(Rect(0, 0, size, size, fillColor=colors.white, strokeColor=None))
    g = Group(qw)
    g.transform = (scale, 0, 0, scale, pad - minx * scale, pad - miny * scale)
    d.add(g)
    svg_bytes = renderSVG.drawToString(d).encode("utf-8")
    return "data:image/svg+xml;base64," + base64.b64encode(svg_bytes).decode("ascii")


def generate_barcode_data_uri(code_text: str) -> str:
    drawing = createBarcodeDrawing(
        "Code128",
        value=code_text or "AT-0000",
        barHeight=34,
        barWidth=1.05,
        humanReadable=True,
    )
    svg_bytes = renderSVG.drawToString(drawing).encode("utf-8")
    return "data:image/svg+xml;base64," + base64.b64encode(svg_bytes).decode("ascii")


def generate_receipt_pdf(
    order: Order,
    amount_tendered: int | None = None,
    store_settings: dict[str, str] | None = None,
    out_dir: Path | None = None,
) -> Path:
    global _FONTS_REGISTERED
    if not _FONTS_REGISTERED:
        reg = FONTS_DIR / "DejaVuSans.ttf"
        bold = FONTS_DIR / "DejaVuSans-Bold.ttf"
        if reg.exists() and bold.exists():
            pdfmetrics.registerFont(TTFont("AT_Reg", str(reg)))
            pdfmetrics.registerFont(TTFont("AT_Bold", str(bold)))
            _FONTS_REGISTERED = True

    f_reg = "AT_Reg" if _FONTS_REGISTERED else "Helvetica"
    f_bold = "AT_Bold" if _FONTS_REGISTERED else "Helvetica-Bold"
    cfg = store_settings or {
        "store_name": STORE_NAME,
        "store_address": STORE_ADDRESS,
        "store_phone": STORE_PHONE,
        "bank_name": "Vietcombank",
        "bank_bin": "970436",
        "account_number": "1058815854",
        "account_holder": "DOAN NHAT THINH",
    }

    target = out_dir or RECEIPTS_DIR
    target.mkdir(parents=True, exist_ok=True)
    pdf_path = target / f"BILL_{order.order_code}.pdf"

    width = 80 * mm
    extra_bank_h = 14 if order.payment_method == "Chuyển khoản" else 0
    height = max(168 * mm, (54 + extra_bank_h + len(order.items) * 15) * mm)
    c = canvas.Canvas(str(pdf_path), pagesize=(width, height))
    y, left, right, center = height - 8 * mm, 5 * mm, width - 5 * mm, width / 2

    logo_path = LOGOS_DIR / "logo_light.png"
    if logo_path.exists():
        c.drawImage(str(logo_path), center - 12 * mm, y - 12 * mm, width=24 * mm, height=12 * mm, mask="auto")
        y -= 15 * mm

    c.setFont(f_bold, 10)
    c.drawCentredString(center, y, cfg.get("store_name", STORE_NAME)); y -= 4 * mm
    c.setFont(f_reg, 7.5)
    c.drawCentredString(center, y, cfg.get("store_address", STORE_ADDRESS)); y -= 3.6 * mm
    c.drawCentredString(center, y, f"ĐT: {cfg.get('store_phone', STORE_PHONE)}"); y -= 4.5 * mm
    c.line(left, y, right, y); y -= 4.5 * mm

    c.setFont(f_bold, 9.5)
    c.drawCentredString(center, y, "HÓA ĐƠN BÁN HÀNG"); y -= 4.5 * mm
    c.setFont(f_reg, 8)
    created_vn = to_vn_dt(order.created_at)
    c.drawString(left, y, f"Mã HĐ    : {order.order_code}"); y -= 3.8 * mm
    c.drawString(left, y, f"Thời gian: {created_vn.strftime('%d/%m/%Y %H:%M')}"); y -= 3.8 * mm
    c.drawString(left, y, f"Thu ngân : {order.staff_name_snapshot}"); y -= 3.8 * mm
    c.drawString(left, y, f"Khách    : {order.customer_name} ({order.order_type})"); y -= 4 * mm
    c.line(left, y, right, y); y -= 4.2 * mm

    for it in order.items:
        unit_p = int(it.base_price_snapshot) + int(it.size_extra_snapshot) + int(it.topping_total)
        c.setFont(f_bold, 8)
        c.drawString(left, y, f"{it.product_name_snapshot} ({it.size_name})"); y -= 3.6 * mm
        c.setFont(f_reg, 7.5)
        c.drawString(left + 2 * mm, y, f"Đường {it.sugar_level} · Đá {it.ice_level}"); y -= 3.5 * mm
        if it.toppings:
            c.drawString(left + 2 * mm, y, "Topping: " + ", ".join(t.topping_name_snapshot for t in it.toppings)); y -= 3.5 * mm
        c.drawString(left + 2 * mm, y, f"{it.quantity} x {money(unit_p)}")
        c.drawRightString(right, y, money(it.line_total)); y -= 4.4 * mm

    c.line(left, y, right, y); y -= 4.5 * mm
    c.setFont(f_reg, 8)
    c.drawString(left, y, "Tạm tính:"); c.drawRightString(right, y, money(order.subtotal)); y -= 4 * mm
    if order.discount > 0:
        c.drawString(left, y, "Giảm giá:"); c.drawRightString(right, y, f"-{money(order.discount)}"); y -= 4 * mm
    if order.delivery_fee > 0:
        c.drawString(left, y, "Phí giao hàng:"); c.drawRightString(right, y, money(order.delivery_fee)); y -= 4 * mm
    c.setFont(f_bold, 9.5)
    c.drawString(left, y, "TỔNG THANH TOÁN:"); c.drawRightString(right, y, money(order.total)); y -= 4.6 * mm

    paid = amount_tendered if amount_tendered and amount_tendered >= order.total else order.total
    c.setFont(f_reg, 8)
    c.drawString(left, y, f"Thanh toán: {order.payment_method}"); y -= 3.8 * mm
    if order.payment_method == "Chuyển khoản":
        c.drawString(left, y, f"NH: {cfg.get('bank_name', '')}"); y -= 3.5 * mm
        c.drawString(left, y, f"STK: {cfg.get('account_number', '')}"); y -= 3.5 * mm
        c.drawString(left, y, f"Chủ TK: {cfg.get('account_holder', '')}"); y -= 4 * mm
    else:
        c.drawString(left, y, "Khách đưa:"); c.drawRightString(right, y, money(paid)); y -= 3.8 * mm
        c.drawString(left, y, "Tiền thừa:"); c.drawRightString(right, y, money(max(0, paid - order.total))); y -= 4.5 * mm

    c.line(left, y, right, y); y -= 12.5 * mm

    # Draw Code128 Barcode on PDF receipt
    bc = code128.Code128(order.order_code, barHeight=10 * mm, barWidth=0.25 * mm)
    bc_x = max(left, (width - bc.width) / 2)
    bc.drawOn(c, bc_x, y)
    y -= 3.8 * mm
    c.setFont(f_reg, 7.5)
    c.drawCentredString(center, y, order.order_code); y -= 5 * mm

    c.setFont(f_bold, 8.5)
    c.drawCentredString(center, y, "A little luxury in every cup.")
    c.save()
    return pdf_path


def build_printable_receipt_html(
    order: Order,
    store_settings: dict[str, str],
    amount_tendered: int | None = None,
) -> str:
    paid = amount_tendered if amount_tendered and amount_tendered >= order.total else order.total
    change = max(0, paid - order.total)
    barcode_uri = generate_barcode_data_uri(order.order_code)
    logo_path = LOGOS_DIR / "logo_light.png"
    logo_html = f"<img src='{_file_to_data_uri(str(logo_path))}' style='height:42px;margin-bottom:4px'/>" if logo_path.exists() else ""

    rows_html = ""
    for it in order.items:
        unit_p = int(it.base_price_snapshot) + int(it.size_extra_snapshot) + int(it.topping_total)
        tops = ", ".join(t.topping_name_snapshot for t in it.toppings)
        top_line = f"<div style='font-size:11px;color:#555'>Topping: {html.escape(tops)}</div>" if tops else ""
        rows_html += (
            f"<div style='margin:6px 0;border-bottom:1px dashed #DDD;padding-bottom:4px'>"
            f"<div style='font-weight:700;font-size:12px'>{html.escape(it.product_name_snapshot)} ({html.escape(it.size_name)})</div>"
            f"<div style='font-size:11px;color:#555'>Đường {html.escape(it.sugar_level)} · Đá {html.escape(it.ice_level)}</div>"
            f"{top_line}"
            f"<div style='display:flex;justify-content:space-between;font-size:12px;margin-top:2px'>"
            f"<span>{it.quantity} × {money(unit_p)}</span><strong>{money(it.line_total)}</strong></div></div>"
        )

    bank_html = ""
    if order.payment_method == "Chuyển khoản":
        qr_payload = build_vietqr_payload(store_settings.get("bank_bin", "970436"), store_settings.get("account_number", "1058815854"), order.total, order.order_code)
        qr_uri = generate_qr_data_uri(qr_payload, 120)
        bank_html = (
            f"<div style='text-align:center;margin:8px 0;padding:6px;background:#FAF9F6;border:1px solid #E7E1D7;border-radius:8px'>"
            f"<img src='{qr_uri}' style='width:96px;height:96px'/><div style='font-size:11px'>"
            f"{html.escape(store_settings.get('bank_name', ''))}<br>"
            f"STK: <strong>{html.escape(store_settings.get('account_number', ''))}</strong><br>"
            f"{html.escape(store_settings.get('account_holder', ''))}</div></div>"
        )

    created_vn = to_vn_dt(order.created_at)
    return f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8">
    <style>
      * {{ box-sizing: border-box; }}
      body {{ font-family: Arial, sans-serif; margin: 0; padding: 2px; background: #FAF9F6; color: #142B46; }}
      .ticket {{ width: 100%; max-width: 280px; margin: 0 auto; background: #FFF; padding: 10px; border: 1px solid #E7E1D7; border-radius: 10px; overflow-wrap: break-word; }}
      .row {{ display: flex; justify-content: space-between; gap: 6px; font-size: 11.5px; margin: 3px 0; }}
      .print-btn {{ width: 100%; margin-top: 10px; padding: 9px; background: #142B46; color: #FFF; border: none; border-radius: 8px; font-weight: 700; cursor: pointer; font-size: 13px; }}
      .print-btn:hover {{ background: #203B57; }}
      @media print {{ body {{ background: #FFF; padding: 0; }} .ticket {{ border: none; max-width: 100%; width: 100%; }} .no-print {{ display: none !important; }} }}
    </style></head>
    <body>
      <div class="ticket">
        <div style="text-align:center;border-bottom:1px dashed #BBB;padding-bottom:8px;margin-bottom:8px">
          {logo_html}
          <div style="font-weight:700;font-size:13px">{html.escape(store_settings.get('store_name', STORE_NAME))}</div>
          <div style="font-size:10.5px;color:#555">{html.escape(store_settings.get('store_address', STORE_ADDRESS))}</div>
          <div style="font-size:10.5px;color:#555">ĐT: {html.escape(store_settings.get('store_phone', STORE_PHONE))}</div>
        </div>
        <div style="text-align:center;font-weight:700;font-size:12.5px;margin-bottom:6px">HÓA ĐƠN BÁN HÀNG</div>
        <div class="row"><span>Mã HĐ:</span><strong>{html.escape(order.order_code)}</strong></div>
        <div class="row"><span>Ngày giờ:</span><span>{created_vn.strftime('%d/%m/%Y %H:%M')}</span></div>
        <div class="row"><span>Thu ngân:</span><span>{html.escape(order.staff_name_snapshot)}</span></div>
        <div class="row"><span>Khách hàng:</span><span>{html.escape(order.customer_name)} ({html.escape(order.order_type)})</span></div>
        <hr style="border:none;border-top:1px dashed #BBB;margin:8px 0"/>
        {rows_html}
        <div class="row"><span>Tạm tính:</span><span>{money(order.subtotal)}</span></div>
        {f"<div class='row'><span>Giảm giá:</span><span>-{money(order.discount)}</span></div>" if order.discount > 0 else ""}
        {f"<div class='row'><span>Phí giao hàng:</span><span>{money(order.delivery_fee)}</span></div>" if order.delivery_fee > 0 else ""}
        <div class="row" style="font-size:14px;font-weight:700;margin:6px 0;color:#142B46"><span>TỔNG CỘNG:</span><span>{money(order.total)}</span></div>
        <div class="row"><span>Thanh toán:</span><span>{html.escape(order.payment_method)}</span></div>
        {f"<div class='row'><span>Khách đưa:</span><span>{money(paid)}</span></div><div class='row'><span>Tiền thừa:</span><span>{money(change)}</span></div>" if order.payment_method == "Tiền mặt" else ""}
        {bank_html}
        <div style="text-align:center;margin-top:10px;border-top:1px dashed #BBB;padding-top:8px">
          <img src="{barcode_uri}" style="width:100%;max-width:210px;height:auto;display:block;margin:0 auto"/>
          <div style="font-size:11px;font-weight:600;margin-top:4px;color:#B38A50">A little luxury in every cup.</div>
        </div>
        <button class="print-btn no-print" onclick="window.print()">In hóa đơn ngay</button>
      </div>
    </body></html>
    """


def get_dashboard_analytics(SessionFactory: sessionmaker, user: dict, start_date, end_date) -> dict:
    require_admin(SessionFactory, user)
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())
    today = now_vn().date()
    month_start = today.replace(day=1)

    with SessionFactory() as db:
        all_orders = db.scalars(select(Order).options(selectinload(Order.items))).all()

    paid_range = [
        o for o in all_orders
        if o.order_status != "Đã hủy" and start_dt <= to_vn_dt(o.created_at).replace(tzinfo=None) <= end_dt
    ]
    cancelled_range = [
        o for o in all_orders
        if o.order_status == "Đã hủy" and start_dt <= to_vn_dt(o.created_at).replace(tzinfo=None) <= end_dt
    ]

    today_rev = sum(o.total for o in all_orders if o.order_status != "Đã hủy" and to_vn_dt(o.created_at).date() == today)
    month_rev = sum(o.total for o in all_orders if o.order_status != "Đã hủy" and to_vn_dt(o.created_at).date() >= month_start)
    total_rev = sum(o.total for o in paid_range)
    total_cost = sum(int(it.cost_price_snapshot) * int(it.quantity) for o in paid_range for it in o.items)
    gross_profit = total_rev - total_cost
    profit_margin = round((gross_profit / total_rev * 100.0), 1) if total_rev else 0.0
    total_disc = sum(o.discount for o in paid_range)
    total_cnt = len(paid_range)
    total_cups = sum(it.quantity for o in paid_range for it in o.items)
    avg_order = total_rev // total_cnt if total_cnt else 0

    orders_df = pd.DataFrame([
        {
            "order_code": o.order_code,
            "day": to_vn_dt(o.created_at).strftime("%Y-%m-%d"),
            "month": to_vn_dt(o.created_at).strftime("%Y-%m"),
            "staff": o.staff_name_snapshot,
            "payment_method": o.payment_method,
            "total": o.total,
            "cost": sum(int(it.cost_price_snapshot) * int(it.quantity) for it in o.items),
            "profit": o.total - sum(int(it.cost_price_snapshot) * int(it.quantity) for it in o.items),
            "discount": o.discount,
        }
        for o in paid_range
    ])

    items_rows = []
    with SessionFactory() as db:
        prod_cat = {p.id: p.category.name for p in db.scalars(select(Product).options(selectinload(Product.category))).all()}
    for o in paid_range:
        for it in o.items:
            items_rows.append({
                "product_name": it.product_name_snapshot,
                "category": prod_cat.get(it.product_id, "Khác"),
                "quantity": it.quantity,
                "line_total": it.line_total,
                "line_profit": it.line_total - int(it.cost_price_snapshot) * int(it.quantity),
            })
    items_df = pd.DataFrame(items_rows)

    return {
        "kpis": {
            "today_revenue": today_rev,
            "month_revenue": month_rev,
            "range_revenue": total_rev,
            "total_cost": total_cost,
            "gross_profit": gross_profit,
            "profit_margin": profit_margin,
            "total_orders": total_cnt,
            "total_cups": total_cups,
            "avg_order": avg_order,
            "total_discount": total_disc,
            "total_cancelled": len(cancelled_range),
        },
        "orders_df": orders_df,
        "items_df": items_df,
    }


def export_excel_report(bundle: dict) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([bundle["kpis"]]).to_excel(writer, sheet_name="TongQuan", index=False)
        bundle["orders_df"].to_excel(writer, sheet_name="HoaDon", index=False)
        bundle["items_df"].to_excel(writer, sheet_name="ChiTietMon", index=False)
    return buf.getvalue()


def backup_sqlite_db() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    dest = BACKUP_DIR / f"atelier_backup_{now_vn().strftime('%Y%m%d_%H%M%S')}.db"
    with sqlite3.connect(DEFAULT_SQLITE_PATH) as src, sqlite3.connect(dest) as dst:
        src.backup(dst)
    return dest


def restore_sqlite_db(raw_bytes: bytes) -> None:
    if not raw_bytes[:16].startswith(b"SQLite format 3"):
        raise ValueError("File tải lên không phải cơ sở dữ liệu SQLite hợp lệ.")
    tmp = BACKUP_DIR / "restore_tmp.db"
    tmp.write_bytes(raw_bytes)
    shutil.copy2(tmp, DEFAULT_SQLITE_PATH)
    tmp.unlink(missing_ok=True)
