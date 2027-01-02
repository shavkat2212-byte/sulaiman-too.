# Магазин «Сулайман-Тоо» — Модуль: Отчеты
# Версия: 2.10 (баннер версии + прямой запрос за сегодня)

import streamlit as st
import pandas as pd
import io
from datetime import datetime, timedelta
from database import supabase
from utils import format_date_to_ddmmyyyy, fix_contract_name_on_fly


def get_category_from_comment(comment: str) -> str:
    comment = str(comment or "").strip()
    if comment.startswith("[НУЖДЫ]"):
        return "Нужды магазина"
    if comment.startswith("[ПОСТАВЩИК]"):
        return "Оплата контрагенту"
    return "Без категории"


def parse_day(x):
    if x is None:
        return None
    try:
        s = str(x).strip()
        if not s or s.lower() in ("none", "nan", "nat"):
            return None
        if "T" in s:
            s = s.split("T")[0]
        elif " " in s:
            s = s.split()[0]
        if len(s) >= 10 and s[4] == "-":
            s = s[:10]
        if "." in s:
            return datetime.strptime(s[:10], "%d.%m.%Y").date()
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def _money(v):
    return f"{v:,.0f} сом".replace(",", " ")


def _load_all(table, order_col=None, desc=True):
    """Все строки таблицы (обход лимита ~1000). order_col лучше day (YYYY-MM-DD)."""
    rows, start, page = [], 0, 1000
    while True:
        q = supabase.table(table).select("*")
        if order_col:
            q = q.order(order_col, desc=desc)
        batch = q.range(start, start + page - 1).execute().data or []
        rows.extend(batch)
        if len(batch) < page:
            break
        start += page
    return rows


def show_period_summary(sales_data, ops_data, products_data, payments_data, clients_data):
    from report_logic import period_summary
    st.subheader("🧾 Сводка за период")
    today = datetime.now().date()
    c1, c2 = st.columns([1, 2])
    mode = c1.radio("Период", ["Месяц", "Даты с — по"], horizontal=True, key="ps_mode")
    if mode == "Месяц":
        months = []
        y, m = today.year, today.month
        for _ in range(24):
            months.append((y, m))
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        ym = c2.selectbox("Месяц", months, format_func=lambda t: f"{t[1]:02d}.{t[0]}", key="ps_month")
        p_start = datetime(ym[0], ym[1], 1).date()
        nxt = datetime(ym[0] + (ym[1] == 12), ym[1] % 12 + 1, 1).date()
        p_end = nxt - timedelta(days=1)
    else:
        period = c2.date_input("С — по", value=(today.replace(day=1), today), key="ps_range")
        if isinstance(period, tuple) and len(period) == 2:
            p_start, p_end = period
        else:
            p_start = p_end = period if not isinstance(period, tuple) else period[0]
    s = period_summary(p_start, p_end, sales_data, ops_data, products_data, payments_data, clients_data)
    st.caption(f"Период: **{p_start.strftime('%d.%m.%Y')} — {p_end.strftime('%d.%m.%Y')}**")
    a, b, c, d = st.columns(4)
    a.metric("Выдано рассрочек", f"{s['issued_count']} шт.", _money(s["issued_goods"]), delta_color="off")
    b.metric("Долг по выданным", _money(s["issued_credit"]))
    c.metric("Погашено", _money(s["repay_net"]), f"{s['repay_count']} оплат", delta_color="off")
    d.metric("Первые взносы", _money(s["down_sum"]))
    a, b, c, d = st.columns(4)
    a.metric("Принято товаров", _money(s["received_cost"]))
    b.metric("Оплачено контрагентам", _money(s["supplier"]))
    c.metric("Нужды", _money(s["needs"]))
    d.metric("Продажи наличные", _money(s["cash_sales"]))


def show_reports_page():
    st.caption("Отчёты · версия **2.10** · если этой строки нет — приложение ещё не обновилось, перезапустите на Streamlit Cloud")
    user_role = st.session_state.get("user", {}).get("role", "Кассир")
    if user_role == "Администратор":
        st.header("📊 Аналитика и отчеты (Панель Администратора)")
        tab_period, tab_full, tab_credit, tab_sales = st.tabs([
            "🧾 Сводка за период", "📦 Полный отчет", "👥 Рассрочки по клиентам", "📋 Продажи и аналитика"
        ])
    else:
        st.header("📋 Ежедневный отчет по продажам (Панель Кассира)")
        tab_period = tab_full = tab_credit = None
        tab_sales = st.container()

    try:
        try:
            sales_data = _load_all("sales", "day", True)
        except Exception:
            sales_data = _load_all("sales", None, True)
        products_data = _load_all("products")
        ops_data = _load_all("cash_operations")
        clients_data = supabase.table("clients").select("*").execute().data or []
        payments_data = _load_all("credit_payments")
    except Exception as e:
        st.error(f"Ошибка: {e}")
        return

    clients_map = {c["id"]: c for c in clients_data}
    st.caption(f"Загружено из базы: продаж **{len(sales_data)}**, товаров **{len(products_data)}**, операций кассы **{len(ops_data)}**")

    if user_role == "Администратор":
        with tab_period:
            show_period_summary(sales_data, ops_data, products_data, payments_data, clients_data)

    if user_role == "Администратор":
        with tab_full:
            st.subheader("📦 Полный отчет на текущий момент")
            stock_qty = stock_cost = stock_retail = 0.0
            for p in products_data:
                qty = int(p.get("qty", 0) or 0)
                if qty <= 0:
                    continue
                stock_qty += qty
                stock_cost += qty * float(p.get("cost", 0) or 0)
                stock_retail += qty * float(p.get("price", 0) or 0)
            cash_sales = sum(float(s.get("total_sale", 0) or 0) for s in sales_data if s.get("payment") == "Наличные")
            cash_ops = sum(float(op.get("amount", 0) or 0) for op in ops_data)
            cash_now = cash_sales + cash_ops
            credit_balance_sum = sum(
                float(s.get("credit_balance", 0) or 0)
                for s in sales_data if s.get("payment") == "Рассрочка"
            )
            paid_sum = sum(float(p.get("amount_paid", 0) or 0) for p in payments_data)
            client_debt = credit_balance_sum - paid_sum
            m1, m2, m3 = st.columns(3)
            m1.metric("📦 Товары на складе (закупка)", f"{stock_cost:,.0f} сом")
            m2.metric("💵 Наличные в кассе", f"{cash_now:,.0f} сом")
            m3.metric("📝 Задолженность клиентов", f"{client_debt:,.0f} сом")
            st.caption(f"На складе: **{int(stock_qty):,} шт.** | Розница: **{stock_retail:,.0f} сом**")

            st.markdown("---")
            st.subheader("📅 Отчет за выбранный период")
            today = datetime.now().date()
            period = st.date_input("Период", value=(today.replace(day=1), today), key="full_report_period")
            if isinstance(period, tuple) and len(period) == 2:
                p_start, p_end = period
            else:
                p_start = p_end = today
            received_qty = received_cost = 0
            for p in products_data:
                d = parse_day(p.get("date"))
                if not d or d < p_start or d > p_end:
                    continue
                qty = int(p.get("qty", 0) or 0)
                received_qty += qty
                received_cost += qty * float(p.get("cost", 0) or 0)
            supplier_pay = needs_pay = 0.0
            for op in ops_data:
                amount = float(op.get("amount", 0) or 0)
                if amount >= 0:
                    continue
                d = parse_day(op.get("date"))
                if not d or d < p_start or d > p_end:
                    continue
                cat = get_category_from_comment(op.get("comment", ""))
                if cat == "Оплата контрагенту":
                    supplier_pay += abs(amount)
                elif cat == "Нужды магазина":
                    needs_pay += abs(amount)
            p1, p2, p3 = st.columns(3)
            p1.metric("📥 Принято товаров за период", f"{received_cost:,.0f} сом")
            p2.metric("🚚 Оплаты контрагентам", f"{supplier_pay:,.0f} сом")
            p3.metric("🏪 Расходы на нужды", f"{needs_pay:,.0f} сом")
            st.caption(f"Принято: **{received_qty:,} шт.** за {p_start.strftime('%d.%m.%Y')} — {p_end.strftime('%d.%m.%Y')}")

        with tab_credit:
            st.subheader("👥 Рассрочки по клиентам")
            rows = []
            for s in sales_data:
                if s.get("payment") != "Рассрочка":
                    continue
                client = clients_map.get(s.get("client_id"), {})
                sale_pays = [p for p in payments_data if str(p.get("sale_id")) == str(s.get("id"))]
                paid = sum(float(p.get("amount_paid", 0) or 0) for p in sale_pays)
                balance = float(s.get("credit_balance", 0) or 0)
                debt_left = balance - paid
                rows.append({
                    "Клиент": client.get("fio", "—"),
                    "Телефон": client.get("phone", "—"),
                    "Договор": str(s.get("name", ""))[:70],
                    "Дата": s.get("date", ""),
                    "Остаток долга": int(debt_left),
                })
            if not rows:
                st.info("Договоров рассрочки нет.")
            else:
                df_cred = pd.DataFrame(rows)
                only_active = st.checkbox("Только с остатком долга", value=True, key="only_active_debt")
                if only_active:
                    df_cred = df_cred[df_cred["Остаток долга"] > 0]
                st.dataframe(df_cred, width="stretch", hide_index=True)

    with (tab_sales if user_role == "Администратор" else tab_sales):
        if not sales_data:
            st.write("Продаж еще не было.")
            return

        df = pd.DataFrame(sales_data)
        if "day" not in df.columns:
            df["day"] = None
        if "date" not in df.columns:
            df["date"] = None
        df["day_obj"] = df.apply(
            lambda r: parse_day(r.get("day")) or parse_day(r.get("date")), axis=1
        )

        today = datetime.now().date()
        valid = df["day_obj"].dropna()
        d0 = valid.min() if len(valid) else today.replace(day=1)
        d1 = valid.max() if len(valid) else today

        if user_role == "Администратор":
            st.subheader("🔍 Выберите период")
            date_range = st.date_input("Диапазон дат", value=(d0, d1), key="main_period")
            if isinstance(date_range, tuple) and len(date_range) == 2:
                start_date, end_date = date_range
                filtered_df = df[(df["day_obj"] >= start_date) & (df["day_obj"] <= end_date)].copy()
            else:
                filtered_df = pd.DataFrame()
        else:
            st.info(f"📅 Продажи за сегодня: **{today.strftime('%d.%m.%Y')}**")
            start_date = end_date = today
            today_str = today.strftime("%Y-%m-%d")
            try:
                direct = (
                    supabase.table("sales")
                    .select("*")
                    .eq("day", today_str)
                    .execute()
                    .data
                    or []
                )
            except Exception:
                direct = []
            if not direct:
                direct = [
                    s for s in sales_data
                    if (parse_day(s.get("day")) or parse_day(s.get("date"))) == today
                ]
            if direct:
                filtered_df = pd.DataFrame(direct)
                if "day" not in filtered_df.columns:
                    filtered_df["day"] = None
                if "date" not in filtered_df.columns:
                    filtered_df["date"] = None
                filtered_df["day_obj"] = filtered_df.apply(
                    lambda r: parse_day(r.get("day")) or parse_day(r.get("date")), axis=1
                )
            else:
                filtered_df = df[df["day_obj"] == today].copy()

        if filtered_df.empty:
            st.warning("За выбранный период продаж нет.")
            st.caption(f"Загружено продаж всего: **{len(df)}**, с датой: **{int(df['day_obj'].notna().sum())}**.")
            if len(valid):
                st.caption(f"Даты в базе: **{d0.strftime('%d.%m.%Y')} — {d1.strftime('%d.%m.%Y')}** (сегодня {today.strftime('%d.%m.%Y')})")
            cols = [c for c in ("date", "day", "name", "payment", "total_sale") if c in df.columns]
            recent = df.copy()
            if "day_obj" in recent.columns and recent["day_obj"].notna().any():
                recent = recent.sort_values("day_obj", ascending=False)
            st.subheader("Последние продажи в базе (для проверки)")
            st.dataframe(recent[cols].head(20).astype(str), width="stretch", hide_index=True)
            return

        cash = filtered_df[filtered_df["payment"] == "Наличные"] if "payment" in filtered_df.columns else filtered_df.iloc[0:0]
        credit = filtered_df[filtered_df["payment"] == "Рассрочка"] if "payment" in filtered_df.columns else filtered_df.iloc[0:0]
        cash_turn = float(cash["total_sale"].sum()) if not cash.empty and "total_sale" in cash.columns else 0.0
        credit_turn = float(credit["total_sale"].sum()) if not credit.empty and "total_sale" in credit.columns else 0.0
        cash_profit = float((cash["total_sale"] - cash["total_cost"]).sum()) if not cash.empty and "total_cost" in cash.columns else 0.0

        k1, k2, k3 = st.columns(3)
        k1.metric("💵 Наличные", f"{int(cash_turn):,} сом".replace(",", " "))
        k2.metric("📝 Рассрочки", f"{int(credit_turn):,} сом".replace(",", " "))
        k3.metric("🛍️ Всего", f"{int(cash_turn + credit_turn):,} сом".replace(",", " "))
        st.caption(f"Прибыль по наличным за период: **{int(cash_profit):,} сом**".replace(",", " "))

        show_cols = [c for c in ("date", "day", "name", "payment", "total_sale", "total_cost", "qty") if c in filtered_df.columns]
        st.dataframe(filtered_df[show_cols], width="stretch", hide_index=True)

        if user_role == "Администратор":
            st.markdown("---")
            st.subheader("📋 Полный отчет по дням")
            daily_data = []
            current = start_date
            while current <= end_date:
                day_sales = filtered_df[filtered_df["day_obj"] == current]
                day_cash = day_sales[day_sales["payment"] == "Наличные"] if not day_sales.empty else day_sales
                day_credit = day_sales[day_sales["payment"] == "Рассрочка"] if not day_sales.empty else day_sales
                cash_sale = float(day_cash["total_sale"].sum()) if not day_cash.empty else 0.0
                credit_sale = float(day_credit["total_sale"].sum()) if not day_credit.empty else 0.0
                cash_p = float((day_cash["total_sale"] - day_cash["total_cost"]).sum()) if not day_cash.empty and "total_cost" in day_cash.columns else 0.0
                credit_p = 0.0
                if not day_credit.empty:
                    for _, r in day_credit.iterrows():
                        cost = float(r.get("total_cost", 0) or 0)
                        down = float(r.get("down_payment", 0) or 0)
                        bal = float(r.get("credit_balance", 0) or 0)
                        credit_p += (down + bal) - cost
                day_products = [p for p in products_data if parse_day(p.get("date")) == current]
                qty_rec = sum(int(p.get("qty", 0) or 0) for p in day_products)
                cost_rec = sum(float(p.get("qty", 0) or 0) * float(p.get("cost", 0) or 0) for p in day_products)
                if cash_sale or credit_sale or qty_rec:
                    daily_data.append({
                        "Дата": current.strftime("%Y-%m-%d"),
                        "Продажи наличкой": cash_sale,
                        "Продажи в рассрочку": credit_sale,
                        "Прибыль наличные": cash_p,
                        "Прибыль рассрочка": credit_p,
                        "Товаров принято (шт)": qty_rec,
                        "Сумма принятых товаров": cost_rec,
                        "Общая прибыль": cash_p + credit_p,
                    })
                current += timedelta(days=1)
            if daily_data:
                report_df = pd.DataFrame(daily_data)
                display = report_df.copy()
                for col in display.columns[1:]:
                    display[col] = display[col].map("{:,.0f}".format)
                st.dataframe(display, width="stretch", hide_index=True)
                net = sum(r["Общая прибыль"] for r in daily_data)
                st.metric("💰 Чистый доход (по выбранным дням)", f"{net:,.0f} сом")
            else:
                st.info("За период нет данных по дням.")


def show_supplier_page():
    st.info("Раздел поставщиков перенесён.")
