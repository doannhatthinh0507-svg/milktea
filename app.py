"""Atelier Tea POS — Main Entrypoint."""
import inspect
import sys
from pathlib import Path
from PIL import Image
from sqlalchemy import select
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from assets_bundle import ensure_extracted_assets
    ensure_extracted_assets(BASE_DIR)
except Exception:
    pass

from models import LOGOS_DIR, Inventory, init_db, seed_initial_data
import services as svc
import ui_pages as ui

_FULL = {"width": "stretch"} if "width" in inspect.signature(st.button).parameters else {"use_container_width": True}

PAGE_HANDLERS = {
    "pos": ui.render_pos_page,
    "orders": ui.render_orders_page,
    "revenue": ui.render_revenue_page,
    "products": ui.render_products_page,
    "inventory": ui.render_inventory_page,
    "employees": ui.render_employees_page,
}

NAV_ICONS = {
    "pos": ":material/shopping_cart:",
    "orders": ":material/receipt_long:",
    "revenue": ":material/bar_chart:",
    "products": ":material/inventory_2:",
    "inventory": ":material/layers:",
    "employees": ":material/group:",
}


def main() -> None:
    icon_file = LOGOS_DIR / "logo_icon.png"
    page_icon = Image.open(icon_file) if icon_file.exists() else "🍃"
    st.set_page_config(
        page_title="Atelier Tea – Milk Tea & More",
        page_icon=page_icon,
        layout="wide",
        initial_sidebar_state="expanded",
    )
    ui.inject_brand_css()
    SessionFactory = init_db()
    seed_initial_data(SessionFactory)

    # Restore authenticated session seamlessly across F5 page refreshes
    session_user = st.session_state.get("user")
    if session_user:
        try:
            session_user = svc.require_authenticated(SessionFactory, session_user)
            st.session_state["user"] = session_user
        except svc.PermissionDeniedError:
            st.session_state.pop("user", None)
            session_user = None

    if not session_user:
        qp_token = st.query_params.get("session")
        if qp_token:
            restored = svc.verify_session_token(SessionFactory, qp_token)
            if restored:
                session_user = restored
                st.session_state["user"] = restored
                st.session_state["session_token"] = qp_token
            else:
                st.query_params.pop("session", None)

    if not session_user:
        ui.render_login_page(SessionFactory)
        return

    pages = svc.allowed_pages(session_user["role"])
    qp_page = st.query_params.get("page")
    if st.session_state.get("active_page") not in pages:
        st.session_state["active_page"] = qp_page if qp_page in pages else pages[0]
    current_page = st.session_state["active_page"]
    if st.query_params.get("page") != current_page:
        st.query_params["page"] = current_page

    # Compact Navy Sidebar
    with st.sidebar:
        st.markdown(
            f"<div style='text-align:center;padding:4px 0 14px 0'>"
            f"{ui.LEAF_SVG}"
            f"<div style='font-family:Playfair Display,Georgia,serif;font-size:22px;font-weight:700;color:#E8CB91;margin-top:2px;line-height:1.1'>Atelier Tea</div>"
            f"<div style='font-size:8.5px;letter-spacing:2px;color:#C7B69B;margin-top:2px'>MILK TEA & MORE</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        for p in pages:
            if st.button(
                svc.PAGE_LABELS[p],
                key=f"sb_{p}",
                icon=NAV_ICONS.get(p),
                type="primary" if p == current_page else "secondary",
                **_FULL,
            ):
                st.session_state["active_page"] = p
                st.query_params["page"] = p
                st.rerun()

        st.markdown(ui.BOTANICAL_SIDEBAR_SVG, unsafe_allow_html=True)
        st.markdown("<hr style='border:none;border-top:1px solid rgba(232,203,145,0.2);margin:6px 0'>", unsafe_allow_html=True)
        if st.button("Đăng xuất", key="sb_logout", icon=":material/logout:", **_FULL):
            tok = st.session_state.get("session_token") or st.query_params.get("session")
            svc.revoke_session_token(SessionFactory, tok)
            st.query_params.clear()
            st.session_state.clear()
            st.rerun()

    # Slim single-line utility header
    h_left, h_right = st.columns([3.1, 2.2], vertical_alignment="center")
    h_left.markdown(
        f"<div style='display:flex;align-items:baseline;gap:12px;white-space:nowrap'>"
        f"<span style='font-family:Playfair Display,Georgia,serif;font-size:24px;font-weight:700;color:#142B46;white-space:nowrap'>{svc.PAGE_LABELS[current_page]}</span>"
        f"<span style='font-size:12px;color:#B38A50;letter-spacing:1.2px;font-weight:600;white-space:nowrap'>ATELIER TEA · MILK TEA & MORE</span>"
        f"</div>",
        unsafe_allow_html=True,
    )
    with h_right:
        c_bell, c_user = st.columns([1.1, 1.9], vertical_alignment="center")
        with SessionFactory() as db:
            all_inv = db.scalars(select(Inventory).order_by(Inventory.id)).all()
        low_inv = [i for i in all_inv if i.quantity <= i.minimum_quantity]
        bell_lbl = f"Kho ({len(low_inv)})" if low_inv else "Kho"
        with c_bell.popover(bell_lbl, icon=":material/notifications:", **_FULL):
            if low_inv:
                st.markdown("**Cảnh báo tồn kho thấp**")
                for item in low_inv:
                    st.warning(f"{item.ingredient_name}: còn {item.quantity:g} {item.unit}")
            else:
                st.success("Kho nguyên liệu ổn định.")
            if all_inv:
                st.markdown("**Tồn kho hiện tại**")
                top_watch = sorted(all_inv, key=lambda x: x.quantity / max(1.0, x.minimum_quantity))[:8]
                for item in top_watch:
                    st.caption(f"• {item.ingredient_name}: **{item.quantity:g} {item.unit}**")
        init = "".join(w[0].upper() for w in session_user["full_name"].split()[:2]) or "AT"
        c_user.markdown(
            f"<div class='avatar-chip'><div class='avatar-circle'>{init}</div>"
            f"<div><div style='font-size:13px;font-weight:600;white-space:nowrap'>{session_user['full_name']}</div>"
            f"<div style='font-size:11px;color:#81796D;white-space:nowrap'>{svc.ROLE_LABELS[session_user['role']]}</div></div></div>",
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='border:none;border-top:1px solid #E7E1D7;margin:4px 0 10px 0'>", unsafe_allow_html=True)

    if not svc.can_access(session_user["role"], current_page):
        st.error("Bạn không có quyền truy cập trang này.")
        return

    try:
        PAGE_HANDLERS[current_page](SessionFactory, session_user)
    except svc.PermissionDeniedError as exc:
        st.error(str(exc))
    except Exception:
        st.error("Đã xảy ra lỗi hệ thống. Vui lòng thử lại.")


if __name__ == "__main__":
    main()
