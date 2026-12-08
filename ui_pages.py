"""Presentation Layer (UI/UX) for Atelier Tea POS."""
from datetime import timedelta
import inspect
import math
import secrets
import plotly.express as px
import plotly.graph_objects as go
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

_USE_WIDTH_PARAM = "width" in inspect.signature(st.button).parameters
FULL = {"width": "stretch"} if _USE_WIDTH_PARAM else {"use_container_width": True}

LEAF_SVG = """
<svg width="30" height="30" viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg">
  <path d="M18 30C18 20 22 11 31 7C30 16 25 23 18 25" stroke="#C59B56" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18 30C18 22 14 14 6 11C7 19 12 24 18 25" stroke="#E8CB91" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M18 25V33" stroke="#C59B56" stroke-width="2" stroke-linecap="round"/>
</svg>
"""

BOTANICAL_SIDEBAR_SVG = """
<svg viewBox="0 0 180 44" fill="none" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:38px;opacity:0.42;pointer-events:none;margin-top:4px">
  <path d="M-10 42 C40 31, 95 20, 155 5" stroke="#E8CB91" stroke-width="1.3"/>
  <path d="M45 30 C55 18, 82 12, 102 12 C96 22, 76 29, 45 30 Z" stroke="#E8CB91" stroke-width="1.1"/>
  <path d="M72 24 C88 26, 108 31, 118 39 C95 39, 80 33, 72 24 Z" stroke="#C59B56" stroke-width="1.1"/>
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
        header[data-testid="stHeader"],
        div[data-testid="stToolbar"],
        div.stAppToolbar {
            background: transparent !important;
            pointer-events: none !important;
        }
        header[data-testid="stHeader"] button,
        div[data-testid="stToolbar"] button,
        [data-testid="stExpandSidebarButton"],
        [data-testid="stExpandSidebarButton"] button,
        [data-testid="stMainMenu"],
        [data-testid="stMainMenu"] button {
            pointer-events: auto !important;
        }
        .stAppDeployButton,
        [data-testid="stAppDeployButton"] {
            display: none !important;
        }
        .block-container {
            padding: 1.15rem 1.35rem 1.2rem 3.5rem !important;
            max-width: 1460px !important;
            margin: 0 auto !important;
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
        section[data-testid="stSidebar"][aria-expanded="true"],
        section[data-testid="stSidebar"][data-collapsed="false"] {
            width: 210px !important;
            min-width: 210px !important;
            max-width: 210px !important;
        }
        section[data-testid="stSidebar"][aria-expanded="false"],
        section[data-testid="stSidebar"][data-collapsed="true"] {
            width: 0 !important;
            min-width: 0 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
            padding: 0.7rem 0.65rem;
        }
        section[data-testid="stSidebar"] * {
            color: #F3F0E9;
        }
        div[data-testid="stSidebarCollapseButton"] {
            opacity: 1 !important;
            visibility: visible !important;
        }
        div[data-testid="stSidebarCollapseButton"] button,
        div[data-testid="collapsedControl"] button,
        button[data-testid="stExpandSidebarButton"],
        [data-testid="stExpandSidebarButton"] button {
            background-color: #142B46 !important;
            color: #E8CB91 !important;
            border: 1px solid #B38A50 !important;
            border-radius: 8px !important;
            opacity: 1 !important;
            visibility: visible !important;
        }
        button[data-testid="stExpandSidebarButton"] *,
        [data-testid="stExpandSidebarButton"] svg,
        div[data-testid="stSidebarCollapseButton"] button svg {
            color: #E8CB91 !important;
            fill: #E8CB91 !important;
        }
        section[data-testid="stSidebar"] .stButton > button {
            background-color: transparent !important;
            color: #E7E1D7 !important;
            border: 1px solid transparent !important;
            border-radius: 10px !important;
            font-weight: 500 !important;
            text-align: left !important;
            justify-content: flex-start !important;
            padding: 0.48rem 0.72rem !important;
            font-size: 13px !important;
            white-space: nowrap !important;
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
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] span,
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] p {
            color: #142B46 !important;
        }

        /* Single-line buttons & tabs — text stays inside frames cleanly */
        .stButton > button,
        .stButton > button *,
        .stDownloadButton > button,
        .stDownloadButton > button *,
        button[data-baseweb="tab"],
        button[data-baseweb="tab"] * {
            white-space: nowrap !important;
        }
        .stButton > button {
            border-radius: 10px;
            font-weight: 600;
            font-size: 13px;
            padding: 0.34rem 0.55rem;
            min-height: 36px;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        div[data-testid="stHorizontalBlock"] .stButton > button {
            padding: 0.3rem 0.4rem !important;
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

        /* Tighter card wrapper padding for balanced multi-column grids */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            border-radius: 14px !important;
            border-color: #E7E1D7 !important;
            background-color: #FFFFFF;
        }
        div[data-testid="stColumn"] div[data-testid="stVerticalBlockBorderWrapper"] > div {
            padding: 0.65rem 0.72rem !important;
        }

        /* Product Card styling with 1:1 studio crop & crisp 1-line title */
        .prod-img-wrap {
            position: relative;
            width: 100%;
            aspect-ratio: 1 / 1;
            border-radius: 11px;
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
            image-rendering: -webkit-optimize-contrast;
            backface-visibility: hidden;
            transform: translateZ(0);
            transition: transform 0.22s ease;
        }
        .prod-img-wrap:hover img {
            transform: scale(1.04) translateZ(0);
        }
        .prod-badge-overlay {
            position: absolute;
            top: 8px;
            left: 8px;
            font-size: 10.5px;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.94);
            color: #B38A50;
            border: 1px solid #E8CB91;
            white-space: nowrap;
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
            line-height: 1.35;
            white-space: nowrap !important;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .prod-sub-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 6px;
            margin: 3px 0 8px 0;
            white-space: nowrap;
        }
        .prod-price {
            font-size: 15px;
            font-weight: 700;
            color: #B38A50;
            white-space: nowrap;
        }
        .prod-stock-pill {
            font-size: 10.5px;
            font-weight: 600;
            padding: 1px 7px;
            border-radius: 999px;
            white-space: nowrap;
            background: #F3F0E9;
            color: #81796D;
        }
        .prod-stock-low {
            background: #FFF6E5;
            color: #A66E1E;
            border: 1px solid #E8CB91;
        }
        .prod-stock-out {
            background: #FDECEC;
            color: #B43E36;
            border: 1px solid #F3B7B2;
        }

        /* Avatar chip */
        .avatar-chip {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 10px;
            white-space: nowrap;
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
            flex-shrink: 0;
        }
        .kpi-card {
            background-color: #FFFFFF;
            border: 1px solid #E7E1D7;
            border-radius: 12px;
            padding: 12px 14px;
            box-shadow: 0 2px 8px rgba(20, 43, 70, 0.03);
        }
        .kpi-label {
            font-size: 12px;
            color: #81796D;
            font-weight: 500;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .kpi-value {
            font-size: 20px;
            font-weight: 700;
            color: #142B46;
            margin-top: 4px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .deduct-box {
            background: #FAF9F6;
            border: 1px solid #E8CB91;
            border-radius: 10px;
            padding: 10px 12px;
            margin: 8px 0;
        }
        .deduct-chips {
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-top: 6px;
        }
        .deduct-chip {
            background: #FFFFFF;
            border: 1px solid #E7E1D7;
            border-radius: 999px;
            padding: 3px 9px;
            font-size: 11.5px;
            color: #142B46;
            white-space: nowrap;
        }
        .deduct-chip strong { color: #B43E36; }
        .deduct-chip span.rem { color: #2D9468; font-weight: 600; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _parse_vnd_int(raw: str, default: int = 0) -> int:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    return int(digits) if digits else default


def _style_fig(fig):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="DM Sans, sans-serif", color="#142B46", size=12),
        title_font=dict(family="Playfair Display, Georgia, serif", color="#142B46", size=16),
        margin=dict(t=42, l=16, r=16, b=24),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def _fill_demo_admin(u: str, p: str) -> None:
    st.session_state["login_uname"] = u
    st.session_state["login_pwd"] = p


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
                if st.form_submit_button("Khởi tạo Admin", type="primary", **FULL):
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

    col_brand, col_form = st.columns([44, 56], gap="large")

    with col_brand:
        hero_uri = svc.login_hero_uri()
        st.markdown(
            f"<div style='border-radius:18px;overflow:hidden;box-shadow:0 12px 32px rgba(20,43,70,0.16);border:1px solid #E8CB91'>"
            f"<img src='{hero_uri}' style='width:100%;display:block;object-fit:cover'/></div>",
            unsafe_allow_html=True,
        )

    with col_form, st.container(border=True):
        st.markdown(
            f"<div style='text-align:center;margin-top:6px;margin-bottom:14px'>"
            f"{LEAF_SVG}"
            f"<h1 style='margin:6px 0 4px 0;font-size:30px'>Đăng nhập hệ thống</h1>"
            f"<div style='color:#81796D;font-size:13px'>Hệ thống tự động nhận diện quyền Quản trị viên hoặc Thu ngân theo tài khoản</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        show_pw = st.toggle("Hiện mật khẩu", value=False)
        with st.form("login_form"):
            uname = st.text_input("Tên đăng nhập", key="login_uname", placeholder="Nhập tên đăng nhập...")
            pwd = st.text_input("Mật khẩu", key="login_pwd", type="default" if show_pw else "password", placeholder="Nhập mật khẩu...")
            c_rem, c_fg = st.columns(2)
            remember_me = c_rem.checkbox("Ghi nhớ đăng nhập", value=True)
            c_fg.markdown("<div style='text-align:right;font-size:12px;color:#B38A50;padding-top:6px;white-space:nowrap'>Quên mật khẩu? Liên hệ Admin</div>", unsafe_allow_html=True)

            if st.form_submit_button("Đăng nhập  →", type="primary", **FULL):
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

        demo_creds = svc.get_demo_admin_credentials(SessionFactory)
        if demo_creds:
            du, dp = demo_creds
            d1, d2 = st.columns([2.25, 1.2], vertical_alignment="center")
            d1.markdown(
                f"<div style='background:#FAF9F6;border:1px solid #E8CB91;border-radius:10px;padding:7px 12px;font-size:12.5px;color:#142B46;line-height:1.4'>"
                f"<div style='color:#B38A50;font-weight:700;white-space:nowrap'>Tài khoản Admin Demo có sẵn</div>"
                f"<div style='white-space:nowrap'>Tài khoản: <code>{du}</code> &nbsp;·&nbsp; Mật khẩu: <code>{dp}</code></div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            d2.button("Điền nhanh Demo", key="fill_demo_admin_btn", type="secondary", on_click=_fill_demo_admin, args=(du, dp), **FULL)

        st.markdown("<hr style='border:none;border-top:1px solid #E7E1D7;margin:14px 0'>", unsafe_allow_html=True)
        f1, f2, f3 = st.columns(3)
        f1.markdown("<div style='text-align:center'><strong style='font-size:13px;white-space:nowrap'>Bán hàng nhanh</strong><br><span style='font-size:11px;color:#81796D;white-space:nowrap'>Tính bill, in mã vạch</span></div>", unsafe_allow_html=True)
        f2.markdown("<div style='text-align:center'><strong style='font-size:13px;white-space:nowrap'>Trừ kho tự động</strong><br><span style='font-size:11px;color:#81796D;white-space:nowrap'>Theo dõi từng ly bán</span></div>", unsafe_allow_html=True)
        f3.markdown("<div style='text-align:center'><strong style='font-size:13px;white-space:nowrap'>Báo cáo lợi nhuận</strong><br><span style='font-size:11px;color:#81796D;white-space:nowrap'>Doanh thu, giá vốn</span></div>", unsafe_allow_html=True)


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
    if product.get("recipe_hint"):
        c2.caption(f"Định lượng trừ kho/ly: {product['recipe_hint']}")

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
                f"<div style='text-align:center;font-size:11px;color:#81796D;white-space:nowrap'>"
                f"<img src='{t_uri}' style='width:44px;height:44px;border-radius:50%;object-fit:cover;border:1px solid #E7E1D7;display:block;margin:0 auto 2px auto'/>"
                f"{top_map[tid]['name']}</div>"
            )
        t_html += "</div>"
        st.markdown(t_html, unsafe_allow_html=True)

    qty = _parse_vnd_int(st.text_input("Số lượng", value="1"), 1)
    qty = max(1, min(99, qty))
    unit_price = product["base_price"] + size_map[size_name] + sum(top_map[tid]["price"] for tid in selected_top_ids)
    st.info(f"Đơn giá: **{svc.money(unit_price)}** | Thành tiền: **{svc.money(unit_price * qty)}**")

    if st.button("Thêm vào hóa đơn", type="primary", **FULL):
        st.session_state.pop("last_receipt", None)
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


def _dismiss_receipt_modal() -> None:
    st.session_state["show_receipt_modal"] = False


_RECEIPT_DIALOG_KW: dict = {"width": "large"}
if "on_dismiss" in inspect.signature(st.dialog).parameters:
    _RECEIPT_DIALOG_KW["on_dismiss"] = _dismiss_receipt_modal


@st.dialog("Hóa đơn thanh toán", **_RECEIPT_DIALOG_KW)
def _receipt_modal(lr: dict) -> None:
    c_left, c_right = st.columns([1.05, 1.0], gap="large")
    with c_left:
        cash_extra = ""
        if lr.get("payment_method") == "Tiền mặt":
            cash_extra = (
                f"<div style='display:flex;justify-content:space-between;font-size:13px;margin-top:4px'>"
                f"<span>Khách đưa</span><strong>{svc.money(lr.get('tendered', lr.get('total', 0)))}</strong></div>"
                f"<div style='display:flex;justify-content:space-between;font-size:13px;margin-top:2px'>"
                f"<span>Tiền thừa trả khách</span><strong style='color:#2D9468'>{svc.money(lr.get('change', 0))}</strong></div>"
            )
        st.markdown(
            f"<div style='background:#EFFAF4;border:1px solid #A7DFC5;border-radius:12px;padding:12px 14px;margin-bottom:10px'>"
            f"<div style='font-size:12px;font-weight:700;color:#2D9468;letter-spacing:0.5px'>THANH TOÁN THÀNH CÔNG</div>"
            f"<div style='font-family:Playfair Display,Georgia,serif;font-size:20px;font-weight:700;color:#142B46;margin-top:2px'>{lr['code']}</div>"
            f"<div style='display:flex;justify-content:space-between;align-items:baseline;margin-top:8px;padding-top:8px;border-top:1px dashed #BFE5D2'>"
            f"<span style='font-size:13px'>Tổng thanh toán ({lr.get('payment_method', '')})</span>"
            f"<strong style='font-size:19px;color:#B38A50'>{svc.money(lr.get('total', 0))}</strong></div>"
            f"{cash_extra}"
            f"</div>",
            unsafe_allow_html=True,
        )

        deds = lr.get("deductions") or []
        if deds:
            chips = "".join(
                f"<span class='deduct-chip'>{d['ingredient_name']}: <strong>-{d['deducted']:g}{d['unit']}</strong> · còn <span class='rem'>{d['remaining']:g}{d['unit']}</span></span>"
                for d in deds
            )
            st.markdown(
                f"<div class='deduct-box'><div style='font-size:12px;font-weight:700;color:#142B46'>Nguyên liệu đã tự động trừ khỏi kho</div>"
                f"<div class='deduct-chips'>{chips}</div></div>",
                unsafe_allow_html=True,
            )

        st.download_button("Tải hóa đơn PDF (Mã vạch)", lr["bytes"], lr["name"], "application/pdf", type="secondary", **FULL)
        if st.button("Đóng & Lên đơn mới", key="modal_close_receipt_btn", type="primary", **FULL):
            st.session_state["show_receipt_modal"] = False
            st.rerun()

    with c_right:
        components.html(lr["html"], height=560, scrolling=True)


def _set_pos_tendered(val: str) -> None:
    st.session_state["pos_tendered_str"] = val


def render_pos_page(SessionFactory: sessionmaker, user: dict) -> None:
    dialog_opened = False
    if st.session_state.pop("_reset_pos_inputs", False):
        st.session_state["pos_cust_name"] = "Khách lẻ"
        st.session_state["pos_disc_input"] = "0"
        st.session_state["pos_note_input"] = ""
        st.session_state.pop("pos_tendered_str", None)
        st.session_state.pop("_last_pre_total", None)

    st.session_state.setdefault("cart", [])
    st.session_state.setdefault("favorites", set())
    st.session_state.setdefault("pos_idem", secrets.token_hex(12))
    st.session_state.setdefault("pos_order_type", "Tại quầy")
    st.session_state.setdefault("pos_pay_method", "Tiền mặt")
    st.session_state.setdefault("pos_cat", "Tất cả")
    st.session_state.setdefault("pos_cust_name", "Khách lẻ")
    st.session_state.setdefault("pos_disc_input", "0")
    st.session_state.setdefault("pos_fee_input", "15000")
    st.session_state.setdefault("pos_note_input", "")

    with SessionFactory() as db:
        cats = [c.name for c in db.scalars(select(Category).where(Category.is_active == True).order_by(Category.id)).all()]
        prods = db.scalars(
            select(Product)
            .options(selectinload(Product.category), selectinload(Product.sizes), selectinload(Product.recipes))
            .order_by(Product.is_active.desc(), Product.id)
        ).all()
        tops = db.scalars(select(Topping).where(Topping.is_active == True).order_by(Topping.id)).all()
        inv_map = {i.id: i for i in db.scalars(select(Inventory)).all()}

    prod_dicts = []
    for p in prods:
        r_hints = []
        min_cups = None
        is_low_nl = False
        for rec in p.recipes:
            inv = inv_map.get(rec.inventory_id)
            if inv:
                r_hints.append(f"{inv.ingredient_name} {rec.quantity_required:g}{inv.unit}")
                if rec.quantity_required > 0:
                    cups = int(inv.quantity // rec.quantity_required)
                    min_cups = cups if min_cups is None else min(min_cups, cups)
                if inv.quantity <= inv.minimum_quantity:
                    is_low_nl = True
        prod_dicts.append({
            "id": p.id, "sku": p.sku, "name": p.name, "description": p.description,
            "image_url": p.image_url, "base_price": p.base_price, "is_active": p.is_active,
            "is_featured": p.is_featured, "is_new": p.is_new, "category_name": p.category.name,
            "recipe_hint": ", ".join(r_hints),
            "out_of_stock": min_cups == 0,
            "low_stock": is_low_nl,
            "sizes": [{"size_name": s.size_name, "additional_price": s.additional_price} for s in p.sizes] or [{"size_name": "S", "additional_price": 0}, {"size_name": "M", "additional_price": 5000}, {"size_name": "L", "additional_price": 12000}],
        })
    top_dicts = [{"id": t.id, "name": t.name, "price": t.price, "image_url": t.image_url} for t in tops]
    cart = st.session_state["cart"]
    favs = st.session_state["favorites"]

    col_prod, col_cart = st.columns([3.15, 1.85], gap="medium")

    # Left: Sleek Hero Banner + 1-Row Non-Empty Category Pills + 3-Col Spacious Grid (No Wrapping)
    with col_prod:
        banner_uri = svc.hero_banner_uri()
        st.markdown(
            f"<div style='border-radius:14px;overflow:hidden;margin-bottom:10px;box-shadow:0 6px 18px rgba(20,43,70,0.08)'>"
            f"<img src='{banner_uri}' style='width:100%;max-height:152px;display:block;object-fit:cover;object-position:center 42%'/></div>",
            unsafe_allow_html=True,
        )

        used_cats = {p["category_name"] for p in prod_dicts}
        cat_list = ["Tất cả"] + [c for c in cats if c in used_cats]
        if st.session_state["pos_cat"] not in cat_list:
            st.session_state["pos_cat"] = "Tất cả"

        cat_icons = {
            "Tất cả": ":material/apps:",
            "Trà sữa": ":material/local_cafe:",
            "Trà trái cây": ":material/nutrition:",
            "Matcha": ":material/eco:",
            "Cà phê": ":material/coffee:",
            "Đá xay": ":material/ac_unit:",
        }
        per_row = min(5, len(cat_list))
        for row_start in range(0, len(cat_list), per_row):
            chunk = cat_list[row_start : row_start + per_row]
            cat_weights = [len(c) + 7 for c in chunk]
            cat_cols = st.columns(cat_weights, gap="small")
            for idx, cname in enumerate(chunk):
                if cat_cols[idx].button(
                    cname,
                    key=f"cat_pill_{row_start + idx}",
                    icon=cat_icons.get(cname),
                    type="primary" if st.session_state["pos_cat"] == cname else "secondary",
                    **FULL,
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
        filtered.sort(key=lambda p: (0 if p["id"] in favs else 1))

        page_size = 9
        total_pages = max(1, math.ceil(len(filtered) / page_size))
        cur_page = min(total_pages, st.session_state.get("pos_page", 1))
        page_items = filtered[(cur_page - 1) * page_size : cur_page * page_size]

        if not page_items:
            st.info("Không tìm thấy sản phẩm phù hợp.")
        else:
            for rs in range(0, len(page_items), 3):
                cols = st.columns(3, gap="small")
                for idx, prod in enumerate(page_items[rs : rs + 3]):
                    with cols[idx], st.container(border=True):
                        p_uri = svc.image_data_uri(prod["image_url"], prod["name"])
                        badge_html = ""
                        if not prod["is_active"] or prod["out_of_stock"]:
                            badge_html = "<span class='prod-badge-overlay prod-badge-off'>Tạm hết</span>"
                        elif prod["is_featured"]:
                            badge_html = "<span class='prod-badge-overlay'>Bán chạy</span>"
                        elif prod["is_new"]:
                            badge_html = "<span class='prod-badge-overlay prod-badge-new'>Mới</span>"

                        if prod["out_of_stock"]:
                            stock_pill = "<span class='prod-stock-pill prod-stock-out'>Hết NL</span>"
                        elif prod["low_stock"]:
                            stock_pill = "<span class='prod-stock-pill prod-stock-low'>Sắp hết NL</span>"
                        else:
                            stock_pill = "<span class='prod-stock-pill'>S · M · L</span>"

                        st.markdown(
                            f"<div class='prod-img-wrap'>"
                            f"<img src='{p_uri}' alt='{prod['name']}'/>"
                            f"{badge_html}"
                            f"</div>"
                            f"<div class='prod-name' title='{prod['name']}'>{prod['name']}</div>"
                            f"<div class='prod-sub-row'>"
                            f"<span class='prod-price'>{svc.money(prod['base_price'])}</span>"
                            f"{stock_pill}"
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                        b_pick, b_fav = st.columns([3.8, 1.1], gap="small")
                        if b_pick.button(
                            "+ Chọn",
                            key=f"add_pos_{prod['id']}",
                            type="primary",
                            disabled=(not prod["is_active"]) or prod["out_of_stock"],
                            **FULL,
                        ):
                            st.session_state["show_receipt_modal"] = False
                            dialog_opened = True
                            _customize_dialog(prod, top_dicts)
                        is_fav = prod["id"] in favs
                        if b_fav.button("♥" if is_fav else "♡", key=f"fav_pos_{prod['id']}", type="secondary", **FULL):
                            if is_fav:
                                favs.discard(prod["id"])
                            else:
                                favs.add(prod["id"])
                            st.rerun()

            if total_pages > 1:
                p1, p2, p3 = st.columns([1, 2, 1])
                if p1.button("Trang trước", disabled=cur_page <= 1, **FULL):
                    st.session_state["pos_page"] = cur_page - 1; st.rerun()
                p2.markdown(f"<div style='text-align:center;padding-top:6px;white-space:nowrap'>Trang {cur_page}/{total_pages}</div>", unsafe_allow_html=True)
                if p3.button("Trang sau", disabled=cur_page >= total_pages, **FULL):
                    st.session_state["pos_page"] = cur_page + 1; st.rerun()

    # Right: Hóa đơn & Thanh toán
    with col_cart, st.container(border=True):
        h1, h2 = st.columns([2.25, 1.0], vertical_alignment="center")
        h1.markdown(
            f"<div style='white-space:nowrap'>"
            f"<div style='font-family:Playfair Display,Georgia,serif;font-size:22px;font-weight:700;color:#142B46;line-height:1.15;white-space:nowrap'>Hóa đơn mới</div>"
            f"<div style='color:#81796D;font-size:11.5px;margin-top:2px;white-space:nowrap'>{now_vn().strftime('%d/%m/%Y · %H:%M')}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        if h2.button("Xóa giỏ", key="clear_cart_btn", disabled=not cart, type="secondary", **FULL):
            st.session_state["cart"] = []
            st.rerun()

        cust_name = st.text_input("Khách hàng", key="pos_cust_name", label_visibility="collapsed", placeholder="Tên khách hàng...")

        ot_cols = st.columns([1.0, 1.0, 1.15], gap="small")
        for i, ot in enumerate(svc.ORDER_TYPES):
            if ot_cols[i].button(
                ot,
                key=f"ot_{ot}",
                type="primary" if st.session_state["pos_order_type"] == ot else "secondary",
                **FULL,
            ):
                st.session_state["pos_order_type"] = ot
                st.rerun()

        st.divider()
        if not cart:
            st.caption("Giỏ hàng đang trống. Chọn món bên trái để thêm.")
        else:
            for i, it in enumerate(cart):
                ct, cd, cp = st.columns([0.85, 3.15, 1.45], vertical_alignment="center")
                c_uri = svc.image_data_uri(it.get("image_url"), it["product_name"])
                ct.markdown(
                    f"<img src='{c_uri}' style='width:44px;height:44px;border-radius:8px;object-fit:cover;border:1px solid #E7E1D7;display:block'/>",
                    unsafe_allow_html=True,
                )
                tp = f"<br>Topping: {', '.join(it['topping_names'])}" if it["topping_names"] else ""
                cd.markdown(
                    f"<div style='font-weight:700;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{it['product_name']} ({it['size_name']})</div>"
                    f"<span style='font-size:11px;color:#81796D'>{it['sugar_level']} đường · {it['ice_level']}{tp}</span>",
                    unsafe_allow_html=True,
                )
                cp.markdown(f"<div style='text-align:right;font-weight:700;font-size:13px;color:#142B46;white-space:nowrap'>{svc.money(it['line_total'])}</div>", unsafe_allow_html=True)

                b_m, b_q, b_p, b_x = st.columns([0.9, 0.9, 0.9, 1.35], gap="small")
                if b_m.button("−", key=f"cm_{i}", **FULL):
                    it["quantity"] -= 1
                    if it["quantity"] <= 0:
                        cart.pop(i)
                    else:
                        it["line_total"] = it["unit_price"] * it["quantity"]
                    st.rerun()
                b_q.markdown(f"<div style='text-align:center;padding-top:6px;font-weight:700;white-space:nowrap'>{it['quantity']}</div>", unsafe_allow_html=True)
                if b_p.button("+", key=f"cp_{i}", **FULL):
                    it["quantity"] += 1
                    it["line_total"] = it["unit_price"] * it["quantity"]
                    st.rerun()
                if b_x.button("Xóa", key=f"cx_{i}", **FULL):
                    cart.pop(i)
                    st.rerun()

        st.divider()
        c_d1, c_d2 = st.columns([1.2, 1.6], vertical_alignment="center")
        c_d1.markdown("<span style='font-size:13px;white-space:nowrap'>Giảm giá (đ)</span>", unsafe_allow_html=True)
        disc = _parse_vnd_int(c_d2.text_input("Giảm giá (đ)", key="pos_disc_input", label_visibility="collapsed"), 0)

        fee = 0
        if st.session_state["pos_order_type"] == "Giao hàng":
            c_f1, c_f2 = st.columns([1.2, 1.6], vertical_alignment="center")
            c_f1.markdown("<span style='font-size:13px;white-space:nowrap'>Phí giao hàng (đ)</span>", unsafe_allow_html=True)
            fee = _parse_vnd_int(c_f2.text_input("Phí giao hàng (đ)", key="pos_fee_input", label_visibility="collapsed"), 0)

        pm_cols = st.columns([1.05, 1.45, 0.8], gap="small")
        for i, pm in enumerate(svc.PAYMENT_METHODS):
            if pm_cols[i].button(
                pm,
                key=f"pm_{pm}",
                type="primary" if st.session_state["pos_pay_method"] == pm else "secondary",
                **FULL,
            ):
                st.session_state["pos_pay_method"] = pm
                st.rerun()

        pm = st.session_state["pos_pay_method"]
        store_cfg = svc.get_store_settings(SessionFactory)
        pre = svc.calc_bill_totals([i["line_total"] for i in cart], disc, fee, 0, pm)
        tendered = 0
        if pm == "Tiền mặt" and pre["total"] > 0:
            if st.session_state.get("_last_pre_total") != pre["total"]:
                st.session_state["_last_pre_total"] = pre["total"]
                st.session_state["pos_tendered_str"] = str(pre["total"])
            c_t1, c_t2 = st.columns([1.2, 1.6], vertical_alignment="center")
            c_t1.markdown("<span style='font-size:13px;white-space:nowrap'>Khách đưa (đ)</span>", unsafe_allow_html=True)
            tendered = _parse_vnd_int(
                c_t2.text_input("Tiền khách đưa (đ)", key="pos_tendered_str", label_visibility="collapsed"),
                pre["total"],
            )
            q_cols = st.columns([1.2, 0.9, 0.95, 0.95, 0.95], gap="small")
            denoms = [("Đủ", pre["total"]), ("50k", 50000), ("100k", 100000), ("200k", 200000), ("500k", 500000)]
            for idx_q, (lbl_q, amt_q) in enumerate(denoms):
                q_cols[idx_q].button(
                    lbl_q,
                    key=f"qc_{lbl_q}",
                    type="secondary",
                    on_click=_set_pos_tendered,
                    args=(str(amt_q),),
                    **FULL,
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
                f"<div style='font-size:12px;font-weight:700;color:#142B46;margin-bottom:6px;white-space:nowrap'>QUÉT MÃ VIETQR THANH TOÁN</div>"
                f"<img src='{qr_uri}' style='width:156px;height:156px;object-fit:contain;border-radius:8px;background:#FFF;padding:4px;border:1px solid #E7E1D7;display:block;margin:0 auto 6px auto'/>"
                f"<div style='font-size:12px;line-height:1.5;color:#142B46'>"
                f"<strong>{store_cfg.get('bank_name', '')}</strong> · Napas 247<br>"
                f"STK: <strong style='color:#B38A50'>{store_cfg.get('account_number', '')}</strong><br>"
                f"Chủ TK: <strong>{store_cfg.get('account_holder', '')}</strong><br>"
                f"Số tiền (tự điền trên QR): <strong style='color:#2D9468'>{svc.money(tot['total'])}</strong>"
                f"</div></div>",
                unsafe_allow_html=True,
            )

        fee_row_html = (
            f"<div style='display:flex;justify-content:space-between;font-size:13.5px;margin-top:4px;white-space:nowrap'><span>Phí giao hàng</span><span>+{svc.money(tot['delivery_fee'])}</span></div>"
            if tot["delivery_fee"] > 0
            else ""
        )
        st.markdown(
            f"<div style='display:flex;justify-content:space-between;font-size:13.5px;margin-top:8px;white-space:nowrap'><span>Tạm tính</span><strong>{svc.money(tot['subtotal'])}</strong></div>"
            f"<div style='display:flex;justify-content:space-between;font-size:13.5px;margin-top:4px;white-space:nowrap'><span>Giảm giá</span><span>-{svc.money(tot['discount'])}</span></div>"
            f"{fee_row_html}"
            f"<div style='display:flex;justify-content:space-between;align-items:center;margin:10px 0;white-space:nowrap'>"
            f"<span style='font-size:15.5px;font-weight:700'>Tổng thanh toán</span>"
            f"<span style='font-size:21px;font-weight:700;color:#B38A50'>{svc.money(tot['total'])}</span></div>",
            unsafe_allow_html=True,
        )
        if pm == "Tiền mặt" and tot["total"] > 0:
            if tot["shortfall"] > 0:
                st.error(f"Còn thiếu {svc.money(tot['shortfall'])}")
            else:
                st.caption(f"Tiền thừa trả khách: **{svc.money(tot['change_amount'])}**")

        note = st.text_input("Ghi chú đơn", key="pos_note_input", placeholder="Ghi chú chung cho hóa đơn...")
        if st.button(f"Thanh toán  {svc.money(tot['total'])}  →", type="primary", disabled=not cart or (pm == "Tiền mặt" and tot["shortfall"] > 0), **FULL):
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
                deductions = svc.get_order_inventory_deductions(SessionFactory, order.id)
                pdf_path = svc.generate_receipt_pdf(order, amount_tendered=tendered, store_settings=store_cfg)
                print_html = svc.build_printable_receipt_html(order, store_cfg, amount_tendered=tendered)
                st.session_state["last_receipt"] = {
                    "code": order.order_code,
                    "total": order.total,
                    "payment_method": order.payment_method,
                    "tendered": tendered,
                    "change": max(0, tendered - order.total),
                    "bytes": pdf_path.read_bytes(),
                    "name": pdf_path.name,
                    "html": print_html,
                    "deductions": deductions,
                }
                st.session_state["show_receipt_modal"] = True
                st.session_state["cart"] = []
                st.session_state["pos_idem"] = secrets.token_hex(12)
                st.session_state["_reset_pos_inputs"] = True
                st.rerun()
            except Exception as exc:
                st.error(f"Lỗi thanh toán: {exc}")

        if "last_receipt" in st.session_state:
            lr = st.session_state["last_receipt"]
            st.success(f"Đã thanh toán {lr['code']} · {svc.money(lr.get('total', 0))}")
            c_ok1, c_ok2 = st.columns([1.5, 1.0], gap="small")
            if c_ok1.button("Xem & In hóa đơn", key="reopen_receipt_btn", type="primary", **FULL):
                st.session_state["show_receipt_modal"] = True
                st.rerun()
            if c_ok2.button("Đơn mới", key="close_receipt_btn", type="secondary", **FULL):
                st.session_state.pop("last_receipt", None)
                st.session_state["show_receipt_modal"] = False
                st.rerun()

    if not dialog_opened and st.session_state.get("show_receipt_modal") and "last_receipt" in st.session_state:
        _receipt_modal(st.session_state["last_receipt"])


def render_orders_page(SessionFactory: sessionmaker, user: dict) -> None:
    st.title("Quản lý Hóa đơn")
    today_vn = now_vn().date()
    st.session_state.setdefault("ord_preset", "30 ngày")

    p_cols = st.columns([1, 1, 1, 1.2], gap="small")
    for idx_p, p_lbl in enumerate(["Hôm nay", "7 ngày", "30 ngày", "Tùy chọn"]):
        if p_cols[idx_p].button(
            p_lbl,
            key=f"ord_p_{p_lbl}",
            type="primary" if st.session_state["ord_preset"] == p_lbl else "secondary",
            **FULL,
        ):
            st.session_state["ord_preset"] = p_lbl
            st.rerun()

    preset = st.session_state["ord_preset"]
    if preset == "Hôm nay":
        sd, ed = today_vn, today_vn
    elif preset == "7 ngày":
        sd, ed = today_vn - timedelta(days=6), today_vn
    elif preset == "30 ngày":
        sd, ed = today_vn - timedelta(days=29), today_vn
    else:
        dc1, dc2 = st.columns(2)
        sd = dc1.date_input("Từ ngày", today_vn - timedelta(days=30))
        ed = dc2.date_input("Đến ngày", today_vn)

    c1, c2 = st.columns([2, 1.2])
    q_code = c1.text_input("Tìm mã hóa đơn hoặc khách hàng", placeholder="VD: AT-2026...")
    pm_filter = c2.selectbox("Phương thức thanh toán", ["Tất cả"] + svc.PAYMENT_METHODS)

    with SessionFactory() as db:
        stmt = select(Order).options(selectinload(Order.items).selectinload(OrderItem.toppings)).order_by(Order.id.desc())
        if user["role"] != "admin":
            stmt = stmt.where(Order.staff_id == user["id"])
        orders = db.scalars(stmt).all()

    filtered = [
        o for o in orders
        if sd <= svc.to_vn_dt(o.created_at).date() <= ed
        and (not q_code.strip() or q_code.strip().upper() in o.order_code.upper() or q_code.strip().lower() in o.customer_name.lower())
        and (pm_filter == "Tất cả" or o.payment_method == pm_filter)
    ]

    if not filtered:
        st.info("Không có hóa đơn phù hợp.")
        return

    rows = [
        {
            "Mã hóa đơn": o.order_code,
            "Thời gian": svc.to_vn_dt(o.created_at).strftime("%d/%m/%Y %H:%M"),
            "Nhân viên": o.staff_name_snapshot,
            "Khách hàng": o.customer_name,
            "Tổng tiền": svc.money(o.total),
            "Thanh toán": o.payment_method,
            "Trạng thái": o.order_status,
        }
        for o in filtered
    ]
    evt = st.dataframe(
        rows,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        **FULL,
    )
    selected_rows = evt.selection.rows if evt and getattr(evt, "selection", None) else []
    default_idx = selected_rows[0] if selected_rows else 0
    sel_id = st.selectbox(
        "Chi tiết hóa đơn (hoặc bấm trực tiếp một dòng trong bảng trên)",
        [o.id for o in filtered],
        index=min(default_idx, len(filtered) - 1),
        format_func=lambda oid: next(o.order_code for o in filtered if o.id == oid),
    )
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
                    reason = st.text_input("Lý do hủy hóa đơn (sẽ hoàn lại nguyên liệu vào kho)")
                    if st.form_submit_button("Hủy hóa đơn & Hoàn kho"):
                        try:
                            svc.cancel_order(SessionFactory, sel.id, reason, user)
                            st.success("Đã hủy hóa đơn và hoàn nguyên liệu về kho.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        with c_bill:
            st.markdown("**Xem trước & In hóa đơn (Mã vạch Barcode)**")
            components.html(svc.build_printable_receipt_html(sel, store_cfg), height=540, scrolling=True)


def render_revenue_page(SessionFactory: sessionmaker, user: dict) -> None:
    svc.require_admin(SessionFactory, user)
    st.title("Admin Dashboard & Báo cáo Doanh thu")

    today = now_vn().date()
    c1, c2, c3 = st.columns([1.4, 1, 1])
    preset = c1.selectbox("Bộ lọc nhanh", ["Hôm nay", "Hôm qua", "7 ngày", "30 ngày", "Tháng này", "Tùy chọn"], index=3)
    if preset == "Hôm nay":
        sd, ed = today, today
    elif preset == "Hôm qua":
        sd, ed = today - timedelta(days=1), today - timedelta(days=1)
    elif preset == "7 ngày":
        sd, ed = today - timedelta(days=6), today
    elif preset == "30 ngày":
        sd, ed = today - timedelta(days=29), today
    elif preset == "Tháng này":
        sd, ed = today.replace(day=1), today
    else:
        sd = c2.date_input("Từ ngày", today - timedelta(days=29))
        ed = c3.date_input("Đến ngày", today)

    bundle = svc.get_dashboard_analytics(SessionFactory, user, sd, ed)
    k = bundle["kpis"]
    r1 = st.columns(4)
    for col, (lbl, val) in zip(
        r1,
        [
            ("Doanh thu hôm nay", svc.money(k["today_revenue"])),
            ("Doanh thu tháng", svc.money(k["month_revenue"])),
            ("Lợi nhuận gộp (kỳ)", svc.money(k["gross_profit"])),
            ("Biên lợi nhuận", f"{k['profit_margin']:.1f}%"),
        ],
    ):
        col.markdown(f"<div class='kpi-card'><div class='kpi-label'>{lbl}</div><div class='kpi-value'>{val}</div></div>", unsafe_allow_html=True)

    r2 = st.columns(4)
    for col, (lbl, val) in zip(
        r2,
        [
            ("Tổng hóa đơn", str(k["total_orders"])),
            ("Sản phẩm đã bán", str(k["total_cups"])),
            ("Giá trị HĐ trung bình", svc.money(k["avg_order"])),
            ("Tổng đơn hủy", str(k["total_cancelled"])),
        ],
    ):
        col.markdown(f"<div class='kpi-card'><div class='kpi-label'>{lbl}</div><div class='kpi-value'>{val}</div></div>", unsafe_allow_html=True)

    odf, idf = bundle["orders_df"], bundle["items_df"]
    if not odf.empty:
        c_ch1, c_ch2 = st.columns(2)
        daily = odf.groupby("day", as_index=False)[["total", "profit"]].sum()
        fig_daily = go.Figure(
            data=[
                go.Bar(name="Doanh thu", x=daily["day"], y=daily["total"], marker_color="#142B46"),
                go.Bar(name="Lợi nhuận gộp", x=daily["day"], y=daily["profit"], marker_color="#B38A50"),
            ]
        )
        fig_daily.update_layout(barmode="group", title="Doanh thu & Lợi nhuận theo ngày")
        c_ch1.plotly_chart(_style_fig(fig_daily), **FULL)
        c_ch2.plotly_chart(
            _style_fig(
                px.pie(
                    odf.groupby("payment_method", as_index=False)["total"].sum(),
                    names="payment_method",
                    values="total",
                    hole=0.45,
                    title="Phương thức thanh toán",
                    color_discrete_sequence=["#142B46", "#B38A50", "#203B57"],
                )
            ),
            **FULL,
        )
    if not idf.empty:
        c_ch3, c_ch4 = st.columns(2)
        top_p = idf.groupby("product_name", as_index=False)["quantity"].sum().sort_values("quantity", ascending=False).head(10)
        c_ch3.plotly_chart(_style_fig(px.bar(top_p, x="quantity", y="product_name", orientation="h", title="Top sản phẩm bán chạy", color_discrete_sequence=["#B38A50"])), **FULL)
        c_ch4.plotly_chart(_style_fig(px.pie(idf.groupby("category", as_index=False)["line_total"].sum(), names="category", values="line_total", hole=0.45, title="Doanh thu theo danh mục", color_discrete_sequence=["#142B46", "#B38A50", "#E8CB91", "#203B57"])), **FULL)

    c_ex, c_bk = st.columns(2)
    c_ex.download_button("Xuất Excel (.xlsx)", svc.export_excel_report(bundle), f"AtelierTea_Report_{sd}_{ed}.xlsx", type="primary", **FULL)
    if c_bk.button("Sao lưu SQLite ngay", **FULL):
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
                        st.success("Đã cập nhật sản phẩm.")
                        st.rerun()

        for p in prods:
            with st.container(border=True):
                c0, c1, c2, c3, c4 = st.columns([0.55, 2.75, 1.2, 1.15, 1.15], vertical_alignment="center")
                c0.markdown(f"<img src='{svc.image_data_uri(p.image_url, p.name)}' style='width:42px;height:42px;border-radius:9px;object-fit:cover;border:1px solid #E7E1D7;display:block'/>", unsafe_allow_html=True)
                c1.markdown(f"**{p.name}**<br><span style='font-size:11.5px;color:#81796D'>`{p.sku}` · {p.category.name}</span>", unsafe_allow_html=True)
                c2.markdown(f"<span style='font-weight:700;color:#B38A50;white-space:nowrap'>{svc.money(p.base_price)}</span>", unsafe_allow_html=True)
                status_clr = "#2D9468" if p.is_active else "#C65D55"
                c3.markdown(f"<span style='color:{status_clr};font-weight:600;white-space:nowrap'>{'Đang bán' if p.is_active else 'Ngừng bán'}</span>", unsafe_allow_html=True)
                if c4.button("Bật / Tắt", key=f"tog_p_{p.id}", **FULL):
                    with SessionFactory() as db:
                        obj = db.get(Product, p.id)
                        obj.is_active = not obj.is_active
                        db.commit()
                    st.rerun()

    with t_top:
        with SessionFactory() as db:
            tops = db.scalars(select(Topping).order_by(Topping.id)).all()
        with st.expander("Thêm / Cập nhật Topping"):
            with st.form("add_top_form", clear_on_submit=True):
                tc1, tc2 = st.columns(2)
                t_name = tc1.text_input("Tên Topping", placeholder="VD: Kem trứng cháy")
                t_price = _parse_vnd_int(tc2.text_input("Giá thêm (đ)", value="8000"), 8000)
                t_up = st.file_uploader("Ảnh Topping (tùy chọn)", type=["png", "jpg", "jpeg", "webp"], key="add_t_img")
                if st.form_submit_button("Lưu Topping mới", type="primary") and t_name.strip():
                    t_img = svc.save_uploaded_image(t_up.name, t_up.getvalue()) if t_up else ""
                    with SessionFactory() as db:
                        db.add(Topping(name=t_name.strip(), price=t_price, image_url=t_img, is_active=True))
                        db.commit()
                    st.success("Đã thêm Topping.")
                    st.rerun()

        for t in tops:
            with st.container(border=True):
                c0, c1, c2, c3, c4 = st.columns([0.55, 2.5, 1.3, 1.2, 1.15], vertical_alignment="center")
                c0.markdown(f"<img src='{svc.image_data_uri(t.image_url, t.name)}' style='width:40px;height:40px;border-radius:50%;object-fit:cover;border:1px solid #E7E1D7;display:block'/>", unsafe_allow_html=True)
                c1.markdown(f"**{t.name}**")
                c2.markdown(f"<span style='font-weight:700;color:#B38A50;white-space:nowrap'>{svc.money(t.price)}</span>", unsafe_allow_html=True)
                t_clr = "#2D9468" if t.is_active else "#C65D55"
                c3.markdown(f"<span style='color:{t_clr};font-weight:600;white-space:nowrap'>{'Còn hàng' if t.is_active else 'Tạm hết'}</span>", unsafe_allow_html=True)
                if c4.button("Bật / Tắt", key=f"tog_t_{t.id}", **FULL):
                    with SessionFactory() as db:
                        obj = db.get(Topping, t.id)
                        obj.is_active = not obj.is_active
                        db.commit()
                    st.rerun()

    with t_rec:
        st.caption("Thiết lập định lượng nguyên liệu mỗi ly để hệ thống tự động trừ kho khi thanh toán xong 1 món (nếu chọn lại cặp đã có sẽ cập nhật định lượng mới).")
        with SessionFactory() as db:
            prods = db.scalars(select(Product).order_by(Product.name)).all()
            invs = db.scalars(select(Inventory).order_by(Inventory.ingredient_name)).all()
            recs = db.scalars(select(ProductRecipe).order_by(ProductRecipe.product_id, ProductRecipe.id)).all()
        pm, im = {p.id: p.name for p in prods}, {i.id: f"{i.ingredient_name} ({i.unit})" for i in invs}
        with st.form("add_rec"):
            rc1, rc2, rc3 = st.columns([1.4, 1.4, 1.0])
            sp = rc1.selectbox("Sản phẩm", list(pm), format_func=lambda x: pm[x])
            si = rc2.selectbox("Nguyên liệu", list(im), format_func=lambda x: im[x])
            qty_req_raw = rc3.text_input("Định lượng mỗi ly", value="20")
            try:
                qty_req = max(0.1, float(qty_req_raw.replace(",", ".")))
            except ValueError:
                qty_req = 20.0
            if st.form_submit_button("Lưu / Cập nhật định lượng", type="primary"):
                with SessionFactory() as db:
                    existing = db.scalar(select(ProductRecipe).where(ProductRecipe.product_id == sp, ProductRecipe.inventory_id == si))
                    if existing:
                        existing.quantity_required = qty_req
                    else:
                        db.add(ProductRecipe(product_id=sp, inventory_id=si, quantity_required=qty_req))
                    db.commit()
                st.success("Đã cập nhật định lượng công thức.")
                st.rerun()
        if recs:
            for r in recs:
                c1, c2, c3, c4 = st.columns([2.2, 2.2, 1.2, 0.9], vertical_alignment="center")
                c1.write(f"**{pm.get(r.product_id, '')}**")
                c2.write(im.get(r.inventory_id, ""))
                c3.write(f"**{r.quantity_required:g}**")
                if c4.button("Xóa", key=f"del_rec_{r.id}", **FULL):
                    with SessionFactory() as db:
                        obj = db.get(ProductRecipe, r.id)
                        if obj:
                            db.delete(obj)
                            db.commit()
                    st.rerun()


def render_inventory_page(SessionFactory: sessionmaker, user: dict) -> None:
    admin = svc.require_admin(SessionFactory, user)
    st.title("Quản lý Tồn kho nguyên liệu")
    with SessionFactory() as db:
        invs = db.scalars(select(Inventory).order_by(Inventory.id)).all()
        txs = db.scalars(select(InventoryTransaction).order_by(InventoryTransaction.id.desc()).limit(60)).all()

    low = [i for i in invs if i.quantity <= i.minimum_quantity]
    if low:
        st.warning("Nguyên liệu sắp hết: " + ", ".join(f"{i.ingredient_name} ({i.quantity:g} {i.unit})" for i in low))

    st.dataframe(
        [
            {
                "Nguyên liệu": i.ingredient_name,
                "Đơn vị": i.unit,
                "Tồn hiện tại": round(i.quantity, 2),
                "Tối thiểu": i.minimum_quantity,
                "Trạng thái": "Hết hàng" if i.quantity <= 0 else ("Sắp hết" if i.quantity <= i.minimum_quantity else "Đủ"),
            }
            for i in invs
        ],
        hide_index=True,
        **FULL,
    )

    with st.expander("Thêm nguyên liệu mới vào kho"):
        with st.form("add_inv_form", clear_on_submit=True):
            ic1, ic2, ic3, ic4 = st.columns(4)
            in_name = ic1.text_input("Tên nguyên liệu", placeholder="VD: Bột kem muối")
            in_unit = ic2.text_input("Đơn vị", value="gram")
            in_qty_raw = ic3.text_input("Tồn ban đầu", value="1000")
            in_min_raw = ic4.text_input("Cảnh báo dưới", value="200")
            if st.form_submit_button("Thêm nguyên liệu", type="primary") and in_name.strip():
                try:
                    q0 = max(0.0, float(in_qty_raw.replace(",", ".")))
                    m0 = max(0.0, float(in_min_raw.replace(",", ".")))
                except ValueError:
                    q0, m0 = 0.0, 0.0
                with SessionFactory() as db:
                    if db.scalar(select(Inventory.id).where(Inventory.ingredient_name == in_name.strip())):
                        st.error("Nguyên liệu này đã tồn tại trong kho.")
                    else:
                        obj = Inventory(ingredient_name=in_name.strip(), unit=in_unit.strip() or "gram", quantity=q0, minimum_quantity=m0)
                        db.add(obj)
                        db.commit()
                        st.success("Đã thêm nguyên liệu mới.")
                        st.rerun()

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
            st.success("Đã cập nhật kho.")
            st.rerun()

    if txs:
        st.subheader("Lịch sử biến động & trừ kho theo món")
        tx_labels = {"AUTO_SALE": "Trừ bán hàng", "CANCEL_RETURN": "Hoàn hủy đơn", "IN": "Nhập kho", "OUT": "Xuất kho", "ADJUST": "Điều chỉnh"}
        st.dataframe(
            [
                {
                    "Nguyên liệu": im.get(t.inventory_id, ""),
                    "Loại": tx_labels.get(t.transaction_type, t.transaction_type),
                    "Thay đổi": f"{t.quantity:+g}",
                    "Người tạo": t.created_by,
                    "Ghi chú": t.note,
                    "Thời gian": svc.to_vn_dt(t.created_at).strftime("%d/%m/%Y %H:%M"),
                }
                for t in txs
            ],
            hide_index=True,
            **FULL,
        )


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
                        st.success("Đã tạo tài khoản.")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))
        with SessionFactory() as db:
            users = db.scalars(select(User).order_by(User.id)).all()
        for u in users:
            c1, c2, c3, c4 = st.columns([2.5, 1.5, 1.5, 1.5], vertical_alignment="center")
            c1.write(f"**{u.full_name}** (`@{u.username}` · {u.phone})")
            c2.write(svc.ROLE_LABELS.get(u.role, u.role))
            c3.write("Hoạt động" if u.is_active else "Đã khóa")
            if c4.button("Khóa / Mở", key=f"lk_{u.id}", disabled=u.id == admin["id"], **FULL):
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
        st.dataframe(
            [
                {
                    "Thời gian": svc.to_vn_dt(l.created_at).strftime("%d/%m/%Y %H:%M"),
                    "Hành động": l.action,
                    "Đối tượng": l.entity_type,
                    "Mô tả": l.description,
                }
                for l in logs
            ],
            hide_index=True,
            **FULL,
        )
