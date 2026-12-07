from datetime import date
import sys
from pathlib import Path
import pytest
from sqlalchemy import select

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from models import Inventory, Order, Product, ProductRecipe, Topping, build_engine, init_db, seed_initial_data
import services as svc


@pytest.fixture
def sf(tmp_path):
    db_file = tmp_path / "qa_test.db"
    eng = build_engine(f"sqlite:///{db_file}")
    SessionFactory = init_db(eng)
    seed_initial_data(SessionFactory)
    svc.create_user(SessionFactory, "admin_qa", "Admin@123", "Quản lý QA", "0901111111", "admin")
    svc.create_user(SessionFactory, "staff_qa", "Staff@123", "Thu ngân QA", "0902222222", "staff")
    return SessionFactory


def test_auth_rbac_and_rate_limit(sf):
    admin = svc.authenticate(sf, "admin_qa", "Admin@123")
    staff = svc.authenticate(sf, "staff_qa", "Staff@123")
    assert admin and admin["role"] == "admin"
    assert staff and staff["role"] == "staff"

    assert svc.can_access("admin", "revenue") is True
    assert svc.can_access("staff", "revenue") is False
    assert svc.can_access("staff", "inventory") is False
    assert svc.can_access("staff", "pos") is True

    with pytest.raises(svc.PermissionDeniedError):
        svc.require_admin(sf, staff)

    for _ in range(5):
        assert svc.authenticate(sf, "staff_qa", "wrongpw") is None
    with pytest.raises(ValueError):
        svc.authenticate(sf, "staff_qa", "Staff@123")
    svc.clear_login_failures("staff_qa")


def test_order_pricing_inventory_deduction_pdf_and_analytics(sf, tmp_path):
    admin = svc.authenticate(sf, "admin_qa", "Admin@123")
    staff = svc.authenticate(sf, "staff_qa", "Staff@123")

    with sf() as db:
        prod = db.scalar(select(Product).where(Product.sku == "AT-TS01"))
        top = db.scalar(select(Topping).where(Topping.name == "Trân châu đen"))
        inv = db.scalar(select(Inventory).where(Inventory.ingredient_name == "Trân châu"))
        init_qty = inv.quantity
        db.add(ProductRecipe(product_id=prod.id, inventory_id=inv.id, quantity_required=30.0))
        db.commit()
        prod_id, top_id, inv_id = prod.id, top.id, inv.id

    cart = [{
        "product_id": prod_id,
        "product_name": "Trà sữa đường đen",
        "size_name": "L",
        "sugar_level": "70%",
        "ice_level": "Ít đá",
        "topping_ids": [top_id],
        "quantity": 2,
    }]
    # 45000 + 12000 (L) + 5000 (top) = 62000 * 2 = 124000 - 10000 = 114000
    order = svc.create_order(
        sf, staff, cart,
        order_type="Tại quầy",
        payment_method="Tiền mặt",
        amount_tendered=150000,
        discount=10000,
        idempotency_key="qa-idem-01",
    )
    assert order.order_code.startswith("AT-")
    assert order.total == 114000

    # Idempotency check (no duplicate order)
    dup = svc.create_order(sf, staff, cart, amount_tendered=150000, discount=10000, idempotency_key="qa-idem-01")
    assert dup.id == order.id

    # Auto inventory deduction check (30g * 2 = 60g)
    with sf() as db:
        new_qty = db.get(Inventory, inv_id).quantity
        assert new_qty == init_qty - 60.0

        # Admin updates product price; old order snapshot stays 45000 / 114000
        p = db.get(Product, prod_id)
        p.base_price = 99000
        db.commit()
        old_order = db.get(Order, order.id)
        assert old_order.total == 114000

    # PDF receipt check
    pdf = svc.generate_receipt_pdf(order, amount_tendered=150000, out_dir=tmp_path)
    assert pdf.exists() and pdf.name == f"BILL_{order.order_code}.pdf"

    # Dashboard & Excel export
    bundle = svc.get_dashboard_analytics(sf, admin, date.today(), date.today())
    assert bundle["kpis"]["today_revenue"] == 114000
    assert len(svc.export_excel_report(bundle)) > 0

    # Cancel order excludes from revenue
    svc.cancel_order(sf, order.id, "Khách đổi ý", admin)
    bundle2 = svc.get_dashboard_analytics(sf, admin, date.today(), date.today())
    assert bundle2["kpis"]["today_revenue"] == 0
    assert bundle2["kpis"]["total_cancelled"] == 1
