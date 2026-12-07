"""Atelier Tea — MILK TEA & MORE (Compact POS App)."""
from datetime import date, datetime, timedelta
import math
import secrets
from zoneinfo import ZoneInfo

import plotly.express as px
import streamlit as st

import backend as bk


def inject_css() -> None:
    st.markdown(
        """
        <style>
        .stApp { background-color: #FAF8F5; color: #1E293B; }
        .block-container { padding-top: 1.1rem; max-width: 1480px; }
        section[data-testid="stSidebar"] { background: linear-gradient(180deg, #0F1E36 0%, #0A1526 100%); }
        section[data-testid="stSidebar"] * { color: #E2E8F0; }
        section[data-testid="stSidebar"] .stButton > button {
            background-color: transparent; color: #CBD5E1; border: 1px solid rgba(255,255,255,0.08);
            border-radius: 10px; font-weight: 500;
        }
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #E6C98C 0%, #C59B56 100%) !important;
            color: #0F1E36 !important; font-weight: 700 !important; border: none !important;
        }
        .topbar-brand { text-align: center; line-height: 1.15; }
        .topbar-brand-title { font-family: Georgia, serif; font-size: 22px; font-weight: 700; color: #0F1E36; }
        .topbar-brand-sub { font-size: 9px; letter-spacing: 2px; color: #C59B56; font-weight: 600; }
        .avatar-chip { display: flex; align-items: center; justify-content: flex-end; gap: 10px; }
        .avatar-circle {
            width: 36px; height: 36px; border-radius: 50%;
            background: linear-gradient(135deg, #D9B97A 0%, #B88B44 100%);
            color: #FFF; font-weight: 700; font-size: 13px;
            display: inline-flex; align-items: center; justify-content: center;
        }
        .pos-title { font-weight: 600; font-size: 14px; color: #1E293B; margin-top: 6px; min-height: 36px; }
        .pos-price { font-weight: 700; font-size: 14px; color: #B47B2B; }
        .badge-pill { display: inline-block; font-size: 10px; font-weight: 600; padding: 2px 7px; border-radius: 999px; margin-right: 4px; }
        .badge-active { background-color: #DCFCE7; color: #16A34A; }
        .badge-inactive { background-color: #FEE2E2; color: #DC2626; }
        .badge-highlight { background-color: #FEF3C7; color: #92400E; }
        .kpi-card { background: #FFF; border: 1px solid #E5E7EB; border-radius: 12px; padding: 14px; }
        .kpi-label { font-size: 12px; color: #64748B; }
        .kpi-value { font-size: 20px; font-weight: 700; color: #0F1E36; margin-top: 4px; }
        .stButton > button[kind="primary"] { background-color: #0F1E36; color: #FFF; border-radius: 10px; border: none; font-weight: 600; }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.dialog("Tùy chỉnh đồ uống")
def customize_dialog(product: dict, sizes: list[dict], toppings: list[dict]) -> None:
    c1, c2 = st.columns([1, 2])
    c1.image(bk.resolve_product_image(product["image_path"]), width="stretch")
    c2.markdown(f"### {product['name']}\nGiá cơ bản: **{bk.money(product['base_price'])}**")

    s_map = {s["code"]: s for s in sizes}
    size_code = st.radio("Size", list(s_map), index=1 if "M" in s_map else 0, horizontal=True,
                         format_func=lambda c: f"{s_map[c]['name']} (+{bk.money(s_map[c]['extra_price'])})" if s_map[c]["extra_price"] else s_map[c]["name"])
    cs, ci = st.columns(2)
    sugar = cs.selectbox("Mức đường", bk.SUGAR_LEVELS, index=3)
    ice = ci.selectbox("Mức đá", bk.ICE_LEVELS, index=1)
    t_map = {t["id"]: t for t in toppings}
    t_ids = st.multiselect("Topping", list(t_map), format_func=lambda tid: f"{t_map[tid]['name']} (+{bk.money(t_map[tid]['price'])})")
    cq, cn = st.columns([1, 2])
    qty = int(cq.number_input("Số lượng", 1, 99, 1))
    note = cn.text_input("Ghi chú")

    unit = product["base_price"] + s_map[size_code]["extra_price"] + sum(t_map[i]["price"] for i in t_ids)
    st.info(f"Đơn giá: **{bk.money(unit)}** | Thành tiền: **{bk.money(unit * qty)}**")
    if st.button("Thêm vào hóa đơn", type="primary", use_container_width=True):
        s_ids = sorted(t_ids)
        cart = st.session_state.setdefault("cart", [])
        for it in cart:
            if (it["product_id"], it["size_code"], it["sugar_level"], it["ice_level"], it["topping_ids"], it["note"]) == (product["id"], size_code, sugar, ice, s_ids, note.strip()):
                it["qty"] += qty
                it["line_total"] = it["unit_price"] * it["qty"]
                break
        else:
            cart.append({
                "product_id": product["id"], "product_name": product["name"], "image_path": product["image_path"],
                "size_code": size_code, "sugar_level": sugar, "ice_level": ice,
                "topping_ids": s_ids, "topping_names": [t_map[i]["name"] for i in s_ids],
                "unit_price": unit, "qty": qty, "line_total": unit * qty, "note": note.strip(),
            })
        st.rerun()


def render_pos(user: dict) -> None:
    st.session_state.setdefault("cart", [])
    st.session_state.setdefault("favorites", set())
    st.session_state.setdefault("pos_idem", secrets.token_hex(12))
    st.session_state.setdefault("pos_ot", "dine_in")
    st.session_state.setdefault("pos_pm", "cash")

    with bk.get_conn() as conn:
        cats = [dict(r) for r in conn.execute("SELECT name FROM categories WHERE active = 1 ORDER BY sort_order").fetchall()]
        prods = [dict(r) for r in conn.execute("SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id = p.category_id ORDER BY p.active DESC, c.sort_order, p.id").fetchall()]
        sizes = [dict(r) for r in conn.execute("SELECT id, code, name, extra_price FROM sizes WHERE active = 1 ORDER BY sort_order").fetchall()]
        tops = [dict(r) for r in conn.execute("SELECT id, name, price FROM toppings WHERE active = 1 ORDER BY name").fetchall()]

    cart, favs = st.session_state["cart"], st.session_state["favorites"]
    col_l, col_r = st.columns([3.3, 1.9], gap="large")

    with col_l:
        if bk.BANNER_IMG.exists():
            st.image(str(bk.BANNER_IMG), width="stretch")
        c_cat, c_q = st.columns([2.6, 1.2])
        sel_cat = c_cat.segmented_control("DM", ["Tất cả"] + [c["name"] for c in cats], default="Tất cả", label_visibility="collapsed") or "Tất cả"
        q = c_q.text_input("Tìm", placeholder="Tìm tên món...", label_visibility="collapsed")
        filtered = [p for p in prods if (sel_cat == "Tất cả" or p["category_name"] == sel_cat) and (not q.strip() or q.lower() in p["name"].lower())]

        pages = max(1, math.ceil(len(filtered) / 8))
        cur_p = min(pages, st.session_state.get("pos_page", 1))
        items = filtered[(cur_p - 1) * 8 : cur_p * 8]
        for rs in range(0, len(items), 4):
            cols = st.columns(4, gap="small")
            for idx, pr in enumerate(items[rs : rs + 4]):
                with cols[idx], st.container(border=True):
                    st.image(bk.resolve_product_image(pr["image_path"]), width="stretch")
                    b = "<span class='badge-pill badge-active'>Còn bán</span>" if pr["active"] else "<span class='badge-pill badge-inactive'>Tạm hết</span>"
                    t = f"<span class='badge-pill badge-highlight'>{pr['badge']}</span>" if pr["badge"] else ""
                    st.markdown(f"{b}{t}<div class='pos-title'>{pr['name']}</div>", unsafe_allow_html=True)
                    pc, bc, fc = st.columns([2.2, 1.2, 1])
                    pc.markdown(f"<div class='pos-price'>{bk.money(pr['base_price'])}</div>", unsafe_allow_html=True)
                    if bc.button("+", key=f"add_{pr['id']}", type="primary", disabled=not pr["active"]):
                        customize_dialog(pr, sizes, tops)
                    is_f = pr["id"] in favs
                    if fc.button("♥" if is_f else "♡", key=f"fav_{pr['id']}"):
                        favs.discard(pr["id"]) if is_f else favs.add(pr["id"])
                        st.rerun()

    with col_r, st.container(border=True):
        h1, h2 = st.columns([1.4, 1])
        h1.markdown("### Hóa đơn mới")
        h2.markdown(f"<div style='text-align:right;color:#64748B;font-size:12px;padding-top:8px'>{datetime.now(ZoneInfo(bk.TIMEZONE)).strftime('%d/%m/%Y - %H:%M')}</div>", unsafe_allow_html=True)
        otc = st.columns(3)
        for i, (k, lbl) in enumerate(bk.ORDER_TYPES.items()):
            if otc[i].button(lbl, key=f"ot_{k}", type="primary" if st.session_state["pos_ot"] == k else "secondary", use_container_width=True):
                st.session_state["pos_ot"] = k; st.rerun()
        st.divider()

        for i, it in enumerate(cart):
            ct, cd, ca = st.columns([0.9, 2.8, 1.8])
            ct.image(bk.resolve_product_image(it.get("image_path")), width="stretch")
            tp = f" · {', '.join(it['topping_names'])}" if it["topping_names"] else ""
            cd.markdown(f"**{it['product_name']}**<br><span style='font-size:11px;color:#64748B'>Size {it['size_code']} · {it['sugar_level']} đường · {it['ice_level']}{tp}</span>", unsafe_allow_html=True)
            bm, bq, bp, bx = ca.columns([1, 0.8, 1, 1])
            if bm.button("-", key=f"m_{i}"):
                it["qty"] -= 1
                if it["qty"] <= 0: cart.pop(i)
                else: it["line_total"] = it["unit_price"] * it["qty"]
                st.rerun()
            bq.markdown(f"<div style='text-align:center;padding-top:6px;font-weight:600'>{it['qty']}</div>", unsafe_allow_html=True)
            if bp.button("+", key=f"p_{i}"):
                it["qty"] += 1; it["line_total"] = it["unit_price"] * it["qty"]; st.rerun()
            if bx.button("×", key=f"x_{i}"):
                cart.pop(i); st.rerun()
            ca.markdown(f"<div style='text-align:right;font-weight:700;font-size:13px'>{bk.money(it['line_total'])}</div>", unsafe_allow_html=True)

        st.divider()
        sub = sum(i["line_total"] for i in cart)
        pc1, pc2 = st.columns([2, 1])
        promo = pc1.text_input("Mã giảm giá", placeholder="ATELIER10 / GIAM20K", label_visibility="collapsed")
        disc, ap_promo = 0, ""
        if promo.strip() and sub > 0:
            try:
                disc, ap_promo = bk.lookup_promo_discount(promo, sub)
                pc2.success(f"-{bk.money(disc)}")
            except ValueError:
                pc2.error("Sai mã")
        elif (user["role"] == "admin" or user.get("can_discount")) and sub > 0:
            disc = bk.calc_discount_amount(sub, "amount", int(pc2.number_input("Giảm", 0, step=1000, label_visibility="collapsed")))

        st.markdown(f"<div style='display:flex;justify-content:space-between'><span>Tạm tính</span><strong>{bk.money(sub)}</strong></div><div style='display:flex;justify-content:space-between'><span>Giảm giá</span><span>-{bk.money(disc)}</span></div>", unsafe_allow_html=True)
        pmc = st.columns(3)
        for i, (k, lbl) in enumerate(bk.PAYMENT_METHODS.items()):
            if pmc[i].button(lbl, key=f"pm_{k}", type="primary" if st.session_state["pos_pm"] == k else "secondary", use_container_width=True):
                st.session_state["pos_pm"] = k; st.rerun()

        pm = st.session_state["pos_pm"]
        pre = bk.calc_bill_totals([i["line_total"] for i in cart], disc, 0, pm)
        tendered = int(st.number_input("Khách đưa (đ)", 0, step=5000, value=pre["total"])) if pm == "cash" and pre["total"] > 0 else 0
        tot = bk.calc_bill_totals([i["line_total"] for i in cart], disc, tendered, pm)
        st.markdown(f"<div style='display:flex;justify-content:space-between;align-items:center;margin:8px 0'><strong>Tổng thanh toán</strong><span style='font-size:22px;font-weight:700;color:#B47B2B'>{bk.money(tot['total'])}</span></div>", unsafe_allow_html=True)
        if pm == "cash" and tot["total"] > 0:
            st.error(f"Còn thiếu {bk.money(tot['shortfall'])}") if tot["shortfall"] > 0 else st.caption(f"Tiền thừa: **{bk.money(tot['change_amount'])}**")

        if st.button(f"Thanh toán  {bk.money(tot['total'])}  →", type="primary", disabled=not cart or (pm == "cash" and tot["shortfall"] > 0), use_container_width=True):
            det = bk.create_order(user, cart, pm, tendered, disc, ap_promo, st.session_state["pos_ot"], st.session_state["pos_idem"])
            pdf = bk.generate_receipt_pdf(det["order"], det["items"], det["payment"])
            st.session_state["last_pdf"] = {"code": det["order"]["order_code"], "bytes": pdf.read_bytes(), "name": pdf.name}
            st.session_state["cart"], st.session_state["pos_idem"] = [], secrets.token_hex(12)
            st.rerun()

        if "last_pdf" in st.session_state:
            lp = st.session_state["last_pdf"]
            st.success(f"Đã lưu đơn #{lp['code']}")
            st.download_button(f"Tải hóa đơn PDF ({lp['name']})", lp["bytes"], lp["name"], "application/pdf", use_container_width=True)


def render_orders(user: dict) -> None:
    st.title("Lịch sử hóa đơn")
    with bk.get_conn() as conn:
        q = "SELECT o.*, COALESCE(p.method,'cash') AS method FROM orders o LEFT JOIN payments p ON p.order_id = o.id"
        params = () if user["role"] == "admin" else (user["id"],)
        if user["role"] != "admin":
            q += " WHERE o.user_id = ?"
        rows = [dict(r) for r in conn.execute(q + " ORDER BY o.id DESC LIMIT 200", params).fetchall()]
    if not rows:
        st.info("Chưa có hóa đơn nào."); return
    st.dataframe([{"Mã đơn": r["order_code"], "Thời gian": r["created_at"][:19].replace("T", " "), "Thu ngân": r["cashier_name_snapshot"], "Tổng": bk.money(r["total"]), "Thanh toán": bk.PAYMENT_METHODS.get(r["method"], r["method"]), "Trạng thái": bk.ORDER_STATUS_LABELS.get(r["status"], r["status"])} for r in rows], use_container_width=True, hide_index=True)
    sel = st.selectbox("Xem & tải PDF hóa đơn", [r["id"] for r in rows], format_func=lambda i: next(r["order_code"] for r in rows if r["id"] == i))
    det = bk.get_order_detail(sel, user)
    if det:
        pdf = bk.generate_receipt_pdf(det["order"], det["items"], det["payment"])
        st.download_button(f"Xuất lại PDF ({pdf.name})", pdf.read_bytes(), pdf.name, "application/pdf", type="primary")


def render_revenue(user: dict) -> None:
    bk.require_admin(user)
    st.title("Doanh thu & Báo cáo")
    c1, c2 = st.columns(2)
    sd, ed = c1.date_input("Từ ngày", date.today() - timedelta(days=29)), c2.date_input("Đến ngày", date.today())
    b = bk.get_analytics_bundle(user, sd.isoformat(), ed.isoformat())
    k = b["kpis"]
    cols = st.columns(5)
    for col, (lbl, val) in zip(cols, [("Doanh thu", bk.money(k["total_revenue"])), ("Số đơn", str(k["total_orders"])), ("Đơn TB", bk.money(k["avg_order"])), ("Số ly", str(k["total_cups"])), ("Lợi nhuận", bk.money(k["total_profit"]))]):
        col.markdown(f"<div class='kpi-card'><div class='kpi-label'>{lbl}</div><div class='kpi-value'>{val}</div></div>", unsafe_allow_html=True)
    if not b["orders_df"].empty:
        rev_df = b["orders_df"].groupby("day", as_index=False)["total"].sum()
        st.plotly_chart(px.bar(rev_df, x="day", y="total", color_discrete_sequence=["#0F1E36"]), use_container_width=True)
    c_ex, c_bk = st.columns(2)
    c_ex.download_button("Xuất Excel (.xlsx)", bk.export_report_excel(b), f"BaoCao_{sd}_{ed}.xlsx", use_container_width=True, type="primary")
    if c_bk.button("Sao lưu SQLite ngay", use_container_width=True):
        p = bk.backup_database()
        st.download_button(f"Tải {p.name}", p.read_bytes(), p.name)


def render_products(user: dict) -> None:
    bk.require_admin(user)
    st.title("Quản lý Sản phẩm, Size & Topping")
    t1, t2 = st.tabs(["Sản phẩm", "Topping & Size"])
    with t1:
        with bk.get_conn() as conn:
            cats = [dict(r) for r in conn.execute("SELECT id, name FROM categories ORDER BY sort_order").fetchall()]
            prods = [dict(r) for r in conn.execute("SELECT p.*, c.name AS cat_name FROM products p JOIN categories c ON c.id = p.category_id ORDER BY p.id DESC").fetchall()]
        with st.expander("Thêm sản phẩm mới"):
            with st.form("add_p", clear_on_submit=True):
                cm = {c["id"]: c["name"] for c in cats}
                sku, name = st.text_input("Mã SKU"), st.text_input("Tên món")
                cid = st.selectbox("Danh mục", list(cm), format_func=lambda i: cm[i])
                bp = int(st.number_input("Giá bán", 0, step=1000, value=45000))
                up = st.file_uploader("Ảnh (PNG/JPG)", type=["png", "jpg", "jpeg", "webp"])
                if st.form_submit_button("Lưu", type="primary") and sku.strip() and name.strip():
                    img = bk.save_validated_product_image(up.name, up.getvalue()) if up else ""
                    ts = bk.now_iso()
                    with bk.get_conn() as conn:
                        conn.execute("INSERT INTO products (sku, category_id, name, base_price, image_path, active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?)", (sku.strip().upper(), cid, name.strip(), bp, img, ts, ts))
                    st.rerun()
        for p in prods:
            c1, c2, c3, c4 = st.columns([3, 1.5, 1.5, 1.5])
            c1.write(f"**{p['name']}** ({p['cat_name']})")
            c2.write(bk.money(p["base_price"]))
            c3.write("Còn bán" if p["active"] else "Tạm hết")
            if c4.button("Bật / Tắt", key=f"tp_{p['id']}"):
                with bk.get_conn() as conn:
                    conn.execute("UPDATE products SET active = ? WHERE id = ?", (0 if p["active"] else 1, p["id"]))
                st.rerun()
    with t2:
        with bk.get_conn() as conn:
            tops = [dict(r) for r in conn.execute("SELECT * FROM toppings").fetchall()]
        for t in tops:
            c1, c2, c3 = st.columns([3, 2, 1.5])
            c1.write(f"**{t['name']}**"); c2.write(bk.money(t["price"]))
            if c3.button("Bật / Tắt", key=f"tt_{t['id']}"):
                with bk.get_conn() as conn:
                    conn.execute("UPDATE toppings SET active = ? WHERE id = ?", (0 if t["active"] else 1, t["id"]))
                st.rerun()


def render_inventory(user: dict) -> None:
    st.title("Quản lý Tồn kho")
    with bk.get_conn() as conn:
        items = [dict(r) for r in conn.execute("SELECT * FROM inventory_items ORDER BY sku").fetchall()]
    st.dataframe([{"Mã": i["sku"], "Nguyên liệu": i["name"], "Tồn": f"{i['quantity']:g} {i['unit']}", "Trạng thái": "Sắp hết" if i["quantity"] <= i["min_quantity"] else "Đủ"} for i in items], use_container_width=True, hide_index=True)
    if user["role"] == "admin" and items:
        sel = st.selectbox("Cập nhật tồn kho", [i["id"] for i in items], format_func=lambda idx: next(i["name"] for i in items if i["id"] == idx))
        nq = float(st.number_input("Số lượng mới", 0.0, step=0.5, value=10.0))
        if st.button("Lưu tồn kho", type="primary"):
            with bk.get_conn() as conn:
                conn.execute("UPDATE inventory_items SET quantity = ?, updated_at = ? WHERE id = ?", (nq, bk.now_iso(), sel))
            st.rerun()


def render_employees(user: dict) -> None:
    bk.require_admin(user)
    st.title("Quản lý Nhân viên")
    with st.expander("Thêm nhân viên"):
        with st.form("add_emp", clear_on_submit=True):
            u, fn = st.text_input("Tên đăng nhập"), st.text_input("Họ tên")
            role = st.selectbox("Vai trò", ["staff", "admin"], format_func=lambda r: bk.ROLE_LABELS[r])
            pw = st.text_input("Mật khẩu (>=6 ký tự)", type="password")
            if st.form_submit_button("Tạo tài khoản", type="primary"):
                try:
                    bk.create_user_account(u, pw, fn, role)
                    st.success("Đã tạo tài khoản."); st.rerun()
                except Exception as exc:
                    st.error(str(exc))
    with bk.get_conn() as conn:
        users = [dict(r) for r in conn.execute("SELECT id, username, full_name, role, active FROM users").fetchall()]
    for u in users:
        c1, c2, c3, c4 = st.columns([2.5, 1.5, 1.5, 1.5])
        c1.write(f"**{u['full_name']}** (`@{u['username']}`)")
        c2.write(bk.ROLE_LABELS.get(u["role"], u["role"]))
        c3.write("Hoạt động" if u["active"] else "Đã khóa")
        if c4.button("Khóa / Mở", key=f"lk_{u['id']}", disabled=u["id"] == user["id"]):
            with bk.get_conn() as conn:
                conn.execute("UPDATE users SET active = ? WHERE id = ?", (0 if u["active"] else 1, u["id"]))
            st.rerun()


def main() -> None:
    st.set_page_config(page_title="Atelier Tea — MILK TEA & MORE", layout="wide")
    inject_css()
    bk.init_db_and_seed()

    user = st.session_state.get("user")
    if user:
        try:
            user = bk.require_authenticated(user)
            st.session_state["user"] = user
        except bk.PermissionErrorDenied:
            st.session_state.pop("user", None)
            user = None

    if not user:
        if not bk.bootstrap_admin_from_env():
            _, col, _ = st.columns([1, 1.3, 1])
            with col:
                st.title("Thiết lập Quản trị viên ban đầu")
                with st.form("boot"):
                    u, fn = st.text_input("Tên đăng nhập Admin"), st.text_input("Họ tên", value="Quản trị viên")
                    p1, p2 = st.text_input("Mật khẩu (>=6 ký tự)", type="password"), st.text_input("Nhập lại mật khẩu", type="password")
                    if st.form_submit_button("Tạo Admin", type="primary", use_container_width=True):
                        if p1 != p2:
                            st.error("Mật khẩu không khớp.")
                        else:
                            try:
                                bk.create_user_account(u, p1, fn, "admin", True)
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))
            return

        st.session_state.setdefault("login_role_tab", "admin")
        col_hero, col_form = st.columns([1.05, 1.25], gap="large")
        with col_hero:
            if bk.LOGIN_HERO_IMG.exists():
                st.image(str(bk.LOGIN_HERO_IMG), width="stretch")

        with col_form:
            st.markdown(
                "<div style='text-align:center;margin-top:12px;margin-bottom:18px'>"
                "<div style='font-family:Georgia,serif;font-size:32px;font-weight:700;color:#0F1E36'>Đăng nhập hệ thống</div>"
                "<div style='font-size:13px;color:#64748B;margin-top:4px'>Vui lòng chọn tài khoản và nhập thông tin để tiếp tục</div>"
                "</div>",
                unsafe_allow_html=True,
            )

            rc1, rc2 = st.columns(2, gap="small")
            is_admin_tab = st.session_state["login_role_tab"] == "admin"
            if rc1.button(
                "Admin\nQuản lý toàn hệ thống",
                key="role_tab_admin",
                type="primary" if is_admin_tab else "secondary",
                use_container_width=True,
            ):
                st.session_state["login_role_tab"] = "admin"
                st.rerun()
            if rc2.button(
                "Nhân viên\nBán hàng và tạo hóa đơn",
                key="role_tab_staff",
                type="primary" if not is_admin_tab else "secondary",
                use_container_width=True,
            ):
                st.session_state["login_role_tab"] = "staff"
                st.rerun()

            with st.form("login"):
                u = st.text_input("Tên đăng nhập", placeholder="Nhập tên đăng nhập...")
                p = st.text_input("Mật khẩu", type="password", placeholder="Nhập mật khẩu...")
                f_c1, f_c2 = st.columns(2)
                f_c1.checkbox("Ghi nhớ đăng nhập", value=True)
                f_c2.markdown("<div style='text-align:right;font-size:12px;color:#B47B2B;padding-top:6px'>Quên mật khẩu? Liên hệ Admin</div>", unsafe_allow_html=True)
                if st.form_submit_button("Đăng nhập  →", type="primary", use_container_width=True):
                    auth = bk.authenticate(u, p)
                    if not auth:
                        st.error("Sai tên đăng nhập, mật khẩu hoặc tài khoản đã bị khóa.")
                    elif auth["role"] != st.session_state["login_role_tab"]:
                        st.error(f"Tài khoản này thuộc vai trò {bk.ROLE_LABELS[auth['role']]}. Vui lòng chọn đúng thẻ vai trò.")
                    else:
                        st.session_state["user"] = auth
                        st.rerun()

            st.markdown("<hr style='margin:18px 0 12px 0;border:none;border-top:1px solid #E5E7EB'>", unsafe_allow_html=True)
            b1, b2, b3 = st.columns(3)
            b1.markdown("<div style='text-align:center'><strong style='font-size:13px;color:#0F1E36'>Bán hàng nhanh</strong><br><span style='font-size:11px;color:#64748B'>Tính bill, in hóa đơn</span></div>", unsafe_allow_html=True)
            b2.markdown("<div style='text-align:center'><strong style='font-size:13px;color:#0F1E36'>Quản lý doanh thu</strong><br><span style='font-size:11px;color:#64748B'>Thống kê, báo cáo</span></div>", unsafe_allow_html=True)
            b3.markdown("<div style='text-align:center'><strong style='font-size:13px;color:#0F1E36'>Quản lý sản phẩm</strong><br><span style='font-size:11px;color:#64748B'>Menu, giá, tồn kho</span></div>", unsafe_allow_html=True)
        return

    pages = bk.allowed_pages(user["role"])
    if st.session_state.get("active_page") not in pages:
        st.session_state["active_page"] = pages[0]
    cur = st.session_state["active_page"]

    with st.sidebar:
        if bk.LOGO_IMG.exists():
            _, cl, _ = st.columns([1, 1.5, 1]); cl.image(str(bk.LOGO_IMG), width=64)
        st.markdown("<div style='text-align:center;margin-bottom:16px'><div style='font-family:Georgia,serif;font-size:22px;font-weight:700;color:#E6C98C'>Atelier Tea</div><div style='font-size:10px;letter-spacing:2px;color:#94A3B8'>MILK TEA & MORE</div></div>", unsafe_allow_html=True)
        for p in pages:
            if st.button(bk.PAGE_LABELS[p], key=f"sb_{p}", type="primary" if p == cur else "secondary", use_container_width=True):
                st.session_state["active_page"] = p; st.rerun()
        st.divider()
        if st.button("Đăng xuất", use_container_width=True):
            st.session_state.clear(); st.rerun()

    tl, tc, tr = st.columns([2.4, 1.4, 1.8])
    with tl:
        vis = [p for p in bk.TOPBAR_PAGES if p in pages]
        tcols = st.columns(len(vis))
        for i, p in enumerate(vis):
            if tcols[i].button(bk.PAGE_LABELS[p], key=f"tp_{p}", type="primary" if p == cur else "secondary", use_container_width=True):
                st.session_state["active_page"] = p; st.rerun()
    with tc:
        st.markdown("<div class='topbar-brand'><div class='topbar-brand-title'>Atelier Tea</div><div class='topbar-brand-sub'>MILK TEA & MORE</div></div>", unsafe_allow_html=True)
    with tr:
        init = "".join(w[0].upper() for w in user["full_name"].split()[:2]) or "NV"
        st.markdown(f"<div class='avatar-chip'><div class='avatar-circle'>{init}</div><div><div style='font-size:13px;font-weight:600'>{user['full_name']}</div><div style='font-size:11px;color:#64748B'>{bk.ROLE_LABELS[user['role']]}</div></div></div>", unsafe_allow_html=True)

    st.markdown("<hr style='margin:6px 0 14px 0;border:none;border-top:1px solid #E5E7EB'>", unsafe_allow_html=True)
    handlers = {"pos": render_pos, "orders": render_orders, "revenue": render_revenue, "products": render_products, "inventory": render_inventory, "employees": render_employees}
    handlers[cur](user)


if __name__ == "__main__":
    main()
