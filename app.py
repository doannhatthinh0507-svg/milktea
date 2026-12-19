"""Atelier Tea POS — Main Entrypoint (with Gemini AI Assistant)."""
import hashlib
import html
import inspect
import os
import sys
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import selectinload
import streamlit as st

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    genai = None
    genai_types = None

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

try:
    from assets_bundle import ensure_extracted_assets
    ensure_extracted_assets(BASE_DIR)
except Exception:
    pass

import models as db_models
from models import (
    LOGOS_DIR,
    Inventory,
    Product,
    Topping,
    init_db,
    now_vn,
    seed_initial_data,
)
import services as svc
import ui_pages as ui

GEMINI_MODEL = "gemini-3.5-flash-lite"
_API_KEY_ENV_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VERTEX_AI_KEY")
_FULL = {"width": "stretch"} if "width" in inspect.signature(st.button).parameters else {"use_container_width": True}


def _clean_api_key(raw: str) -> str:
    return str(raw or "").strip().strip('"').strip("'").strip()


def _key_fingerprint(api_key: str) -> str:
    return hashlib.sha256(_clean_api_key(api_key).encode("utf-8")).hexdigest()[:16]


def _get_cached_gateway(api_key: str) -> bool | None:
    try:
        cache = st.session_state.get("gemini_gateway_cache") or {}
        val = cache.get(_key_fingerprint(api_key))
        return val if isinstance(val, bool) else None
    except Exception:
        return None


def _set_cached_gateway(api_key: str, use_vertexai: bool) -> None:
    try:
        cache = dict(st.session_state.get("gemini_gateway_cache") or {})
        cache[_key_fingerprint(api_key)] = bool(use_vertexai)
        st.session_state["gemini_gateway_cache"] = cache
    except Exception:
        pass


def _get_gemini_api_key() -> tuple[str, str]:
    """Resolve Gemini API key securely from session override, env vars, or Streamlit secrets."""
    session_key = _clean_api_key(st.session_state.get("gemini_api_key_override", ""))
    if session_key:
        return session_key, "Phiên hiện tại"

    for env_name in _API_KEY_ENV_NAMES:
        val = _clean_api_key(os.environ.get(env_name, ""))
        if val:
            return val, f"Biến môi trường ({env_name})"

    for secret_name in _API_KEY_ENV_NAMES:
        try:
            val = _clean_api_key(st.secrets.get(secret_name, ""))
        except Exception:
            val = ""
        if val:
            return val, f"Streamlit Secrets ({secret_name})"

    # Support nested TOML sections like [gemini] api_key = "..."
    for section_name in ("gemini", "google", "vertex"):
        try:
            sec = st.secrets.get(section_name)
            if sec:
                for field in ("api_key", "API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "VERTEX_AI_KEY"):
                    val = _clean_api_key(sec.get(field, ""))
                    if val:
                        return val, f"Streamlit Secrets ({section_name}.{field})"
        except Exception:
            pass

    return "", "Chưa cấu hình"


def _detect_api_mode(api_key: str) -> str:
    key = _clean_api_key(api_key)
    if not key:
        return "Chưa cấu hình"
    cached = _get_cached_gateway(key)
    if cached is True:
        return "Vertex AI Express Mode"
    if cached is False:
        return "Gemini API (AI Studio)"
    if key.startswith("AQ."):
        return "Tự động (AI Studio / Vertex AI)"
    return "Gemini API (AI Studio)"


def _candidate_gateways(api_key: str, key_source: str = "") -> list[bool]:
    """Return ordered list of vertexai flags to try for this key."""
    clean_key = _clean_api_key(api_key)
    cached = _get_cached_gateway(clean_key)
    if cached is not None:
        return [cached, not cached] if clean_key.startswith("AQ.") else [cached]
    if clean_key.startswith("AQ."):
        # Both Google AI Studio (new Auth Keys since 2026) and Vertex AI Express keys start with AQ.
        if "VERTEX_AI_KEY" in key_source or "vertex." in key_source:
            return [True, False]
        return [False, True]
    return [False]


def _build_gemini_client(api_key: str, vertexai: bool = False):
    """Create a google-genai Client for either Gemini Developer API (vertexai=False) or Vertex AI Express (vertexai=True)."""
    if genai is None:
        raise RuntimeError(
            "Chưa cài đặt thư viện `google-genai`. Vui lòng cài đặt lại từ `requirements.txt`."
        )
    clean_key = _clean_api_key(api_key)
    if not clean_key:
        raise ValueError("Chưa cấu hình Gemini API Key.")
    return genai.Client(vertexai=bool(vertexai), api_key=clean_key)


def _should_retry_alternate_gateway(exc: Exception) -> bool:
    upper = str(exc).upper()
    return any(
        tok in upper
        for tok in (
            "401",
            "403",
            "PERMISSION_DENIED",
            "API_KEY_SERVICE_BLOCKED",
            "UNAUTHENTICATED",
            "ACCESS_TOKEN_TYPE_UNSUPPORTED",
            "CREDENTIALS_MISSING",
        )
    )


def _build_store_context(SessionFactory, user: dict) -> str:
    """Build RBAC-safe live store context from the POS database for Gemini."""
    settings = svc.get_store_settings(SessionFactory)
    is_admin = user.get("role") == "admin"

    with SessionFactory() as db:
        products = db.scalars(
            select(Product)
            .options(selectinload(Product.category), selectinload(Product.sizes))
            .where(Product.is_active.is_(True))
            .order_by(Product.category_id, Product.id)
        ).all()
        toppings = db.scalars(
            select(Topping).where(Topping.is_active.is_(True)).order_by(Topping.id)
        ).all()
        inventories = (
            db.scalars(select(Inventory).order_by(Inventory.id)).all() if is_admin else []
        )

    size_order = {"S": 0, "M": 1, "L": 2}
    menu_lines: list[str] = []
    for p in products:
        cat_name = p.category.name if p.category else "Khác"
        sizes_sorted = sorted(p.sizes, key=lambda s: size_order.get(s.size_name, 99))
        if sizes_sorted:
            price_str = " / ".join(
                f"{s.size_name}: {svc.money(int(p.base_price) + int(s.additional_price))}"
                for s in sizes_sorted
            )
        else:
            price_str = svc.money(int(p.base_price))
        tags = []
        if p.is_featured:
            tags.append("Nổi bật")
        if p.is_new:
            tags.append("Món mới")
        tag_str = f" [{', '.join(tags)}]" if tags else ""
        desc_str = f" — {p.description}" if p.description else ""
        menu_lines.append(f"- [{cat_name}] {p.name} ({p.sku}){tag_str}: {price_str}{desc_str}")

    topping_lines = [f"- {t.name}: +{svc.money(int(t.price))}" for t in toppings]

    sections = [
        "Bạn là Trợ lý AI chính thức của hệ thống POS Atelier Tea – Milk Tea & More.",
        "Quy tắc bắt buộc:",
        "1. Trả lời bằng tiếng Việt tự nhiên, lịch sự, súc tích, trình bày rõ ràng theo gạch đầu dòng khi phù hợp.",
        "2. Chỉ sử dụng đúng tên món, giá tiền, topping và số liệu trong dữ liệu cửa hàng bên dưới; không tự bịa món hoặc giá không có trong menu.",
        "3. Luôn ghi giá theo định dạng VNĐ (ví dụ: 45.000đ) và nêu rõ size nếu khách chưa chọn size.",
        "",
        "=== THÔNG TIN CỬA HÀNG ===",
        f"- Tên quán: {settings.get('store_name', svc.STORE_NAME)}",
        f"- Địa chỉ: {settings.get('store_address', svc.STORE_ADDRESS)}",
        f"- Hotline: {settings.get('store_phone', svc.STORE_PHONE)}",
        f"- Thanh toán hỗ trợ: {', '.join(svc.PAYMENT_METHODS)} (Chuyển khoản có VietQR tự động điền sẵn số tiền qua {settings.get('bank_name', 'Vietcombank')}, STK {settings.get('account_number', '')}, chủ TK {settings.get('account_holder', '')}).",
        f"- Hình thức đơn: {', '.join(svc.ORDER_TYPES)}",
        f"- Mức đường: {', '.join(svc.SUGAR_LEVELS)} | Mức đá: {', '.join(svc.ICE_LEVELS)}",
        f"- Người đang trò chuyện: {user.get('full_name', '')} (Vai trò: {svc.ROLE_LABELS.get(user.get('role', 'staff'), 'Nhân viên')})",
        "",
        "=== THỰC ĐƠN ĐANG BÁN ===",
        *(menu_lines or ["- Hiện chưa có món đang bán."]),
        "",
        "=== TOPPING ĐANG BÁN ===",
        *(topping_lines or ["- Hiện chưa có topping."]),
    ]

    if is_admin:
        low_inv = [i for i in inventories if float(i.quantity) <= float(i.minimum_quantity)]
        inv_lines = [
            f"- {i.ingredient_name}: còn {i.quantity:g} {i.unit} (ngưỡng tối thiểu {i.minimum_quantity:g} {i.unit})"
            + (" [SẮP HẾT]" if float(i.quantity) <= float(i.minimum_quantity) else "")
            for i in inventories
        ]
        today = now_vn().date()
        revenue_lines: list[str] = []
        try:
            bundle = svc.get_dashboard_analytics(SessionFactory, user, today, today)
            kpis = bundle["kpis"]
            revenue_lines.extend([
                f"- Doanh thu hôm nay ({today.strftime('%d/%m/%Y')}): {svc.money(kpis['today_revenue'])} ({kpis['total_orders']} đơn hoàn thành, {kpis['total_cups']} ly, {kpis['total_cancelled']} đơn hủy)",
                f"- Lợi nhuận gộp hôm nay: {svc.money(kpis['gross_profit'])} (biên lợi nhuận {kpis['profit_margin']}%)",
                f"- Doanh thu tháng hiện tại: {svc.money(kpis['month_revenue'])}",
            ])
            items_df = bundle.get("items_df")
            if items_df is not None and not items_df.empty:
                top_items = (
                    items_df.groupby("product_name", as_index=False)["quantity"]
                    .sum()
                    .sort_values("quantity", ascending=False)
                    .head(5)
                )
                top_str = ", ".join(
                    f"{row['product_name']} ({int(row['quantity'])} ly)"
                    for _, row in top_items.iterrows()
                )
                revenue_lines.append(f"- Top bán chạy hôm nay: {top_str}")
        except Exception:
            revenue_lines.append("- Không thể tải thống kê doanh thu hiện tại.")

        sections.extend([
            "",
            f"=== TỒN KHO NGUYÊN LIỆU ({len(low_inv)} MẶT HÀNG SẮP HẾT) ===",
            *(inv_lines or ["- Chưa có dữ liệu tồn kho."]),
            "",
            "=== BÁO CÁO DOANH THU (CHỈ DÀNH CHO ADMIN) ===",
            *revenue_lines,
        ])
    else:
        sections.extend([
            "",
            "Lưu ý phân quyền: Người dùng hiện tại là Nhân viên (staff), KHÔNG có quyền xem báo cáo doanh thu, lợi nhuận gộp hay chi tiết tài chính nội bộ. Nếu được hỏi về doanh thu/lợi nhuận, hãy lịch sự hướng dẫn liên hệ Admin.",
        ])

    return "\n".join(sections)


def _ask_gemini(
    api_key: str,
    system_prompt: str,
    history: list[dict],
    user_message: str,
    key_source: str = "",
) -> str:
    """Send conversation history and user message to Gemini, auto-routing AI Studio vs Vertex AI Express."""
    contents = []
    for msg in history[-12:]:
        if msg.get("is_welcome"):
            continue
        text = str(msg.get("content", "")).strip()
        if not text:
            continue
        role = "user" if msg.get("role") == "user" else "model"
        # Ensure contents always start with a user turn
        if not contents and role != "user":
            continue
        contents.append(
            genai_types.Content(
                role=role,
                parts=[genai_types.Part.from_text(text=text)],
            )
        )

    contents.append(
        genai_types.Content(
            role="user",
            parts=[genai_types.Part.from_text(text=user_message.strip())],
        )
    )

    gateways = _candidate_gateways(api_key, key_source)
    last_exc: Exception | None = None
    for idx, use_vertexai in enumerate(gateways):
        try:
            client = _build_gemini_client(api_key, vertexai=use_vertexai)
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.4,
                    max_output_tokens=1024,
                ),
            )
            reply = (getattr(response, "text", None) or "").strip()
            if not reply:
                raise RuntimeError("Gemini không trả về nội dung phản hồi. Vui lòng thử lại.")
            _set_cached_gateway(api_key, use_vertexai)
            return reply
        except Exception as exc:
            last_exc = exc
            if idx + 1 < len(gateways) and _should_retry_alternate_gateway(exc):
                continue
            raise

    assert last_exc is not None
    raise last_exc


def _format_gemini_error(exc: Exception, api_key: str = "") -> str:
    msg = str(exc)
    clean_key = _clean_api_key(api_key)
    if clean_key and clean_key in msg:
        msg = msg.replace(clean_key, "***")
    short_detail = " ".join(msg.split())[:240]
    upper = msg.upper()
    if any(tok in upper for tok in ("401", "403", "API_KEY_INVALID", "PERMISSION_DENIED", "ACCESS_TOKEN_TYPE_UNSUPPORTED")):
        return (
            "Không thể xác thực Gemini API Key (401/403). Vui lòng kiểm tra lại key đã lưu trong Secrets "
            "(đúng đầy đủ ký tự, không bị thu hồi hoặc khóa API), quyền truy cập model "
            f"`{GEMINI_MODEL}`, hoặc tạo key mới.\n\n*Chi tiết lỗi:* `{short_detail}`"
        )
    if any(tok in upper for tok in ("429", "RESOURCE_EXHAUSTED", "QUOTA", "RATE")):
        return (
            "API Key hiện đã đạt giới hạn lượt gọi (429/Quota). Vui lòng đợi một lát rồi thử lại.\n\n"
            f"*Chi tiết lỗi:* `{short_detail}`"
        )
    if any(tok in upper for tok in ("404", "NOT_FOUND")):
        return (
            f"Không tìm thấy model `{GEMINI_MODEL}` với API Key hiện tại. "
            "Vui lòng kiểm tra dự án Google Cloud / AI Studio đã bật model này chưa.\n\n"
            f"*Chi tiết lỗi:* `{short_detail}`"
        )
    return f"Lỗi khi gọi Gemini AI: `{short_detail}`"


def render_chatbot_page(SessionFactory, user: dict) -> None:
    """Render the Atelier Tea AI Assistant powered by Gemini."""
    is_admin = user.get("role") == "admin"
    api_key, key_source = _get_gemini_api_key()
    api_mode = _detect_api_mode(api_key)

    chat_state_key = f"ai_chat_messages_{user['id']}"
    if chat_state_key not in st.session_state:
        welcome_scope = (
            "tư vấn thực đơn, gợi ý combo & topping, kiểm tra nguyên liệu sắp hết và tóm tắt doanh thu hôm nay"
            if is_admin
            else "tư vấn thực đơn, mức đường/đá, gợi ý combo & topping và hướng dẫn thao tác bán hàng POS"
        )
        st.session_state[chat_state_key] = [
            {
                "role": "assistant",
                "is_welcome": True,
                "content": (
                    f"Xin chào **{user['full_name']}**! Mình là **Trợ lý AI Atelier Tea** "
                    f"(chạy trên `{GEMINI_MODEL}`).\n\n"
                    f"Mình có thể hỗ trợ bạn {welcome_scope}. Hãy chọn câu hỏi gợi ý hoặc nhập câu hỏi ở ô bên dưới."
                ),
            }
        ]

    # Top status banner + Clear chat button
    c_info, c_clear = st.columns([4.4, 1.1], vertical_alignment="center")
    status_color = "#2D9468" if (api_key and genai is not None) else "#C65D55"
    status_bg = "#ECF8F2" if (api_key and genai is not None) else "#FDF0EF"
    status_text = (
        f"Sẵn sàng · {api_mode} ({key_source})"
        if (api_key and genai is not None)
        else ("Thiếu thư viện google-genai" if genai is None else "Chưa cấu hình API Key")
    )
    scope_label = "Menu · Kho · Doanh thu" if is_admin else "Menu · Tư vấn bán hàng"

    c_info.markdown(
        f"<div style='display:flex;flex-wrap:wrap;align-items:center;gap:10px;padding:10px 14px;"
        f"background:#FFFFFF;border:1px solid #E7E1D7;border-radius:12px'>"
        f"<span style='font-weight:700;font-size:13px;color:#142B46'>Model: <code>{html.escape(GEMINI_MODEL)}</code></span>"
        f"<span style='font-size:12px;font-weight:600;padding:2px 10px;border-radius:999px;"
        f"background:{status_bg};color:{status_color}'>{html.escape(status_text)}</span>"
        f"<span style='font-size:12px;color:#81796D'>Ngữ cảnh trực tiếp: <strong>{scope_label}</strong></span>"
        f"</div>",
        unsafe_allow_html=True,
    )
    if c_clear.button("Xóa hội thoại", key="ai_clear_chat", icon=":material/delete_sweep:", **_FULL):
        st.session_state.pop(chat_state_key, None)
        st.rerun()

    if genai is None:
        st.error(
            "Thư viện `google-genai` chưa được cài đặt. "
            "Vui lòng cập nhật `requirements.txt` với `google-genai>=1.51.0` và khởi động lại ứng dụng."
        )

    # Secure API Key configuration panel (never hardcoded in source code)
    with st.expander("Cấu hình Gemini API Key", expanded=not bool(api_key), icon=":material/key:"):
        st.caption(
            "Tự động hỗ trợ cả **Google AI Studio Key** (`AQ.` / `AIza...`) và **Vertex AI Express Key** (`AQ.`). "
            "Khi triển khai trên Streamlit Cloud, khuyến nghị lưu `GEMINI_API_KEY = \"...\"` trong **Settings → Secrets** "
            "thay vì viết trực tiếp vào mã nguồn."
        )
        with st.form("ai_api_key_form", clear_on_submit=True):
            entered_key = st.text_input(
                "Gemini / Vertex AI API Key (chỉ lưu tạm trong phiên hiện tại)",
                type="password",
                placeholder="Dán API Key (AQ.... hoặc AIza...) rồi bấm Lưu",
            )
            f_col1, f_col2 = st.columns([1.4, 2.6], vertical_alignment="center")
            save_clicked = f_col1.form_submit_button(
                "Lưu cho phiên này",
                type="primary",
                **_FULL,
            )
            f_col2.caption("API Key nhập tại đây chỉ tồn tại trong bộ nhớ phiên làm việc và tự xóa khi đăng xuất.")

        if save_clicked:
            cleaned = _clean_api_key(entered_key)
            if not cleaned:
                st.warning("Vui lòng nhập API Key hợp lệ trước khi lưu.")
            else:
                st.session_state["gemini_api_key_override"] = cleaned
                st.rerun()

        if st.session_state.get("gemini_api_key_override"):
            if st.button("Xóa key đã nhập trong phiên", key="ai_clear_session_key", icon=":material/lock_reset:"):
                st.session_state.pop("gemini_api_key_override", None)
                st.rerun()

    # Quick-prompt buttons (2x2 grid for single-line crisp rendering)
    quick_prompts = (
        [
            ("Gợi ý món ít ngọt bán chạy", "Gợi ý giúp mình 3 món trà hoặc trà sữa ít ngọt đang bán chạy và kèm mức đường/đá phù hợp."),
            ("Tư vấn combo trà sữa + topping", "Tư vấn 2 combo trà sữa kết hợp topping ngon nhất của Atelier Tea kèm tổng giá size M và L."),
            ("Kiểm tra nguyên liệu sắp hết", "Kiểm tra tồn kho hiện tại giúp mình: có nguyên liệu nào sắp hết hoặc cần ưu tiên nhập thêm không?"),
            ("Tóm tắt doanh thu hôm nay", "Tóm tắt nhanh doanh thu hôm nay, số đơn, số ly, lợi nhuận gộp và món bán chạy nhất."),
        ]
        if is_admin
        else [
            ("Gợi ý món ít ngọt thanh mát", "Gợi ý giúp mình 3 món ít ngọt, thanh mát dễ uống cho khách lần đầu đến Atelier Tea."),
            ("Tư vấn combo trà sữa + topping", "Tư vấn 2 combo trà sữa + topping ngon nhất của quán kèm giá size M và size L."),
            ("Món nổi bật & món mới hôm nay", "Liệt kê các món nổi bật và món mới nhất trên thực đơn cùng mức giá để mình tư vấn khách."),
            ("Hướng dẫn thanh toán VietQR", "Tóm tắt nhanh quy trình thanh toán chuyển khoản VietQR và xuất hóa đơn tại quầy Atelier Tea."),
        ]
    )

    clicked_prompt = None
    row1 = st.columns(2)
    row2 = st.columns(2)
    for idx, (btn_label, full_prompt) in enumerate(quick_prompts):
        target_col = row1[idx] if idx < 2 else row2[idx - 2]
        if target_col.button(btn_label, key=f"ai_qp_{idx}", icon=":material/auto_awesome:", **_FULL):
            clicked_prompt = full_prompt

    st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)

    # Render chat transcript
    messages: list[dict] = st.session_state[chat_state_key]
    for msg in messages:
        avatar = "👤" if msg["role"] == "user" else "🍃"
        with st.chat_message(msg["role"], avatar=avatar):
            st.markdown(msg["content"])

    input_placeholder = (
        "Hỏi Trợ lý AI về thực đơn, combo, tồn kho, doanh thu..."
        if is_admin
        else "Hỏi Trợ lý AI về thực đơn, giá món, gợi ý combo & topping..."
    )
    typed_prompt = st.chat_input(input_placeholder, key="ai_chat_input")
    user_prompt = (typed_prompt or clicked_prompt or "").strip()

    if user_prompt:
        if genai is None:
            st.error("Không thể gửi câu hỏi vì thiếu thư viện `google-genai`.")
            return
        if not api_key:
            st.warning(
                "Vui lòng nhập **Gemini API Key** ở mục **Cấu hình Gemini API Key** phía trên "
                "(hoặc thêm `GEMINI_API_KEY` vào Streamlit Secrets) để bắt đầu trò chuyện."
            )
            return

        with st.chat_message("user", avatar="👤"):
            st.markdown(user_prompt)

        with st.chat_message("assistant", avatar="🍃"):
            with st.spinner(f"Đang hỏi {GEMINI_MODEL}..."):
                try:
                    system_prompt = _build_store_context(SessionFactory, user)
                    reply = _ask_gemini(api_key, system_prompt, messages, user_prompt, key_source=key_source)
                except Exception as exc:
                    st.error(_format_gemini_error(exc, api_key=api_key))
                    return
            st.markdown(reply)

        messages.append({"role": "user", "content": user_prompt})
        messages.append({"role": "assistant", "content": reply})


PAGE_LABELS = {
    **svc.PAGE_LABELS,
    "chatbot": "Trợ lý AI",
}

PAGE_HANDLERS = {
    "pos": ui.render_pos_page,
    "orders": ui.render_orders_page,
    "revenue": ui.render_revenue_page,
    "products": ui.render_products_page,
    "inventory": ui.render_inventory_page,
    "employees": ui.render_employees_page,
    "chatbot": render_chatbot_page,
}

NAV_ICONS = {
    "pos": ":material/shopping_cart:",
    "orders": ":material/receipt_long:",
    "revenue": ":material/bar_chart:",
    "products": ":material/inventory_2:",
    "inventory": ":material/layers:",
    "employees": ":material/group:",
    "chatbot": ":material/smart_toy:",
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

    pages = svc.allowed_pages(session_user["role"]) + ["chatbot"]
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
                PAGE_LABELS[p],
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
        f"<span style='font-family:Playfair Display,Georgia,serif;font-size:24px;font-weight:700;color:#142B46;white-space:nowrap'>{PAGE_LABELS[current_page]}</span>"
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

    if current_page != "chatbot" and not svc.can_access(session_user["role"], current_page):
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
