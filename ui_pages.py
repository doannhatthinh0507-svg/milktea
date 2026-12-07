"""Presentation Layer (UI/UX) for Atelier Tea POS."""
from datetime import date, timedelta
import math
import secrets
import plotly.express as px
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker, selectinload
import streamlit as st
import streamlit.components.v1 as components

from models import (
    AuditLog,
    Category,
    Inventory,
    InventoryTransaction,
    Order,
    OrderItem,
    Product,
    ProductRecipe,
    ProductSize,
    Topping,
    User,
    now_vn,
)
import services as svc

LEAF_SVG = """
<svg width="30" height="30" viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg">
  <path d="M18 30C18 20 22 11 31 7C30 16 25 23 18 25" stroke="#C59B56" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18 30C18 22 14 14 6 11C7 19 12 24 18 25" stroke="#E8CB91" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18 25V33" stroke="#C59B56" stroke-width="2" stroke-linecap="round"/>
</svg>
"""

BOTANICAL_SIDEBAR_SVG = """
<svg viewBox="0 0 180 48" fill="none" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:42px;opacity:0.4;pointer-events:none;margin-top:4px">
  <path d="M-10 46 C40 34, 95 22, 155 6" stroke="#E8CB91" stroke-width="1.3"/>
  <path d="M45 32 C55 20, 82 14, 102 14 C96 24, 76 31, 45 32 Z" stroke="#E8CB91" stroke-width="1.1"/>
  <path d="M72 26 C88 28, 108 33, 118 41 C95 41, 80 35, 72 26 Z" stroke="#C59B56" stroke-width="1.1"/>
</svg>
"""


def inject_brand_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:ital,wght@0,600;0,700;1,500&display=swap');

        html, body, [class*="css"] {
            font-family: 'DM Sans', sans-serif;
            color: #142B46;
        }
        .stApp {
            background-color: #FAF9F6;
            color: #142B46;
        }
        header[data-testid="stHeader"] {
            background: transparent;
        }
        .block-container {
            padding-top: 1.4rem;
            padding-bottom: 1.2rem;
            max-width: 1520px;
        }
        h1, h2, h3, .brand-serif {
            font-family: 'Playfair Display', Georgia, serif !important;
            color: #142B46;
        }
        /* Compact Fixed Collapsible Navy Sidebar (#142B46) */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #142B46 0%, #0D1C30 100%);
            border-right: 1px solid #203B57;
        }
        section[data-testid="stSidebar"][aria-expanded="true"] {
            width: 215px !important;
            min-width: 215px !important;
            max-width: 215px !important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"] {
            width: 0 !important;
            min-width: 0 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
            padding: 0.75rem 0.7rem;
        }
        section[data-testid="stSidebar"] * {
            color: #F3F0E9;
        }
        div[data-testid="stSidebarCollapseButton"] button,
        div[data-testid="collapsedControl"] button {
            background-color: #142B46 !important;
            color: #E8CB91 !important;
            border: 1px solid #B38A50 !important;
            border-radius: 8px !important;
        }
        section[data-testid="stSidebar"] .stButton > button {
            background-color: transparent !important;
            color: #E7E1D7 !important;
            border: 1px solid transparent !important;
            border-radius: 10px !important;
            font-weight: 500 !important;
            text-align: left !important;
            justify-content: flex-start !important;
            padding: 0.5rem 0.75rem !important;
            font-size: 13px !important;
            transition: all 0.15s ease !important;
        }
        section[data-testid="stSidebar"] .stButton > button:hover {
            background-color: rgba(232, 203, 145, 0.14) !important;
            color: #FFFFFF !important;
        }
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #E8CB91 0%, #B38A50 100%) !important;
            color: #142B46 !important;
            font-weight: 700 !important;
            border: none !important;
            box-shadow: 0 4px 12px rgba(179, 138, 80, 0.28) !important;
        }
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] span {
            color: #142B46 !important;
        }
        /* Global compact button typography so labels never truncate */
        .stButton > button {
            border-radius: 10px;
            font-weight: 600;
            font-size: 13px;
            padding: 0.35rem 0.45rem;
            min-height: 36px;
            white-space: nowrap;
        }
        div[data-testid="stHorizontalBlock"] .stButton > button {
            padding: 0.3rem 0.35rem !important;
            font-size: 12.5px !important;
        }
        .stButton > button[kind="primary"] {
            background-color: #142B46;
            color: #FFFFFF;
            border: none;
        }
        .stButton > button[kind="primary"]:hover {
            background-color: #203B57;
        }
        .stButton > button[kind="secondary"] {
            background-color: #FFFFFF;
            color: #142B46;
            border: 1px solid #E7E1D7;
        }
        .stButton > button[kind="secondary"]:hover {
            border-color: #B38A50;
            background-color: #FAF9F6;
        }
        /* Product Card styling with centered 1:1 crop */
        .prod-img-wrap {
            position: relative;
            width: 100%;
            aspect-ratio: 1 / 1;
            border-radius: 12px;
            overflow: hidden;
            background-color: #F3F0E9;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .prod-img-wrap img {
            width: 100%;
            height: 100%;
            object-fit: cover;
            object-position: center center;
            display: block;
            transition: transform 0.2s ease;
        }
        .prod-img-wrap:hover img {
            transform: scale(1.03);
        }
        .prod-badge-overlay {
            position: absolute;
            top: 8px;
            left: 8px;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.94);
            color: #B38A50;
            border: 1px solid #E8CB91;
        }
        .prod-badge-new {
            color: #2D9468;
            border-color: #A7DFC5;
        }
        .prod-badge-off {
            color: #C65D55;
            border-color: #F3B7B2;
        }
        .prod-name {
            font-family: 'Playfair Display', Georgia, serif;
            font-size: 14px;
            font-weight: 700;
            color: #142B46;
            margin-top: 8px;
            line-height: 1.25;
            min-height: 36px;
        }
        .prod-price {
            font-size: 15px;
            font-weight: 700;
            color: #B38A50;
            white-space: nowrap;
            margin: 2px 0 8px 0;
        }
        /* Avatar chip */
        .avatar-chip {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 10px;
        }
        .avatar-circle {
            width: 36px;
            height: 36px;
            border-radius: 50%;
            background: linear-gradient(135deg, #E8CB91 0%, #B38A50 100%);
            color: #142B46;
            font-weight: 700;
            font-size: 13px;
            display: inline-flex;
            align-items: center;
            justify-content: center;
        }
        .kpi-card {
            background-color: #FFFFFF;
            border: 1px solid #E7E1D7;
            border-radius: 12px;
            padding: 14px 16px;
        }
        .kpi-label { font-size: 12px; color: #81796D; font-weight: 500; }
        .kpi-value { font-size: 20px; font-weight: 700; color: #142B46; margin-top: 4px; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _parse_vnd_int(raw: str, default: int = 0) -> int:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    return int(digits) if digits else default


def render_login_page(SessionFactory: sessionmaker) -> None:
    if not svc.bootstrap_admin_from_env(SessionFactory):
        _, col, _ = st.columns([1, 1.3, 1])
        with col, st.container(border=True):
            st.markdown(f"<div style='text-align:center'>{LEAF_SVG}</div>", unsafe_allow_html=True)
            st.subheader("Thiết lập Quản trị viên ban đầu")
            st.caption("Hệ thống chưa có tài khoản Admin. Vui lòng tạo tài khoản quản trị đầu tiên.")
            with st.form("bootstrap_form"):
                u = st.text_input("Tên đăng nhập Admin", placeholder="vd: admin")
                fn = st.text_input("Họ và tên", value="Quản trị viên")
                p1 = st.text_input("Mật khẩu (tối thiểu 6 ký tự)", type="password")
                p2 = st.text_input("Xác nhận mật khẩu", type="password")
                if st.form_submit_button("Khởi tạo Admin", type="primary", use_container_width=True):
                    if p1 != p2:
                        st.error("Mật khẩu xác nhận không khớp.")
                    else:
                        try:
                            svc.create_user(SessionFactory, u, p1, fn, "", "admin")
                            st.success("Đã tạo tài khoản Admin.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))
        return

    st.session_state.setdefault("login_role_card", "admin")
    col_brand, col_form = st.columns([45, 55], gap="large")

    with col_brand:
        hero_uri = svc.login_hero_uri()
        st.markdown(
            f"<div style='border-radius:18px;overflow:hidden;box-shadow:0 12px 32px rgba(20,43,70,0.16);border:1px solid #E8CB91'>"
            f"<img src='{hero_uri}' style='width:100%;display:block;object-fit:cover'/></div>",
            unsafe_allow_html=True,
        )

    with col_form, st.container(border=True):
        st.markdown(
            f"<div style='text-align:center;margin-top:4px;margin-bottom:16px'>"
            f"{LEAF_SVG}"
            f"<h1 style='margin:6px 0 4px 0;font-size:32px'>Đăng nhập hệ thống</h1>"
            f"<div style='color:#81796D;font-size:13px'>Vui lòng chọn tài khoản và nhập thông tin để tiếp tục</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        rc1, rc2 = st.columns(2, gap="small")
        is_adm = st.session_state["login_role_card"] == "admin"
        if rc1.button(
            "Admin\nQuản lý toàn hệ thống",
            key="rc_admin",
            icon=":material/storefront:",
            type="primary" if is_adm else "secondary",
            use_container_width=True,
        ):
            st.session_state["login_role_card"] = "admin"
            st.rerun()
        if rc2.button(
            "Nhân viên\nBán hàng và tạo hóa đơn",
            key="rc_staff",
            icon=":material/group:",
            type="primary" if not is_adm else "secondary",
            use_container_width=True,
        ):
            st.session_state["login_role_card"] = "staff"
            st.rerun()

        show_pw = st.toggle("Hiện mật khẩu", value=False)
        with st.form("login_form"):
            uname = st.text_input("Tên đăng nhập", placeholder="Nhập tên đăng nhập...")
            pwd = st.text_input("Mật khẩu", type="default" if show_pw else "password", placeholder="Nhập mật khẩu...")
            c_rem, c_fg = st.columns(2)
            remember_me = c_rem.checkbox("Ghi nhớ đăng nhập", value=True)
            c_fg.markdown("<div style='text-align:right;font-size:12px;color:#B38A50;padding-top:6px'>Quên mật khẩu? Liên hệ Admin</div>", unsafe_allow_html=True)

            if st.form_submit_button("Đăng nhập  →", type="primary", use_container_width=True):
                try:
                    auth = svc.authenticate(SessionFactory, uname, pwd)
                    if not auth:
                        st.error("Sai tên đăng nhập, mật khẩu hoặc tài khoản đã bị khóa.")
                    else:
                        token = svc.create_session_token(SessionFactory, auth["id"], remember_me=remember_me)
                        st.session_state["user"] = auth
                        st.session_state["session_token"] = token
                        st.query_params["session"] = token
                        st.query_params["page"] = "pos"
                        st.success("Đăng nhập thành công.")
                        st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        st.markdown("<hr style='border:none;border-top:1px solid #E7E1D7;margin:16px 0'>", unsafe_allow_html=True)
        f1, f2, f3 = st.columns(3)
        f1.markdown("<div style='text-align:center'><strong style='font-size:13px'>Bán hàng nhanh</strong><br><span style='font-size:11px;color:#81796D'>Tính bill, in hóa đơn</span></div>", unsafe_allow_html=True)
        f2.markdown("<div style='text-align:center'><strong style='font-size:13px'>Quản lý doanh thu</strong><br><span style='font-size:11px;color:#81796D'>Thống kê, báo cáo</span></div>", unsafe_allow_html=True)
        f3.markdown("<div style='text-align:center'><strong style='font-size:13px'>Quản lý sản phẩm</strong><br><span style='font-size:11px;color:#81796D'>Menu, giá, tồn kho</span></div>", unsafe_allow_html=True)


@st.dialog("Tùy chỉnh đồ uống")
def _customize_dialog(product: dict, toppings: list[dict]) -> None:
    c1, c2 = st.columns([1, 2])
    img_uri = svc.image_data_uri(product.get("image_url"), product["name"])
    c1.markdown(
        f"<div style='border-radius:12px;overflow:hidden;border:1px solid #E7E1D7'>"
        f"<img src='{img_uri}' style='width:100%;aspect-ratio:1/1;object-fit:cover;display:block'/></div>",
        unsafe_allow_html=True,
    )
    c2.markdown(f"### {product['name']}")
    c2.caption(product["description"])
    c2.markdown(f"Giá cơ bản: **{svc.money(product['base_price'])}**")

    size_map = {s["size_name"]: s["additional_price"] for s in product["sizes"]}
    size_name = st.radio(
        "Size",
        list(size_map.keys()),
        index=1 if "M" in size_map else 0,
        horizontal=True,
        format_func=lambda s: f"{s} (+{svc.money(size_map[s])})" if size_map[s] > 0 else s,
    )

    cs, ci = st.columns(2)
    sugar = cs.selectbox("Mức đường", svc.SUGAR_LEVELS, index=3)
    ice = ci.selectbox("Mức đá", svc.ICE_LEVELS, index=1)

    top_map = {t["id"]: t for t in toppings}
    selected_top_ids = st.multiselect(
        "Topping",
        list(top_map.keys()),
        format_func=lambda tid: f"{top_map[tid]['name']} (+{svc.money(top_map[tid]['price'])})",
    )
    if selected_top_ids:
        t_html = "<div style='display:flex;gap:10px;flex-wrap:wrap;margin:6px 0'>"
        for tid in selected_top_ids[:6]:
            t_uri = svc.image_data_uri(top_map[tid]["image_url"], top_map[tid]["name"])
            t_html += (
                f"<div style='text-align:center;font-size:11px;color:#81796D'>"
                f"<img src='{t_uri}' style='width:44px;height:44px;border-radius:50%;object-fit:cover;border:1px solid #E7E1D7;display:block;margin:0 auto 2px auto'/>"
                f"{top_map[tid]['name']}</div>"
            )
        t_html += "</div>"
        st.markdown(t_html, unsafe_allow_html=True)

    qty = _parse_vnd_int(st.text_input("Số lượng", value="1"), 1)
    qty = max(1, min(99, qty))
    unit_price = product["base_price"] + size_map[size_name] + sum(top_map[tid]["price"] for tid in selected_top_ids)
    st.info(f"Đơn giá: **{svc.money(unit_price)}** | Thành tiền: **{svc.money(unit_price * qty)}**")

    if st.button("Thêm vào hóa đơn", type="primary", use_container_width=True):
        s_ids = sorted(selected_top_ids)
        cart = st.session_state.setdefault("cart", [])
        for it in cart:
            if (it["product_id"], it["size_name"], it["sugar_level"], it["ice_level"], it["topping_ids"]) == (
                product["id"], size_name, sugar, ice, s_ids
            ):
                it["quantity"] += qty
                it["line_total"] = it["unit_price"] * it["quantity"]
                break
        else:
            cart.append({
                "product_id": product["id"],
                "product_name": product["name"],
                "image_url": product["image_url"],
                "size_name": size_name,
                "sugar_level": sugar,
                "ice_level": ice,
                "topping_ids": s_ids,
                "topping_names": [top_map[tid]["name"] for tid in s_ids],
                "unit_price": unit_price,
                "quantity": qty,
                "line_total": unit_price * qty,
            })
        st.rerun()


def render_pos_page(SessionFactory: sessionmaker, user: dict) -> None:
    st.session_state.setdefault("cart", [])
    st.session_state.setdefault("favorites", set())
    st.session_state.setdefault("pos_idem", secrets.token_hex(12))
    st.session_state.setdefault("pos_order_type", "Tại quầy")
    st.session_state.setdefault("pos_pay_method", "Tiền mặt")
    st.session_state.setdefault("pos_cat", "Tất cả")

    with SessionFactory() as db:
        cats = [c.name for c in db.scalars(select(Category).where(Category.is_active == True).order_by(Category.id)).all()]
        prods = db.scalars(
            select(Product).options(selectinload(Product.category), selectinload(Product.sizes)).order_by(Product.is_active.desc(), Product.id)
        ).all()
        tops = db.scalars(select(Topping).where(Topping.is_active == True).order_by(Topping.id)).all()

    prod_dicts = [
        {
            "id": p.id, "sku": p.sku, "name": p.name, "description": p.description,
            "image_url": p.image_url, "base_price": p.base_price, "is_active": p.is_active,
            "is_featured": p.is_featured, "is_new": p.is_new, "category_name": p.category.name,
            "sizes": [{"size_name": s.size_name, "additional_price": s.additional_price} for s in p.sizes] or [{"size_name": "S", "additional_price": 0}, {"size_name": "M", "additional_price": 5000}, {"size_name": "L", "additional_price": 12000}],
        }
        for p in prods
    ]
    top_dicts = [{"id": t.id, "name": t.name, "price": t.price, "image_url": t.image_url} for t in tops]
    cart = st.session_state["cart"]
    favs = st.session_state["favorites"]

    col_prod, col_cart = st.columns([2.95, 2.05], gap="large")

    # Left: Hero Banner + Category Pills (2 clean rows, full names) + 4-Col Product Grid
    with col_prod:
        banner_uri = svc.hero_banner_uri()
        st.markdown(
            f"<div style='border-radius:16px;overflow:hidden;margin-bottom:12px;box-shadow:0 6px 18px rgba(20,43,70,0.08)'>"
            f"<img src='{banner_uri}' style='width:100%;display:block;object-fit:cover'/></div>",
            unsafe_allow_html=True,
        )

        cat_list = ["Tất cả"] + cats
        for row_start in range(0, len(cat_list), 4):
            chunk = cat_list[row_start : row_start + 4]
            cat_cols = st.columns(4, gap="small")
            for idx, cname in enumerate(chunk):
                if cat_cols[idx].button(
                    cname,
                    key=f"cat_pill_{row_start + idx}",
                    type="primary" if st.session_state["pos_cat"] == cname else "secondary",
                    use_container_width=True,
                ):
                    st.session_state["pos_cat"] = cname
                    st.session_state["pos_page"] = 1
                    st.rerun()

        search_q = st.text_input("Tìm kiếm", placeholder="Tìm tên đồ uống hoặc mã SKU...", label_visibility="collapsed")

        sel_cat = st.session_state["pos_cat"]
        filtered = [
            p for p in prod_dicts
            if (sel_cat == "Tất cả" or p["category_name"] == sel_cat)
            and (not search_q.strip() or search_q.strip().lower() in p["name"].lower() or search_q.strip().lower() in p["sku"].lower())
        ]

        page_size = 8
        total_pages = max(1, math.ceil(len(filtered) / page_size))
        cur_page = min(total_pages, st.session_state.get("pos_page", 1))
        page_items = filtered[(cur_page - 1) * page_size : cur_page * page_size]

        if not page_items:
            st.info("Không tìm thấy sản phẩm phù hợp.")
        else:
            for rs in range(0, len(page_items), 4):
                cols = st.columns(4, gap="small")
                for idx, prod in enumerate(page_items[rs : rs + 4]):
                    with cols[idx], st.container(border=True):
                        p_uri = svc.image_data_uri(prod["image_url"], prod["name"])
                        badge_html = ""
                        if not prod["is_active"]:
                            badge_html = "<span class='prod-badge-overlay prod-badge-off'>Tạm hết</span>"
                        elif prod["is_featured"]:
                            badge_html = "<span class='prod-badge-overlay'>Bán chạy</span>"
                        elif prod["is_new"]:
                            badge_html = "<span class='prod-badge-overlay prod-badge-new'>Mới</span>"

                        fav_mark = "♥" if prod["id"] in favs else ""
                        st.markdown(
                            f"<div class='prod-img-wrap'>"
                            f"<img src='{p_uri}' alt='{prod['name']}'/>"
                            f"{badge_html}"
                            f"</div>"
                            f"<div class='prod-name'>{prod['name']} {fav_mark}</div>"
                            f"<div class='prod-price'>{svc.money(prod['base_price'])}</div>",
                            unsafe_allow_html=True,
                        )
                        if st.button("+ Chọn", key=f"add_pos_{prod['id']}", type="primary", disabled=not prod["is_active"], use_container_width=True):
                            _customize_dialog(prod, top_dicts)

            if total_pages > 1:
                p1, p2, p3 = st.columns([1, 2, 1])
                if p1.button("Trang trước", disabled=cur_page <= 1, use_container_width=True):
                    st.session_state["pos_page"] = cur_page - 1; st.rerun()
                p2.markdown(f"<div style='text-align:center;padding-top:6px'>Trang {cur_page}/{total_pages}</div>", unsafe_allow_html=True)
                if p3.button("Trang sau", disabled=cur_page >= total_pages, use_container_width=True):
                    st.session_state["pos_page"] = cur_page + 1; st.rerun()

    # Right: Hóa đơn & Thanh toán
    with col_cart, st.container(border=True):
        h1, h2 = st.columns([1.2, 1])
        h1.markdown("<h3 style='margin:0;white-space:nowrap'>Hóa đơn mới</h3>", unsafe_allow_html=True)
        h2.markdown(f"<div style='text-align:right;color:#81796D;font-size:12px;padding-top:6px;white-space:nowrap'>{now_vn().strftime('%d/%m/%Y · %H:%M')}</div>", unsafe_allow_html=True)
        cust_name = st.text_input("Khách hàng", value="Khách lẻ", label_visibility="collapsed", placeholder="Tên khách hàng...")

        ot_cols = st.columns(3, gap="small")
        for i, ot in enumerate(svc.ORDER_TYPES):
            if ot_cols[i].button(
                ot,
                key=f"ot_{ot}",
                type="primary" if st.session_state["pos_order_type"] == ot else "secondary",
                use_container_width=True,
            ):
                st.session_state["pos_order_type"] = ot
                st.rerun()

        st.divider()
        if not cart:
            st.caption("Giỏ hàng đang trống. Chọn món bên trái để thêm.")
        else:
            for i, it in enumerate(cart):
                ct, cd, cp = st.columns([0.9, 3.2, 1.4], vertical_alignment="center")
                c_uri = svc.image_data_uri(it.get("image_url"), it["product_name"])
                ct.markdown(
                    f"<img src='{c_uri}' style='width:46px;height:46px;border-radius:8px;object-fit:cover;border:1px solid #E7E1D7;display:block'/>",
                    unsafe_allow_html=True,
                )
                tp = f"<br>Topping: {', '.join(it['topping_names'])}" if it["topping_names"] else ""
                cd.markdown(
                    f"**{it['product_name']}** ({it['size_name']})<br>"
                    f"<span style='font-size:11px;color:#81796D'>{it['sugar_level']} đường · {it['ice_level']}{tp}</span>",
                    unsafe_allow_html=True,
                )
                cp.markdown(f"<div style='text-align:right;font-weight:700;font-size:13px;color:#142B46;white-space:nowrap'>{svc.money(it['line_total'])}</div>", unsafe_allow_html=True)

                b_m, b_q, b_p, b_x = st.columns([1, 1, 1, 1.3], gap="small")
                if b_m.button("−", key=f"cm_{i}", use_container_width=True):
                    it["quantity"] -= 1
                    if it["quantity"] <= 0:
                        cart.pop(i)
                    else:
                        it["line_total"] = it["unit_price"] * it["quantity"]
                    st.rerun()
                b_q.markdown(f"<div style='text-align:center;padding-top:6px;font-weight:700'>{it['quantity']}</div>", unsafe_allow_html=True)
                if b_p.button("+", key=f"cp_{i}", use_container_width=True):
                    it["quantity"] += 1
                    it["line_total"] = it["unit_price"] * it["quantity"]
                    st.rerun()
                if b_x.button("Xóa", key=f"cx_{i}", use_container_width=True):
                    cart.pop(i)
                    st.rerun()

        st.divider()
        c_d1, c_d2 = st.columns([1.2, 1.6], vertical_alignment="center")
        c_d1.markdown("<span style='font-size:13px'>Giảm giá (đ)</span>", unsafe_allow_html=True)
        disc = _parse_vnd_int(c_d2.text_input("Giảm giá (đ)", value="0", label_visibility="collapsed"), 0)

        fee = 0
        if st.session_state["pos_order_type"] == "Giao hàng":
            c_f1, c_f2 = st.columns([1.2, 1.6], vertical_alignment="center")
            c_f1.markdown("<span style='font-size:13px'>Phí giao hàng (đ)</span>", unsafe_allow_html=True)
            fee = _parse_vnd_int(c_f2.text_input("Phí giao hàng (đ)", value="15000", label_visibility="collapsed"), 0)

        pm_cols = st.columns([1.05, 1.45, 0.75], gap="small")
        for i, pm in enumerate(svc.PAYMENT_METHODS):
            if pm_cols[i].button(
                pm,
                key=f"pm_{pm}",
                type="primary" if st.session_state["pos_pay_method"] == pm else "secondary",
                use_container_width=True,
            ):
                st.session_state["pos_pay_method"] = pm
                st.rerun()

        pm = st.session_state["pos_pay_method"]
        store_cfg = svc.get_store_settings(SessionFactory)
        pre = svc.calc_bill_totals([i["line_total"] for i in cart], disc, fee, 0, pm)
        tendered = 0
        if pm == "Tiền mặt" and pre["total"] > 0:
            c_t1, c_t2 = st.columns([1.2, 1.6], vertical_alignment="center")
            c_t1.markdown("<span style='font-size:13px'>Khách đưa (đ)</span>", unsafe_allow_html=True)
            tendered = _parse_vnd_int(
                c_t2.text_input("Tiền khách đưa (đ)", value=str(pre["total"]), label_visibility="collapsed"),
                pre["total"],
            )

        tot = svc.calc_bill_totals([i["line_total"] for i in cart], disc, fee, tendered, pm)

        if pm == "Chuyển khoản":
            if store_cfg.get("bank_qr_image_url"):
                qr_uri = svc.image_data_uri(store_cfg["bank_qr_image_url"], "QR")
            else:
                qr_payload = svc.build_vietqr_payload(
                    store_cfg.get("bank_bin", "970436"),
                    store_cfg.get("account_number", "1058815854"),
                    tot["total"],
                    "ATELIER TEA",
                )
                qr_uri = svc.generate_qr_data_uri(qr_payload, size=168)

            st.markdown(
                f"<div style='background:#FAF9F6;border:1px solid #E8CB91;border-radius:12px;padding:10px;margin:8px 0;text-align:center'>"
                f"<div style='font-size:12px;font-weight:700;color:#142B46;margin-bottom:6px'>QUÉT MÃ VIETQR THANH TOÁN</div>"
                f"<img src='{qr_uri}' style='width:160px;height:160px;object-fit:contain;border-radius:8px;background:#FFF;padding:4px;border:1px solid #E7E1D7;display:block;margin:0 auto 6px auto'/>"
                f"<div style='font-size:12px;line-height:1.5;color:#142B46'>"
                f"<strong>{store_cfg.get('bank_name', '')}</strong> · Napas 247<br>"
                f"STK: <strong style='color:#B38A50'>{store_cfg.get('account_number', '')}</strong><br>"
                f"Chủ TK: <strong>{store_cfg.get('account_holder', '')}</strong><br>"
                f"Số tiền (tự điền trên QR): <strong style='color:#2D9468'>{svc.money(tot['total'])}</strong>"
                f"</div></div>",
                unsafe_allow_html=True,
            )

        st.markdown(
            f"<div style='display:flex;justify-content:space-between;font-size:14px;margin-top:8px'><span>Tạm tính</span><strong>{svc.money(tot['subtotal'])}</strong></div>"
            f"<div style='display:flex;justify-content:space-between;font-size:14px;margin-top:4px'><span>Giảm giá</span><span>-{svc.money(tot['discount'])}</span></div>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;margin:10px 0'>"
            f"<span style='font-size:16px;font-weight:700'>Tổng thanh toán</span>"
            f"<span style='font-size:22px;font-weight:700;color:#B38A50'>{svc.money(tot['total'])}</span></div>",
            unsafe_allow_html=True,
        )
        if pm == "Tiền mặt" and tot["total"] > 0:
            if tot["shortfall"] > 0:
                st.error(f"Còn thiếu {svc.money(tot['shortfall'])}")
            else:
                st.caption(f"Tiền thừa trả khách: **{svc.money(tot['change_amount'])}**")

        note = st.text_input("Ghi chú đơn", placeholder="Ghi chú chung cho hóa đơn...")
        if st.button(f"Thanh toán  {svc.money(tot['total'])}  →", type="primary", disabled=not cart or (pm == "Tiền mặt" and tot["shortfall"] > 0), use_container_width=True):
            try:
                order = svc.create_order(
                    SessionFactory, user, cart,
                    order_type=st.session_state["pos_order_type"],
                    payment_method=pm,
                    amount_tendered=tendered,
                    discount=disc,
                    delivery_fee=fee,
                    customer_name=cust_name,
                    note=note,
                    idempotency_key=st.session_state["pos_idem"],
                )
                pdf_path = svc.generate_receipt_pdf(order, amount_tendered=tendered, store_settings=store_cfg)
                print_html = svc.build_printable_receipt_html(order, store_cfg, amount_tendered=tendered)
                st.session_state["last_receipt"] = {
                    "code": order.order_code,
                    "bytes": pdf_path.read_bytes(),
                    "name": pdf_path.name,
                    "html": print_html,
                }
                st.session_state["cart"] = []
                st.session_state["pos_idem"] = secrets.token_hex(12)
                st.rerun()
            except Exception as exc:
                st.error(f"Lỗi thanh toán: {exc}")

        if "last_receipt" in st.session_state:
            lr = st.session_state["last_receipt"]
            st.success(f"Thanh toán thành công hóa đơn {lr['code']}")
            st.download_button(f"Tải PDF có mã vạch ({lr['name']})", lr["bytes"], lr["name"], "application/pdf", use_container_width=True)
            with st.expander("In hóa đơn & Mã vạch (Barcode)", expanded=True):
                components.html(lr["html"], height=520, scrolling=True)


def render_orders_page(SessionFactory: sessionmaker, user: dict) -> None:
    st.title("Quản lý Hóa đơn")
    c1, c2, c3, c4 = st.columns([1.4, 1, 1, 1.2])
    q_code = c1.text_input("Tìm mã hóa đơn", placeholder="VD: AT-2026...")
    sd = c2.date_input("Từ ngày", date.today() - timedelta(days=30))
    ed = c3.date_input("Đến ngày", date.today())
    pm_filter = c4.selectbox("Thanh toán", ["Tất cả"] + svc.PAYMENT_METHODS)

    with SessionFactory() as db:
        stmt = select(Order).options(selectinload(Order.items).selectinload(OrderItem.toppings)).order_by(Order.id.desc())
        if user["role"] != "admin":
            stmt = stmt.where(Order.staff_id == user["id"])
        orders = db.scalars(stmt).all()

    filtered = [
        o for o in orders
        if sd <= o.created_at.date() <= ed
        and (not q_code.strip() or q_code.strip().upper() in o.order_code.upper())
        and (pm_filter == "Tất cả" or o.payment_method == pm_filter)
    ]

    if not filtered:
        st.info("Không có hóa đơn phù hợp.")
        return

    st.dataframe(
        [
            {
                "Mã hóa đơn": o.order_code,
                "Thời gian": o.created_at.strftime("%d/%m/%Y %H:%M"),
                "Nhân viên": o.staff_name_snapshot,
                "Khách hàng": o.customer_name,
                "Tổng tiền": svc.money(o.total),
                "Thanh toán": o.payment_method,
                "Trạng thái": o.order_status,
            }
            for o in filtered
        ],
        use_container_width=True,
        hide_index=True,
    )

    sel_id = st.selectbox("Xem chi tiết hóa đơn", [o.id for o in filtered], format_func=lambda oid: next(o.order_code for o in filtered if o.id == oid))
    sel = next(o for o in filtered if o.id == sel_id)
    store_cfg = svc.get_store_settings(SessionFactory)
    with st.container(border=True):
        c_det, c_bill = st.columns([1.3, 1], gap="large")
        with c_det:
            st.subheader(f"Hóa đơn {sel.order_code} — {sel.order_status}")
            if sel.cancel_reason:
                st.warning(f"Lý do hủy: {sel.cancel_reason} (bởi {sel.cancelled_by})")
            for it in sel.items:
                tops = ", ".join(t.topping_name_snapshot for t in it.toppings)
                st.write(f"- **{it.product_name_snapshot} ({it.size_name})** · Đường {it.sugar_level} · Đá {it.ice_level}" + (f" · Topping: {tops}" if tops else "") + f" — {it.quantity} × = **{svc.money(it.line_total)}**")
            pdf_p = svc.generate_receipt_pdf(sel, store_settings=store_cfg)
            st.download_button(f"Tải PDF có mã vạch ({pdf_p.name})", pdf_p.read_bytes(), pdf_p.name, "application/pdf", type="primary")

            if user["role"] == "admin" and sel.order_status != "Đã hủy":
                with st.form(f"cancel_f_{sel.id}"):
                    reason = st.text_input("Lý do hủy hóa đơn")
                    if st.form_submit_button("Hủy hóa đơn"):
                        try:
                            svc.cancel_order(SessionFactory, sel.id, reason, user)
                            st.success("Đã hủy hóa đơn."); st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        with c_bill:
            st.markdown("**Xem trước & In hóa đơn (Mã vạch Barcode)**")
            components.html(svc.build_printable_receipt_html(sel, store_cfg), height=540, scrolling=True)


def render_revenue_page(SessionFactory: sessionmaker, user: dict) -> None:
    svc.require_admin(SessionFactory, user)
    st.title("Admin Dashboard & Báo cáo Doanh thu")

    c1, c2, c3 = st.columns([1.4, 1, 1])
    preset = c1.selectbox("Bộ lọc nhanh", ["Hôm nay", "Hôm qua", "7 ngày", "30 ngày", "Tháng này", "Tùy chọn"], index=3)
    today = date.today()
    if preset == "Hôm nay": sd, ed = today, today
    elif preset == "Hôm qua": sd, ed = today - timedelta(days=1), today - timedelta(days=1)
    elif preset == "7 ngày": sd, ed = today - timedelta(days=6), today
    elif preset == "30 ngày": sd, ed = today - timedelta(days=29), today
    elif preset == "Tháng này": sd, ed = today.replace(day=1), today
    else:
        sd = c2.date_input("Từ ngày", today - timedelta(days=29))
        ed = c3.date_input("Đến ngày", today)

    bundle = svc.get_dashboard_analytics(SessionFactory, user, sd, ed)
    k = bundle["kpis"]
    r1 = st.columns(4)
    for col, (lbl, val) in zip(r1, [("Doanh thu hôm nay", svc.money(k["today_revenue"])), ("Doanh thu tháng", svc.money(k["month_revenue"])), ("Tổng hóa đơn", str(k["total_orders"])), ("Sản phẩm đã bán", str(k["total_cups"]))]):
        col.markdown(f"<div class='kpi-card'><div class='kpi-label'>{lbl}</div><div class='kpi-value'>{val}</div></div>", unsafe_allow_html=True)
    r2 = st.columns(3)
    for col, (lbl, val) in zip(r2, [("Giá trị HĐ trung bình", svc.money(k["avg_order"])), ("Tổng giảm giá", svc.money(k["total_discount"])), ("Tổng đơn hủy", str(k["total_cancelled"]))]):
        col.markdown(f"<div class='kpi-card'><div class='kpi-label'>{lbl}</div><div class='kpi-value'>{val}</div></div>", unsafe_allow_html=True)

    odf, idf = bundle["orders_df"], bundle["items_df"]
    if not odf.empty:
        c_ch1, c_ch2 = st.columns(2)
        c_ch1.plotly_chart(px.bar(odf.groupby("day", as_index=False)["total"].sum(), x="day", y="total", title="Doanh thu theo ngày", color_discrete_sequence=["#142B46"]), use_container_width=True)
        c_ch2.plotly_chart(px.pie(odf.groupby("payment_method", as_index=False)["total"].sum(), names="payment_method", values="total", hole=0.45, title="Phương thức thanh toán", color_discrete_sequence=["#142B46", "#B38A50", "#203B57"]), use_container_width=True)
    if not idf.empty:
        c_ch3, c_ch4 = st.columns(2)
        top_p = idf.groupby("product_name", as_index=False)["quantity"].sum().sort_values("quantity", ascending=False).head(10)
        c_ch3.plotly_chart(px.bar(top_p, x="quantity", y="product_name", orientation="h", title="Top sản phẩm bán chạy", color_discrete_sequence=["#B38A50"]), use_container_width=True)
        c_ch4.plotly_chart(px.pie(idf.groupby("category", as_index=False)["line_total"].sum(), names="category", values="line_total", hole=0.45, title="Doanh thu theo danh mục", color_discrete_sequence=["#142B46", "#B38A50", "#E8CB91", "#203B57"]), use_container_width=True)

    c_ex, c_bk = st.columns(2)
    c_ex.download_button("Xuất Excel (.xlsx)", svc.export_excel_report(bundle), f"AtelierTea_Report_{sd}_{ed}.xlsx", use_container_width=True, type="primary")
    if c_bk.button("Sao lưu SQLite ngay", use_container_width=True):
        try:
            p = svc.backup_sqlite_db()
            st.download_button(f"Tải backup ({p.name})", p.read_bytes(), p.name)
        except Exception as exc:
            st.info(f"Backup SQLite chỉ áp dụng khi chạy local SQLite: {exc}")


def render_products_page(SessionFactory: sessionmaker, user: dict) -> None:
    admin = svc.require_admin(SessionFactory, user)
    st.title("Quản lý Sản phẩm, Topping & Công thức")
    t_prod, t_top, t_rec = st.tabs(["Sản phẩm", "Topping", "Định lượng công thức"])

    with t_prod:
        with SessionFactory() as db:
            cats = db.scalars(select(Category).order_by(Category.id)).all()
            prods = db.scalars(select(Product).options(selectinload(Product.category)).order_by(Product.id.desc())).all()
        with st.expander("Thêm sản phẩm mới"):
            with st.form("add_p_form", clear_on_submit=True):
                cm = {c.id: c.name for c in cats}
                sku, name = st.text_input("SKU"), st.text_input("Tên sản phẩm")
                cid = st.selectbox("Danh mục", list(cm), format_func=lambda i: cm[i])
                bp = _parse_vnd_int(st.text_input("Giá bán (đ)", value="45000"), 45000)
                cp = _parse_vnd_int(st.text_input("Giá vốn (đ)", value="16000"), 16000)
                desc = st.text_input("Mô tả")
                up = st.file_uploader("Ảnh sản phẩm", type=["png", "jpg", "jpeg", "webp"])
                if st.form_submit_button("Lưu sản phẩm", type="primary") and sku.strip() and name.strip():
                    img_url = svc.save_uploaded_image(up.name, up.getvalue()) if up else ""
                    with SessionFactory() as db:
                        p = Product(category_id=cid, sku=sku.strip().upper(), name=name.strip(), description=desc.strip(), image_url=img_url, base_price=bp, cost_price=cp, is_active=True)
                        p.sizes = [ProductSize(size_name="S", additional_price=0), ProductSize(size_name="M", additional_price=5000), ProductSize(size_name="L", additional_price=12000)]
                        db.add(p)
                        db.commit()
                    svc.log_audit(SessionFactory, admin["id"], "CREATE_PRODUCT", "product", sku.strip(), f"Thêm {name.strip()}")
                    st.rerun()

        if prods:
            with st.expander("Chỉnh sửa giá & thông tin sản phẩm"):
                pm_edit = {p.id: p for p in prods}
                eid = st.selectbox("Chọn sản phẩm sửa", list(pm_edit), format_func=lambda pid: f"[{pm_edit[pid].sku}] {pm_edit[pid].name} — {svc.money(pm_edit[pid].base_price)}")
                ep = pm_edit[eid]
                with st.form("edit_p_form"):
                    cm = {c.id: c.name for c in cats}
                    en = st.text_input("Tên sản phẩm", value=ep.name)
                    ec = st.selectbox("Danh mục", list(cm), index=list(cm).index(ep.category_id) if ep.category_id in cm else 0, format_func=lambda i: cm[i])
                    ebp = _parse_vnd_int(st.text_input("Giá bán (đ)", value=str(ep.base_price)), ep.base_price)
                    ecp = _parse_vnd_int(st.text_input("Giá vốn (đ)", value=str(ep.cost_price)), ep.cost_price)
                    ef, enew = st.checkbox("Nhãn Bán chạy", value=ep.is_featured), st.checkbox("Nhãn Mới", value=ep.is_new)
                    eup = st.file_uploader("Thay ảnh mới", type=["png", "jpg", "jpeg", "webp"], key="edit_p_img")
                    if st.form_submit_button("Cập nhật sản phẩm", type="primary"):
                        new_img = svc.save_uploaded_image(eup.name, eup.getvalue()) if eup else ep.image_url
                        with SessionFactory() as db:
                            obj = db.get(Product, ep.id)
                            obj.name, obj.category_id, obj.base_price, obj.cost_price = en.strip(), ec, ebp, ecp
                            obj.is_featured, obj.is_new, obj.image_url = ef, enew, new_img
                            db.commit()
                        svc.log_audit(SessionFactory, admin["id"], "UPDATE_PRODUCT", "product", str(ep.id), f"Cập nhật {en.strip()} ({svc.money(ebp)})")
                        st.success("Đã cập nhật sản phẩm."); st.rerun()

        for p in prods:
            c1, c2, c3, c4 = st.columns([3, 1.5, 1.5, 1.5])
            c1.write(f"**{p.name}** (`{p.sku}` · {p.category.name})")
            c2.write(svc.money(p.base_price))
            c3.write("Đang bán" if p.is_active else "Ngừng bán")
            if c4.button("Bật / Tắt", key=f"tog_p_{p.id}"):
                with SessionFactory() as db:
                    obj = db.get(Product, p.id)
                    obj.is_active = not obj.is_active
                    db.commit()
                st.rerun()

    with t_top:
        with SessionFactory() as db:
            tops = db.scalars(select(Topping).order_by(Topping.id)).all()
        for t in tops:
            c1, c2, c3 = st.columns([3, 2, 1.5])
            c1.write(f"**{t.name}**"); c2.write(svc.money(t.price))
            if c3.button("Bật / Tắt", key=f"tog_t_{t.id}"):
                with SessionFactory() as db:
                    obj = db.get(Topping, t.id)
                    obj.is_active = not obj.is_active
                    db.commit()
                st.rerun()

    with t_rec:
        st.caption("Thiết lập định lượng nguyên liệu để hệ thống tự động trừ kho khi thanh toán thành công.")
        with SessionFactory() as db:
            prods = db.scalars(select(Product).order_by(Product.name)).all()
            invs = db.scalars(select(Inventory).order_by(Inventory.ingredient_name)).all()
            recs = db.scalars(select(ProductRecipe)).all()
        pm, im = {p.id: p.name for p in prods}, {i.id: f"{i.ingredient_name} ({i.unit})" for i in invs}
        with st.form("add_rec"):
            sp = st.selectbox("Sản phẩm", list(pm), format_func=lambda x: pm[x])
            si = st.selectbox("Nguyên liệu", list(im), format_func=lambda x: im[x])
            qty_req_raw = st.text_input("Định lượng mỗi ly", value="20")
            try:
                qty_req = max(0.1, float(qty_req_raw.replace(",", ".")))
            except ValueError:
                qty_req = 20.0
            if st.form_submit_button("Lưu định lượng", type="primary"):
                with SessionFactory() as db:
                    db.add(ProductRecipe(product_id=sp, inventory_id=si, quantity_required=qty_req))
                    db.commit()
                st.success("Đã lưu công thức."); st.rerun()
        if recs:
            st.dataframe([{"Sản phẩm": pm.get(r.product_id, ""), "Nguyên liệu": im.get(r.inventory_id, ""), "Định lượng": r.quantity_required} for r in recs], use_container_width=True, hide_index=True)


def render_inventory_page(SessionFactory: sessionmaker, user: dict) -> None:
    admin = svc.require_admin(SessionFactory, user)
    st.title("Quản lý Tồn kho nguyên liệu")
    with SessionFactory() as db:
        invs = db.scalars(select(Inventory).order_by(Inventory.id)).all()
        txs = db.scalars(select(InventoryTransaction).order_by(InventoryTransaction.id.desc()).limit(50)).all()

    low = [i for i in invs if i.quantity <= i.minimum_quantity]
    if low:
        st.warning("Nguyên liệu sắp hết: " + ", ".join(f"{i.ingredient_name} ({i.quantity:g} {i.unit})" for i in low))

    st.dataframe([{"Nguyên liệu": i.ingredient_name, "Đơn vị": i.unit, "Tồn hiện tại": i.quantity, "Tối thiểu": i.minimum_quantity, "Trạng thái": "Sắp hết" if i.quantity <= i.minimum_quantity else "Đủ"} for i in invs], use_container_width=True, hide_index=True)

    im = {i.id: f"{i.ingredient_name} ({i.unit})" for i in invs}
    with st.form("inv_tx_form"):
        c1, c2, c3 = st.columns(3)
        iid = c1.selectbox("Nguyên liệu", list(im), format_func=lambda x: im[x])
        tx_type = c2.selectbox("Giao dịch", ["IN", "OUT", "ADJUST"], format_func=lambda t: {"IN": "Nhập kho", "OUT": "Xuất kho", "ADJUST": "Điều chỉnh"}[t])
        qty_raw = c3.text_input("Số lượng", value="100")
        try:
            qty = max(0.0, float(qty_raw.replace(",", ".")))
        except ValueError:
            qty = 0.0
        note = st.text_input("Ghi chú")
        if st.form_submit_button("Cập nhật kho", type="primary"):
            with SessionFactory() as db:
                obj = db.get(Inventory, iid)
                delta = qty if tx_type == "IN" else (-qty if tx_type == "OUT" else qty - obj.quantity)
                obj.quantity = max(0.0, obj.quantity + delta)
                db.add(InventoryTransaction(inventory_id=iid, transaction_type=tx_type, quantity=delta, note=note, created_by=admin["full_name"]))
                db.commit()
            st.success("Đã cập nhật kho."); st.rerun()

    if txs:
        st.subheader("Lịch sử giao dịch kho")
        st.dataframe([{"Nguyên liệu": im.get(t.inventory_id, ""), "Loại": t.transaction_type, "Thay đổi": t.quantity, "Người tạo": t.created_by, "Ghi chú": t.note, "Thời gian": t.created_at.strftime("%d/%m/%Y %H:%M")} for t in txs], use_container_width=True, hide_index=True)


def render_employees_page(SessionFactory: sessionmaker, user: dict) -> None:
    admin = svc.require_admin(SessionFactory, user)
    st.title("Quản lý Nhân viên, Cửa hàng & Nhật ký")
    t1, t2, t3 = st.tabs(["Tài khoản nhân viên", "Cửa hàng & Ngân hàng QR", "Nhật ký hoạt động"])
    with t1:
        with st.expander("Tạo tài khoản mới"):
            with st.form("emp_create", clear_on_submit=True):
                u, fn, ph = st.text_input("Tên đăng nhập"), st.text_input("Họ tên"), st.text_input("Số điện thoại")
                rl = st.selectbox("Vai trò", ["staff", "admin"], format_func=lambda r: svc.ROLE_LABELS[r])
                pw = st.text_input("Mật khẩu (>=6 ký tự)", type="password")
                if st.form_submit_button("Tạo tài khoản", type="primary"):
                    try:
                        svc.create_user(SessionFactory, u, pw, fn, ph, rl, actor=admin)
                        st.success("Đã tạo tài khoản."); st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
        with SessionFactory() as db:
            users = db.scalars(select(User).order_by(User.id)).all()
        for u in users:
            c1, c2, c3, c4 = st.columns([2.5, 1.5, 1.5, 1.5])
            c1.write(f"**{u.full_name}** (`@{u.username}` · {u.phone})")
            c2.write(svc.ROLE_LABELS.get(u.role, u.role))
            c3.write("Hoạt động" if u.is_active else "Đã khóa")
            if c4.button("Khóa / Mở", key=f"lk_{u.id}", disabled=u.id == admin["id"]):
                with SessionFactory() as db:
                    obj = db.get(User, u.id)
                    obj.is_active = not obj.is_active
                    db.commit()
                st.rerun()

    with t2:
        cfg = svc.get_store_settings(SessionFactory)
        st.caption("Thông tin tài khoản ngân hàng & mã QR hiển thị khi khách chọn thanh toán Chuyển khoản và in lên hóa đơn.")
        with st.form("store_bank_form"):
            sc1, sc2 = st.columns(2)
            s_name = sc1.text_input("Tên cửa hàng", value=cfg["store_name"])
            s_phone = sc2.text_input("Số điện thoại", value=cfg["store_phone"])
            s_addr = st.text_input("Địa chỉ cửa hàng", value=cfg["store_address"])

            bc1, bc2 = st.columns(2)
            b_name = bc1.text_input("Tên ngân hàng", value=cfg["bank_name"])
            b_bin = bc2.text_input("Mã BIN VietQR (VD: 970422 MB, 970436 VCB, 970415 CTG)", value=cfg["bank_bin"])
            bc3, bc4 = st.columns(2)
            b_acct = bc3.text_input("Số tài khoản", value=cfg["account_number"])
            b_holder = bc4.text_input("Tên chủ tài khoản", value=cfg["account_holder"])
            qr_up = st.file_uploader("Tải ảnh QR ngân hàng riêng (tùy chọn — nếu bỏ trống sẽ tự tạo mã VietQR theo số tiền hóa đơn)", type=["png", "jpg", "jpeg", "webp"])
            clear_qr = st.checkbox("Dùng mã VietQR tự động theo từng đơn hàng", value=not bool(cfg.get("bank_qr_image_url")))

            if st.form_submit_button("Lưu cấu hình thanh toán", type="primary"):
                qr_url = "" if clear_qr else cfg.get("bank_qr_image_url", "")
                if qr_up is not None:
                    qr_url = svc.save_uploaded_image(qr_up.name, qr_up.getvalue())
                svc.update_store_settings(
                    SessionFactory,
                    admin,
                    {
                        "store_name": s_name,
                        "store_phone": s_phone,
                        "store_address": s_addr,
                        "bank_name": b_name,
                        "bank_bin": b_bin,
                        "account_number": b_acct,
                        "account_holder": b_holder,
                        "bank_qr_image_url": qr_url,
                    },
                )
                st.success("Đã cập nhật thông tin tài khoản và mã QR thanh toán.")
                st.rerun()

    with t3:
        with SessionFactory() as db:
            logs = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(150)).all()
        st.dataframe([{"Thời gian": l.created_at.strftime("%d/%m/%Y %H:%M"), "Hành động": l.action, "Đối tượng": l.entity_type, "Mô tả": l.description} for l in logs], use_container_width=True, hide_index=True)
