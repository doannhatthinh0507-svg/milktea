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

    session_user = st.session_state.get("user")
    if session_user:
        try:
            session_user = svc.require_authenticated(SessionFactory, session_user)
            st.session_state["user"] = session_user
        except svc.PermissionDeniedError:
            st.session_state.pop("user", None)
            session_user = None

    if not session_user:
        ui.render_login_page(SessionFactory)
        return

    pages = svc.allowed_pages(session_user["role"])
    if st.session_state.get("active_page") not in pages:
        st.session_state["active_page"] = pages[0]
    current_page = st.session_state["active_page"]

    with st.sidebar:
        logo_navy = LOGOS_DIR / "logo_navy.png"
        if logo_navy.exists():
            st.image(str(logo_navy), use_container_width=True)
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        for p in pages:
            if st.button(svc.PAGE_LABELS[p], key=f"sb_{p}", type="primary" if p == current_page else "secondary", use_container_width=True):
                st.session_state["active_page"] = p
                st.rerun()
        st.divider()
        st.caption(f"{session_user['full_name']} ({svc.ROLE_LABELS[session_user['role']]})")
        if st.button("Đăng xuất", key="sb_logout", use_container_width=True):
            st.session_state.clear()
            st.rerun()

    # Header bar
    with st.container(border=True):
        hl, hc, hr = st.columns([2, 2, 2])
        hl.markdown(f"<h3 style='margin:0'>{svc.PAGE_LABELS[current_page]}</h3>", unsafe_allow_html=True)
        hc.markdown("<div style='text-align:center;font-family:Playfair Display,serif;font-size:20px;font-weight:700;color:#142B46'>Atelier Tea <span style='color:#B38A50;font-size:11px;letter-spacing:1.5px'>MILK TEA & MORE</span></div>", unsafe_allow_html=True)

        with hr:
            c_bell, c_user = st.columns([0.9, 2.1])
            with SessionFactory() as db:
                low_inv = [i for i in db.scalars(select(Inventory)).all() if i.quantity <= i.minimum_quantity]
            with c_bell.popover(f"Thông báo ({len(low_inv)})" if low_inv else "Thông báo", use_container_width=True):
                if low_inv:
                    for item in low_inv:
                        st.warning(f"{item.ingredient_name}: còn {item.quantity:g} {item.unit}")
                else:
                    st.success("Kho nguyên liệu ổn định.")
            init = "".join(w[0].upper() for w in session_user["full_name"].split()[:2]) or "AT"
            c_user.markdown(
                f"<div class='avatar-chip'><div class='avatar-circle'>{init}</div>"
                f"<div><div style='font-size:13px;font-weight:600'>{session_user['full_name']}</div>"
                f"<div style='font-size:11px;color:#81796D'>{svc.ROLE_LABELS[session_user['role']]}</div></div></div>",
                unsafe_allow_html=True,
            )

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
