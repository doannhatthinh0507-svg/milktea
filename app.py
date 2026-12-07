"""Atelier Tea POS — Main Entrypoint."""
import sys
from pathlib import Path
from sqlalchemy import select
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from models import LOGOS_DIR, Inventory, init_db, seed_initial_data
import services as svc
import ui_pages as ui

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
    st.set_page_config(
        page_title="Atelier Tea – Milk Tea & More",
        page_icon=str(LOGOS_DIR / "logo_icon.png") if (LOGOS_DIR / "logo_icon.png").exists() else None,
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
                use_container_width=True,
            ):
                st.session_state["active_page"] = p
                st.query_params["page"] = p
                st.rerun()

        st.markdown(ui.BOTANICAL_SIDEBAR_SVG, unsafe_allow_html=True)
        st.markdown("<hr style='border:none;border-top:1px solid rgba(232,203,145,0.2);margin:6px 0'>", unsafe_allow_html=True)
        st.caption(f"{session_user['full_name']} ({svc.ROLE_LABELS[session_user['role']]})")
        if st.button("Đăng xuất", key="sb_logout", icon=":material/logout:", use_container_width=True):
            tok = st.session_state.get("session_token") or st.query_params.get("session")
            svc.revoke_session_token(SessionFactory, tok)
            st.query_params.clear()
            st.session_state.clear()
            st.rerun()

    # Slim single-line utility header (no redundant boxed nav buttons)
    h_left, h_right = st.columns([3.5, 1.8], vertical_alignment="center")
    h_left.markdown(
        f"<div style='display:flex;align-items:baseline;gap:12px'>"
        f"<span style='font-family:Playfair Display,Georgia,serif;font-size:24px;font-weight:700;color:#142B46'>{svc.PAGE_LABELS[current_page]}</span>"
        f"<span style='font-size:12px;color:#B38A50;letter-spacing:1.2px;font-weight:600'>ATELIER TEA · MILK TEA & MORE</span>"
        f"</div>",
        unsafe_allow_html=True,
    )
    with h_right:
        c_bell, c_user = st.columns([0.65, 1.85], vertical_alignment="center")
        with SessionFactory() as db:
            low_inv = [i for i in db.scalars(select(Inventory)).all() if i.quantity <= i.minimum_quantity]
        with c_bell.popover(str(len(low_inv)), icon=":material/notifications:", use_container_width=True):
            if low_inv:
                st.markdown("**Cảnh báo tồn kho thấp**")
                for item in low_inv:
                    st.warning(f"{item.ingredient_name}: còn {item.quantity:g} {item.unit}")
            else:
                st.success("Kho nguyên liệu ổn định.")
        init = "".join(w[0].upper() for w in session_user["full_name"].split()[:2]) or "AT"
        c_user.markdown(
            f"<div class='avatar-chip'><div class='avatar-circle'>{init}</div>"
            f"<div><div style='font-size:13px;font-weight:600;white-space:nowrap'>{session_user['full_name']}</div>"
            f"<div style='font-size:11px;color:#81796D'>{svc.ROLE_LABELS[session_user['role']]}</div></div></div>",
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='border:none;border-top:1px solid #E7E1D7;margin:4px 0 12px 0'>", unsafe_allow_html=True)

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
