"""SQLAlchemy 2.0 ORM Models & Database Engine (PostgreSQL/Supabase + SQLite local dev)."""
from datetime import datetime
import os
from pathlib import Path
import re
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import DeclarativeBase, relationship, sessionmaker
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
PRODUCTS_DIR = ASSETS_DIR / "products"
TOPPINGS_DIR = ASSETS_DIR / "toppings"
LOGOS_DIR = ASSETS_DIR / "logos"
FONTS_DIR = ASSETS_DIR / "fonts"
RECEIPTS_DIR = BASE_DIR / "receipts"
BACKUP_DIR = BASE_DIR / "backups"

TIMEZONE = "Asia/Ho_Chi_Minh"
DEFAULT_SQLITE_PATH = BASE_DIR / "atelier_tea.db"


def now_vn() -> datetime:
    return datetime.now(ZoneInfo(TIMEZONE))


def _normalize_database_url(raw_url: str) -> str:
    url = str(raw_url or "").strip().strip('"').strip("'").strip()
    if not url:
        return ""
    # Strip accidental "psql '...'" prefix copied from Supabase PSQL tab
    if url.lower().startswith("psql "):
        url = url[5:].strip().strip('"').strip("'").strip()

    low = url.lower()
    if low.startswith("http://") or low.startswith("https://"):
        raise ValueError(
            "DATABASE_URL đang là đường dẫn web (https://...), không phải chuỗi kết nối PostgreSQL. "
            "Hãy vào Supabase → Connect → Connection String → Type: URI → Method: Session pooler "
            "(hoặc Transaction pooler) để lấy chuỗi bắt đầu bằng postgresql://."
        )

    if low.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif low.startswith("postgresql://") and "+psycopg2" not in low.split("://", 1)[0]:
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]

    if "://" in url and not url.lower().startswith("sqlite"):
        scheme, rest = url.split("://", 1)
        if "@" in rest:
            userinfo, hostpath = rest.rsplit("@", 1)
            if ":" in userinfo:
                user_part, pw_part = userinfo.split(":", 1)
                if pw_part.strip().upper() == "[YOUR-PASSWORD]":
                    raise ValueError(
                        "Bạn chưa thay [YOUR-PASSWORD] trong DATABASE_URL bằng mật khẩu database thật của Supabase."
                    )
                if any(ch in pw_part for ch in ("@", "#", "?", "/", " ", ":", "[", "]")):
                    pw_part = quote(unquote(pw_part), safe="")
                url = f"{scheme}://{user_part}:{pw_part}@{hostpath}"
    return url


def get_database_url() -> str:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        try:
            raw = str(st.secrets.get("DATABASE_URL", "")).strip()
        except Exception:
            raw = ""
    if not raw:
        for sec_name in ("database", "supabase", "postgres"):
            try:
                sec = st.secrets.get(sec_name)
                if sec:
                    for field in ("DATABASE_URL", "database_url", "db_url", "url"):
                        cand = str(sec.get(field, "")).strip()
                        if cand.lower().startswith(("postgres://", "postgresql://")):
                            raw = cand
                            break
            except Exception:
                pass
            if raw:
                break

    if raw:
        return _normalize_database_url(raw)
    sqlite_path = os.environ.get("ATELIER_SQLITE_PATH", str(DEFAULT_SQLITE_PATH))
    return f"sqlite:///{sqlite_path}"


def format_db_connection_error(exc: Exception) -> str:
    """Return a safe Vietnamese error diagnosis without leaking DB credentials."""
    raw = str(getattr(exc, "orig", exc) or exc)
    sanitized = re.sub(r"://([^:/@\s]+):([^@\s]+)@", r"://\1:***@", raw)
    short = " ".join(sanitized.split())[:260]
    low = sanitized.lower()

    hints: list[str] = []
    if isinstance(exc, ValueError):
        return str(exc)
    if any(k in low for k in ("network is unreachable", "cannot assign requested address", "name or service not known", "could not translate host")):
        hints.append(
            "**Nguyên nhân phổ biến:** Bạn đang dùng **Direct connection** (`db.<project>.supabase.co`, IPv6) trong khi Streamlit Cloud chỉ hỗ trợ IPv4. "
            "Hãy vào **Supabase → Connect → Connection String**, đổi sang **Method: `Transaction pooler` (cổng `6543`)** hoặc **`Session pooler` (cổng `5432`)** "
            "(host có dạng `aws-0-<region>.pooler.supabase.com`)."
        )
    elif "tenant or user not found" in low:
        hints.append(
            "**Nguyên nhân phổ biến:** Sai username Pooler (phải có dạng `postgres.<PROJECT_REF>`, không chỉ `postgres`), sai region host (`aws-0-...`), "
            "hoặc dự án Supabase của bạn đang ở trạng thái **Paused** (vào Supabase Dashboard bấm **Restore project**)."
        )
    elif "password authentication failed" in low:
        hints.append(
            "**Nguyên nhân phổ biến:** Sai mật khẩu Database trong `DATABASE_URL` hoặc còn dư cặp ngoặc vuông `[...]` quanh mật khẩu. "
            "Bạn có thể đặt lại mật khẩu tại **Supabase → Project Settings → Database → Reset database password**."
        )
    elif "maxclients" in low or "too many clients" in low:
        hints.append(
            "**Nguyên nhân phổ biến:** Vượt số kết nối tối đa của Session Pooler. Hãy đổi sang **Transaction pooler (cổng `6543`)** rồi bấm **Reboot app**."
        )
    elif "ssl" in low:
        hints.append("**Nguyên nhân phổ biến:** Thiếu kết nối bảo mật SSL — thêm `?sslmode=require` vào cuối `DATABASE_URL`.")
    elif "timeout" in low or "timed out" in low:
        hints.append("**Nguyên nhân phổ biến:** Hết thời gian chờ kết nối tới Supabase. Hãy kiểm tra dự án Supabase có đang hoạt động (Active) và đúng host/cổng Pooler chưa.")
    else:
        hints.append(
            "Hãy kiểm tra lại `DATABASE_URL` trong **Streamlit Cloud → Settings → Secrets** "
            "(dùng **Session pooler** hoặc **Transaction pooler**, đúng mật khẩu không có dấu `[ ]`, kèm `?sslmode=require`)."
        )

    return f"Không thể kết nối cơ sở dữ liệu Supabase.\n\n{hints[0]}\n\n*Chi tiết kỹ thuật:* `{short}`"


def build_engine(db_url: str | None = None):
    url = _normalize_database_url(db_url) if db_url else get_database_url()
    if url.startswith("sqlite"):
        engine = create_engine(url, echo=False, pool_pre_ping=True, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, _conn_record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
        return engine

    connect_args: dict[str, object] = {"connect_timeout": 10}
    low_url = url.lower()
    if ("supabase.co" in low_url or "supabase.com" in low_url) and "sslmode=" not in low_url:
        connect_args["sslmode"] = "require"
    return create_engine(
        url,
        echo=False,
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=2,
        pool_recycle=300,
        connect_args=connect_args,
    )


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(120), nullable=False)
    phone = Column(String(30), default="", nullable=False)
    role = Column(String(20), nullable=False, default="staff")  # admin | staff
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_vn)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=now_vn, onupdate=now_vn)


class Category(Base):
    __tablename__ = "categories"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), unique=True, nullable=False)
    description = Column(String(255), default="", nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    products = relationship("Product", back_populates="category")


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    sku = Column(String(40), unique=True, nullable=False)
    name = Column(String(120), unique=True, nullable=False)
    description = Column(Text, default="", nullable=False)
    image_url = Column(String(255), default="", nullable=False)
    cost_price = Column(Integer, nullable=False, default=0)
    base_price = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    is_featured = Column(Boolean, nullable=False, default=False)
    is_new = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_vn)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=now_vn, onupdate=now_vn)

    category = relationship("Category", back_populates="products")
    sizes = relationship("ProductSize", back_populates="product", cascade="all, delete-orphan")
    recipes = relationship("ProductRecipe", back_populates="product", cascade="all, delete-orphan")


class ProductSize(Base):
    __tablename__ = "product_sizes"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    size_name = Column(String(10), nullable=False)  # S, M, L
    additional_price = Column(Integer, nullable=False, default=0)
    product = relationship("Product", back_populates="sizes")


class Topping(Base):
    __tablename__ = "toppings"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    price = Column(Integer, nullable=False, default=0)
    image_url = Column(String(255), default="", nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)


class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    order_code = Column(String(40), unique=True, nullable=False, index=True)
    idempotency_key = Column(String(64), unique=True, nullable=False)
    customer_name = Column(String(120), default="Khách lẻ", nullable=False)
    staff_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    staff_name_snapshot = Column(String(120), default="", nullable=False)
    order_type = Column(String(20), nullable=False, default="Tại quầy")
    subtotal = Column(Integer, nullable=False)
    discount = Column(Integer, nullable=False, default=0)
    delivery_fee = Column(Integer, nullable=False, default=0)
    total = Column(Integer, nullable=False)
    payment_method = Column(String(30), nullable=False, default="Tiền mặt")
    payment_status = Column(String(20), nullable=False, default="Đã thanh toán")
    order_status = Column(String(20), nullable=False, default="Hoàn thành", index=True)
    cancel_reason = Column(String(255), default="", nullable=False)
    cancelled_by = Column(String(120), default="", nullable=False)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_vn, index=True)

    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="SET NULL"))
    product_name_snapshot = Column(String(120), nullable=False)
    size_name = Column(String(10), nullable=False)
    base_price_snapshot = Column(Integer, nullable=False)
    cost_price_snapshot = Column(Integer, nullable=False, default=0)
    size_extra_snapshot = Column(Integer, nullable=False, default=0)
    quantity = Column(Integer, nullable=False)
    sugar_level = Column(String(20), nullable=False, default="70%")
    ice_level = Column(String(30), nullable=False, default="Bình thường")
    topping_total = Column(Integer, nullable=False, default=0)
    line_total = Column(Integer, nullable=False)

    order = relationship("Order", back_populates="items")
    toppings = relationship("OrderItemTopping", back_populates="order_item", cascade="all, delete-orphan")


class OrderItemTopping(Base):
    __tablename__ = "order_item_toppings"
    id = Column(Integer, primary_key=True)
    order_item_id = Column(Integer, ForeignKey("order_items.id", ondelete="CASCADE"), nullable=False, index=True)
    topping_id = Column(Integer, ForeignKey("toppings.id", ondelete="SET NULL"))
    topping_name_snapshot = Column(String(100), nullable=False)
    topping_price_snapshot = Column(Integer, nullable=False)

    order_item = relationship("OrderItem", back_populates="toppings")


class Inventory(Base):
    __tablename__ = "inventory"
    id = Column(Integer, primary_key=True)
    ingredient_name = Column(String(120), unique=True, nullable=False)
    unit = Column(String(30), nullable=False)
    quantity = Column(Float, nullable=False, default=0.0)
    minimum_quantity = Column(Float, nullable=False, default=5.0)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=now_vn, onupdate=now_vn)


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"
    id = Column(Integer, primary_key=True)
    inventory_id = Column(Integer, ForeignKey("inventory.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_type = Column(String(20), nullable=False)  # IN | OUT | ADJUST | AUTO_SALE
    quantity = Column(Float, nullable=False)
    reference_order_id = Column(Integer, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    note = Column(String(255), default="", nullable=False)
    created_by = Column(String(120), default="", nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_vn)


class ProductRecipe(Base):
    __tablename__ = "product_recipes"
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    inventory_id = Column(Integer, ForeignKey("inventory.id", ondelete="CASCADE"), nullable=False)
    quantity_required = Column(Float, nullable=False)

    product = relationship("Product", back_populates="recipes")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action = Column(String(60), nullable=False)
    entity_type = Column(String(40), default="", nullable=False)
    entity_id = Column(String(40), default="", nullable=False)
    description = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_vn, index=True)


class StoreSetting(Base):
    __tablename__ = "store_settings"
    key = Column(String(60), primary_key=True)
    value = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime(timezone=True), nullable=False, default=now_vn, onupdate=now_vn)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id = Column(Integer, primary_key=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_vn)


@st.cache_resource(show_spinner=False)
def _get_cached_session_factory(db_url: str) -> sessionmaker:
    eng = build_engine(db_url)
    Base.metadata.create_all(eng)
    sf = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    seed_initial_data(sf)
    sf._atelier_seeded = True
    return sf


def init_db(engine=None) -> sessionmaker:
    try:
        from assets_bundle import ensure_extracted_assets
        ensure_extracted_assets(BASE_DIR)
    except ImportError:
        pass
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if engine is not None:
        Base.metadata.create_all(engine)
        return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return _get_cached_session_factory(get_database_url())


def seed_initial_data(SessionFactory: sessionmaker) -> None:
    with SessionFactory() as db:
        if db.scalar(select(Category.id).limit(1)) is None:
            cats = [
                Category(name="Trà sữa", description="Trà sữa đậm vị pha chế thủ công"),
                Category(name="Trà trái cây", description="Trà ủ lạnh kết hợp trái cây tươi"),
                Category(name="Matcha", description="Matcha Uji Nhật Bản cao cấp"),
                Category(name="Cà phê", description="Cà phê phin & espresso hiện đại"),
                Category(name="Đá xay", description="Thức uống đá xay mát lạnh"),
                Category(name="Topping", description="Topping dùng thêm"),
            ]
            db.add_all(cats)
            db.flush()

        if db.scalar(select(Topping.id).limit(1)) is None:
            tops = [
                Topping(name="Trân châu đen", price=5000, image_url="assets/toppings/tran_chau_den.png"),
                Topping(name="Trân châu trắng", price=7000, image_url="assets/toppings/tran_chau_trang.png"),
                Topping(name="Pudding trứng", price=8000, image_url="assets/toppings/pudding_trung.png"),
                Topping(name="Kem cheese", price=10000, image_url="assets/toppings/kem_cheese.png"),
                Topping(name="Thạch trái cây", price=6000, image_url="assets/toppings/thach_trai_cay.png"),
                Topping(name="Thạch cà phê", price=6000, image_url="assets/toppings/tran_chau_den.png"),
                Topping(name="Thạch dừa", price=5000, image_url="assets/toppings/thach_dua.png"),
            ]
            db.add_all(tops)
            db.flush()

        if db.scalar(select(Product.id).limit(1)) is None:
            cat_map = {c.name: c.id for c in db.scalars(select(Category)).all()}
            menu = [
                ("AT-TS01", "Trà sữa", "Trà sữa đường đen", "Hồng trà đậm vị cùng trân châu đường đen dẻo mềm", 45000, 16000, "assets/products/ts_duong_den.png", True, False),
                ("AT-TS02", "Trà sữa", "Trà sữa dâu", "Trà sữa kem dâu tươi thanh ngọt dịu nhẹ", 48000, 17000, "assets/products/ts_dau.png", False, True),
                ("AT-TS03", "Trà sữa", "Trà sữa ô long", "Ô long rang thơm nồng hậu vị ngọt thanh", 42000, 15000, "assets/products/ts_olong.png", False, False),
                ("AT-TS04", "Trà sữa", "Trà sữa truyền thống", "Hương vị nguyên bản đậm đà cân bằng", 39000, 14000, "assets/products/ts_truyen_thong.png", True, False),
                ("AT-MC01", "Matcha", "Matcha Latte", "Matcha Uji Nhật Bản hòa quyện sữa tươi béo ngậy", 49000, 18000, "assets/products/matcha_latte.png", True, False),
                ("AT-DX01", "Đá xay", "Socola đá xay", "Socola nguyên chất xay mịn cùng kem tươi", 55000, 20000, "assets/products/socola_da_xay.png", True, False),
                ("AT-TT01", "Trà trái cây", "Trà xoài nhiệt đới", "Trà nhài ủ lạnh cùng xoài chín mọng", 52000, 18000, "assets/products/tra_xoai.png", False, True),
                ("AT-TT02", "Trà trái cây", "Trà vải hoa nhài", "Vải thiều ngọt thanh kết hợp hương hoa nhài", 52000, 18000, "assets/products/tra_vai.png", True, False),
                ("AT-TT03", "Trà trái cây", "Trà chanh dây", "Chanh dây tươi chua ngọt giải nhiệt sảng khoái", 49000, 16000, "assets/products/tra_chanh_day.png", False, False),
                ("AT-TS05", "Trà sữa", "Hồng trà sữa cổ điển", "Hồng trà ủ chuẩn vị kết hợp sữa béo", 42000, 14000, "assets/products/hong_tra_sua.png", False, False),
                ("AT-TT04", "Trà trái cây", "Trà đào cam sả", "Đào miếng giòn ngọt cùng cam vàng và sả thơm", 49000, 16000, "assets/products/tra_dao.png", True, False),
                ("AT-TT05", "Trà trái cây", "Trà chanh mật ong", "Chanh vàng tươi kết hợp mật ong rừng thanh mát", 45000, 14000, "assets/products/tra_chanh_mat_ong.png", False, True),
            ]
            for sku, cname, name, desc, bp, cp, img, feat, is_n in menu:
                p = Product(
                    category_id=cat_map[cname], sku=sku, name=name, description=desc,
                    image_url=img, cost_price=cp, base_price=bp, is_active=True,
                    is_featured=feat, is_new=is_n,
                )
                p.sizes = [
                    ProductSize(size_name="S", additional_price=0),
                    ProductSize(size_name="M", additional_price=5000),
                    ProductSize(size_name="L", additional_price=12000),
                ]
                db.add(p)
            db.flush()

        ing_defaults = [
            ("Trà đen", "gram", 5000.0, 1000.0),
            ("Trà ô long", "gram", 4000.0, 1000.0),
            ("Matcha", "gram", 2000.0, 500.0),
            ("Bột Socola", "gram", 3000.0, 500.0),
            ("Sữa tươi", "ml", 20000.0, 5000.0),
            ("Sữa đặc", "ml", 10000.0, 2000.0),
            ("Đường", "ml", 15000.0, 3000.0),
            ("Syrup trái cây", "ml", 10000.0, 2000.0),
            ("Kem cheese", "ml", 5000.0, 1000.0),
            ("Trân châu", "gram", 8000.0, 2000.0),
            ("Thạch", "gram", 6000.0, 1500.0),
            ("Ly", "cái", 500.0, 100.0),
            ("Nắp", "cái", 500.0, 100.0),
            ("Ống hút", "cái", 500.0, 100.0),
        ]
        existing_ing = {i.ingredient_name: i for i in db.scalars(select(Inventory)).all()}
        for n, u, q, m in ing_defaults:
            if n not in existing_ing:
                obj = Inventory(ingredient_name=n, unit=u, quantity=q, minimum_quantity=m)
                db.add(obj)
                db.flush()
                existing_ing[n] = obj

        if db.scalar(select(ProductRecipe.id).limit(1)) is None:
            sku_recipes = {
                "AT-TS01": [("Trà đen", 25.0), ("Sữa tươi", 150.0), ("Đường", 25.0), ("Trân châu", 50.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TS02": [("Trà đen", 20.0), ("Sữa tươi", 150.0), ("Syrup trái cây", 30.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TS03": [("Trà ô long", 25.0), ("Sữa tươi", 150.0), ("Sữa đặc", 20.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TS04": [("Trà đen", 25.0), ("Sữa tươi", 120.0), ("Sữa đặc", 30.0), ("Đường", 15.0), ("Trân châu", 30.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TS05": [("Trà đen", 25.0), ("Sữa tươi", 130.0), ("Sữa đặc", 25.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-MC01": [("Matcha", 15.0), ("Sữa tươi", 180.0), ("Sữa đặc", 20.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-DX01": [("Bột Socola", 35.0), ("Sữa tươi", 140.0), ("Sữa đặc", 30.0), ("Kem cheese", 30.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TT01": [("Trà ô long", 20.0), ("Syrup trái cây", 45.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TT02": [("Trà ô long", 20.0), ("Syrup trái cây", 40.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TT03": [("Trà ô long", 20.0), ("Syrup trái cây", 45.0), ("Đường", 20.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TT04": [("Trà đen", 20.0), ("Syrup trái cây", 45.0), ("Đường", 15.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
                "AT-TT05": [("Trà ô long", 20.0), ("Syrup trái cây", 35.0), ("Đường", 20.0), ("Ly", 1.0), ("Nắp", 1.0), ("Ống hút", 1.0)],
            }
            sku_map = {p.sku: p for p in db.scalars(select(Product)).all()}
            for sku, items in sku_recipes.items():
                prod = sku_map.get(sku)
                if not prod:
                    continue
                for ing_name, req_qty in items:
                    inv = existing_ing.get(ing_name)
                    if inv:
                        db.add(ProductRecipe(product_id=prod.id, inventory_id=inv.id, quantity_required=req_qty))

        defaults = {
            "store_name": "Atelier Tea – Milk Tea & More",
            "store_address": "123 Nguyễn Huệ, Quận 1, TP. Hồ Chí Minh",
            "store_phone": "0901 234 567",
            "bank_name": "Vietcombank",
            "bank_bin": "970436",
            "account_number": "1058815854",
            "account_holder": "DOAN NHAT THINH",
            "bank_qr_image_url": "",
        }
        for k, v in defaults.items():
            if db.get(StoreSetting, k) is None:
                db.add(StoreSetting(key=k, value=v))

        db.commit()
