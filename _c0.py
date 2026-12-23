# Магазин «Сулайман-Тоо» — Модуль: Клиенты и рассрочки
# Версия: 1.18 (график по месяцам + оплата вперёд на будущие месяцы)

import streamlit as st
import pandas as pd
from datetime import datetime
from database import supabase
import os


def parse_due(value):
    if not value:
        return None
    text = str(value)[:10]
    if ".00." in text:
        text = text.replace(".00.", f".{datetime.now().strftime('%m')}.")
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except Exception:
            continue
    return None



def ids_match(a, b):
    if a is None or b is None:
        return False
    if a == b:
        return True
    sa, sb = str(a).strip(), str(b).strip()
    if sa == sb:
        return True
    try:
        return float(sa) == float(sb)
    except (TypeError, ValueError):
        return False


def add_months(start_date, months, pay_day):
    year = start_date.year
    month = start_date.month + months
    while month > 12:
        month -= 12
        year += 1
    day = min(int(pay_day), 28)
    return datetime(year, month, day).date()


def show_clients_page():
    st.title("👥 Клиенты и рассрочки")
    user_role = st.session_state.get("user", {}).get("role", "Кассир")

    tab_work, tab_base, tab_extra = st.tabs([
        "💳 Рассрочки",
        "🗂️ База клиентов",
        "📄 Аналитика и договор",
    ])

    try:
        clients = supabase.table("clients").select("*").order("fio").execute().data or []
        sales = supabase.table("sales").select("*").eq("payment", "Рассрочка").execute().data or []
        payments = supabase.table("credit_payments").select("*").execute().data or []
    except Exception as e:
        st.error(f"Ошибка загрузки: {e}")
        return

    clients_map = {c["id"]: c for c in clients}
    today = datetime.now().date()

    with tab_work:
        show_work_tab(user_role, clients, clients_map, sales, payments, today)
    with tab_base:
        show_base_tab(clients)
    with tab_extra:
        show_extra_tab(user_role, clients, clients_map, sales, payments)


RECEIPT_KEY = "payment_receipt"


def client_debts(sales, payments, today):
    by_client = {}
    for sale in sales:
        cid = sale.get("client_id")
        if not cid:
            continue
        sale_pays = [p for p in payments if ids_match(p.get("sale_id"), sale.get("id"))]
        paid = sum(float(p.get("amount_paid", 0) or 0) for p in sale_pays)
        debt = float(sale.get("credit_balance", 0) or 0) - paid
        unpaid = [p for p in sale_pays if float(p.get("amount_expected", 0) or 0) - float(p.get("amount_paid", 0) or 0) > 0.5]
        unpaid = sorted(unpaid, key=lambda p: parse_due(p.get("due_date")) or today)
        next_due = parse_due(unpaid[0].get("due_date")) if unpaid else None
        next_left = 0.0
        if unpaid:
            next_left = float(unpaid[0].get("amount_expected", 0) or 0) - float(unpaid[0].get("amount_paid", 0) or 0)
        item = by_client.setdefault(cid, {"debt": 0.0, "next_due": None, "next_left": 0.0, "sales": []})
        item["debt"] += debt
        item["sales"].append(sale)
        if next_due and (item["next_due"] is None or next_due < item["next_due"]):
            item["next_due"] = next_due
            item["next_left"] = next_left
    return by_client


def show_work_tab(user_role, clients, clients_map, sales, payments, today):
    st.subheader("Приём оплаты")
    if st.session_state.get("inst_flash"):
        st.success(st.session_state.pop("inst_flash"))
    by_client = client_debts(sales, payments, today)

    rows = []
    for cid, item in by_client.items():
        if item["debt"] <= 0.5:
            continue
        client = clients_map.get(cid, {})
        due = item["next_due"]
        if due and due < today:
            status = "🔴"
        elif due and due == today:
            status = "🟡"
        else:
            status = "⚪"
