# Магазин «Сулайман-Тоо» — Модуль: Клиенты и рассрочки
# Версия: 1.17 (оплата сегодня садится на будущие месяцы без правок; при пустом графике — авансовая строка)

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
        sale_pays = [p for p in payments if str(p.get("sale_id")) == str(sale.get("id"))]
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
        rows.append({"id": cid, "fio": client.get("fio", "Неизвестный"), "phone": client.get("phone") or "—",
                     "debt": item["debt"], "next_due": due, "next_left": item["next_left"], "status": status})
    rows.sort(key=lambda r: (r["next_due"] or datetime.max.date(), r["fio"]))

    receipt = st.session_state.get(RECEIPT_KEY)
    if receipt and receipt.get("client_id") in clients_map and not any(r["id"] == receipt["client_id"] for r in rows):
        c = clients_map[receipt["client_id"]]
        rows.insert(0, {"id": c["id"], "fio": c.get("fio", ""), "phone": c.get("phone") or "—", "debt": 0.0,
                        "next_due": None, "next_left": 0.0, "status": "✅"})

    search = st.text_input("Поиск по фамилии или телефону", key="credit_search")
    if search:
        q = search.strip().lower()
        rows = [r for r in rows if q in r["fio"].lower() or q in str(r["phone"])]
    if not rows:
        st.info("Активных долгов нет." if not search else "Клиент не найден.")
        return

    labels = {}
    for r in rows:
        due_txt = r["next_due"].strftime("%d.%m.%Y") if r["next_due"] else "—"
        labels[r["id"]] = f"{r['status']} {r['fio']} · {int(r['debt']):,} сом · {due_txt}".replace(",", " ")
    st.caption(f"Клиентов с долгом: {len(rows)}. 🔴 просрочка · 🟡 сегодня · ⚪ позже")
    if search and len(rows) == 1:
        cid = rows[0]["id"]
        st.session_state["credit_client_pick"] = cid
        st.caption(f"Клиент: {labels[cid]}")
    else:
        client_options = [None] + list(labels.keys())
        def client_format(i):
            if i is None:
                return "— Выберите клиента —"
            return labels.get(i, str(i))
        if st.session_state.get("credit_client_pick") not in client_options:
            st.session_state["credit_client_pick"] = None
        cid = st.selectbox("Клиент", client_options, format_func=client_format, key="credit_client_pick")
    if cid is None:
        st.info("Выберите клиента для оплаты.")
        return

    if st.session_state.get("credit_bound_client") != cid:
        st.session_state.pop("credit_sale_pick", None)
        st.session_state.pop("credit_pay_pick", None)
        st.session_state["credit_bound_client"] = cid

    st.session_state["picked_credit_client"] = cid
    client = clients_map.get(cid, {})

    if receipt and receipt.get("client_id") != cid:
        st.session_state.pop(RECEIPT_KEY, None)
        receipt = None

    if receipt:
        show_receipt(receipt, client, cid, sales, payments, today)

    debt_now = by_client.get(cid, {}).get("debt", 0.0)
    st.markdown(f"**{client.get('fio', 'Клиент')}** · 📞 {client.get('phone') or '—'} · долг **{int(debt_now):,} сом**".replace(",", " "))

    client_sales = [s for s in sales if str(s.get("client_id")) == str(cid)]
    sale_labels = {}
    for s in client_sales:
        sale_pays = [p for p in payments if str(p.get("sale_id")) == str(s.get("id"))]
        paid = sum(float(p.get("amount_paid", 0) or 0) for p in sale_pays)
        debt = float(s.get("credit_balance", 0) or 0) - paid
        if debt <= 0.5:
            continue
        sale_labels[s.get("id")] = (f"{str(s.get('name', ''))[:55]} | долг {int(debt):,}", s)
    if not sale_labels:
        if not receipt:
            st.success("По этому клиенту долга уже нет.")
        return

    if len(sale_labels) == 1:
        sale_id = next(iter(sale_labels))
        st.caption(f"Договор: {sale_labels[sale_id][0]}")
    else:
        sale_options = [None] + list(sale_labels.keys())
        def sale_format(i):
            if i is None:
                return "— Выберите договор —"
            return sale_labels[i][0]
        if st.session_state.get("credit_sale_pick") not in sale_options:
            st.session_state["credit_sale_pick"] = None
        sale_id = st.selectbox("Договор", sale_options, format_func=sale_format, key="credit_sale_pick")
        if sale_id is None:
            st.info("Выберите договор.")
            return
    sale = sale_labels[sale_id][1]
    sale_pays = [p for p in payments if str(p.get("sale_id")) == str(sale.get("id"))]
    debt_left = float(sale.get("credit_balance", 0) or 0) - sum(
        float(p.get("amount_paid", 0) or 0) for p in sale_pays
    )
    unpaid = sorted(
        [p for p in sale_pays if float(p.get("amount_expected", 0) or 0) - float(p.get("amount_paid", 0) or 0) > 0.5],
        key=lambda p: parse_due(p.get("due_date")) or today,
    )
    pay_labels = {}
    for p in unpaid:
        due = parse_due(p.get("due_date"))
        left_amt = float(p.get("amount_expected", 0) or 0) - float(p.get("amount_paid", 0) or 0)
        due_txt = due.strftime("%d.%m.%Y") if due else "—"
        if due and due < today:
            mark = "просрочка"
        elif due and due == today:
            mark = "сегодня"
        elif due and due > today:
            mark = "аванс"
        else:
            mark = ""
        pay_labels[p["id"]] = (f"{due_txt} | осталось {int(left_amt):,} сом {mark}".strip(), p)

    start_id = None
    default_amount = float(int(debt_left)) if debt_left > 0 else 0.0
    if pay_labels:
        pay_options = list(pay_labels.keys())
        pick_key = f"credit_pay_pick_{sale_id}"
        if st.session_state.get(pick_key) not in pay_options:
            st.session_state[pick_key] = pay_options[0]
        pay_id = st.session_state[pick_key]
        st.caption(f"Зачислится на: {pay_labels[pay_id][0]} (и дальше по графику при большей сумме)")
        with st.expander("Выбрать месяц вручную"):
            st.selectbox("С какого месяца зачислить", pay_options, format_func=lambda i: pay_labels[i][0], key=pick_key)
        start_id = pay_id
        target = pay_labels[pay_id][1]
        left_amt = float(target.get("amount_expected", 0) or 0) - float(target.get("amount_paid", 0) or 0)
        default_amount = float(int(left_amt))
    else:
        st.info(
            "В графике пока нет строк с остатком — оплату всё равно можно принять: "
            "сумма запишется как погашение долга (аванс)."
        )

    amount = st.number_input(
        "Сумма оплаты, сом",
        min_value=0.0,
        value=default_amount,
        step=100.0,
        key=f"accept_amount_{sale_id}",
    )
    if st.button("💳 Принять оплату", type="primary", width="stretch"):
        accept_payment(
            unpaid,
            amount,
            client.get("fio", "клиент"),
            start_id,
            cid,
            sale=sale,
            debt_left=debt_left,
        )
    st.caption(
        "Оплату можно принимать сегодня за будущие месяцы (пометка «аванс»). "
        "Если сумма больше одного месяца — остаток сам уйдёт на следующие."
    )

    st.button("📱 Выписка для клиента (скриншот)", width="stretch",
              on_click=open_client_statement, args=(cid,), key="open_statement_btn")
    from obligation import obligation_button
    obligation_button(sale.get("id"), key="obl_clients")
    with st.expander("График этого договора"):
        show_rows = []
        for p in sorted(sale_pays, key=lambda x: parse_due(x.get("due_date")) or today):
            due = parse_due(p.get("due_date"))
            show_rows.append({
                "Дата": due.strftime("%d.%m.%Y") if due else str(p.get("due_date")),
                "Ожидается": int(float(p.get("amount_expected", 0) or 0)),
                "Оплачено": int(float(p.get("amount_paid", 0) or 0)),
                "Статус": p.get("status", ""),
            })
        st.dataframe(pd.DataFrame(show_rows), width="stretch", hide_index=True)

    if user_role == "Администратор":
        with st.expander("🛠️ Правка графика (админ)"):
            new_day = st.number_input("Поставить оставшиеся платежи на число", min_value=1, max_value=28, value=10, key="shift_day")
            if st.button("Сдвинуть оставшиеся на это число"):
                shift_remaining(unpaid, int(new_day))

            if pay_labels and start_id is not None:
                edit_p = pay_labels[start_id][1]
                if float(edit_p.get("amount_paid", 0) or 0) > 0.5:
                    from installment_logic import LOCKED_ROW_MESSAGE
                    st.info(LOCKED_ROW_MESSAGE)
                else:
                    due = parse_due(edit_p.get("due_date")) or today
                    new_due = st.date_input("Дата выбранного платежа", value=due, key=f"one_due_{edit_p['id']}")
                    new_expected = st.number_input("Сумма выбранного платежа", min_value=0.0,
                                                   value=float(edit_p.get("amount_expected", 0) or 0), step=50.0,
                                                   key=f"one_amt_{edit_p['id']}")
                    if st.button("Сохранить дату и сумму"):
                        save_single_payment(sale, sale_pays, edit_p["id"], new_due, new_expected)

            open_count = len([p for p in sale_pays if float(p.get("amount_paid", 0) or 0) <= 0.5])
            months = st.number_input("Разложить неоплаченный остаток на месяцев", min_value=1, max_value=36,
                                     value=max(open_count, 1), key="rebuild_months")
            if st.button(
                "Пересоздать неоплаченные платежи с текущего месяца",
                help="Оплаченные и частично оплаченные платежи не меняются. Неоплаченные раскладываются заново.",
            ):
                rebuild_schedule(sale, sale_pays, int(months))

        from installment_admin import show_transfer
        show_transfer(sale, client, clients, key_prefix="cl")

    with st.expander(f"📋 Все должники ({len(rows)})"):
        st.dataframe(pd.DataFrame([{
            "": r["status"], "ФИО": r["fio"], "Телефон": r["phone"], "Долг": int(r["debt"]),
            "Ближайший платёж": r["next_due"].strftime("%d.%m.%Y") if r["next_due"] else "—",
        } for r in rows]), width="stretch", hide_index=True)


def close_receipt():
    st.session_state.pop(RECEIPT_KEY, None)


def show_receipt(receipt, client, cid, sales, payments, today):
    with st.container(border=True):
        if receipt.get("ok"):
            st.success(f"Оплата {int(receipt['applied']):,} сом принята · {receipt['client_name']} · {receipt['time']}".replace(",", " "), icon="✅")
            if receipt.get("extra", 0) > 0.5:
                st.warning(f"Лишние {int(receipt['extra']):,} сом некуда зачислить — долг по договору закрыт. Верните их клиенту.".replace(",", " "))
            try:
                from statement import build_statement, render_card, show_image_buttons
                data = build_statement(cid, sales, payments, today)
                render_card(client, data, today, show_closed=False, page_chrome=False)
                show_image_buttons(client, data, today, False, cid, key_prefix="receipt")
            except Exception as e:
                st.caption(f"Выписку показать не получилось: {e}")
        else:
            st.error(f"Оплата НЕ сохранена: {receipt.get('error')}", icon="❌")
        st.button("✖️ Закрыть", on_click=close_receipt, key="close_receipt", width="stretch")


def open_client_statement(client_id):
    try:
        from statement import open_statement
        open_statement(client_id)
    except Exception:
        pass


def accept_payment(unpaid, amount, client_name, start_id, client_id=None, sale=None, debt_left=None):
    """Записывает оплату по графику (в т.ч. будущие месяцы). Если строк нет — пишет авансовую строку."""
    from payment_logic import plan_payment
    now = datetime.now()
    base = {"client_id": client_id, "client_name": client_name, "time": now.strftime("%d.%m.%Y %H:%M")}
    amount = float(amount or 0)
    if amount <= 0:
        st.error("Введите сумму больше 0")
        return

    if unpaid:
        try:
            plan = plan_payment(unpaid, amount, start_id)
        except ValueError as e:
            st.error(str(e))
            return
        done = []
        try:
            for ch in plan["changes"]:
                supabase.table("credit_payments").update(ch["new"]).eq("id", ch["id"]).execute()
                done.append(ch)
            supabase.table("cash_operations").insert({
                "date": now.strftime("%d.%m.%Y %H:%M"),
                "amount": plan["applied"],
                "comment": f"Погашение рассрочки от {client_name}",
            }).execute()
        except Exception as e:
            rollback_failed = []
            for ch in reversed(done):
                try:
                    supabase.table("credit_payments").update(ch["old"]).eq("id", ch["id"]).execute()
                except Exception:
                    rollback_failed.append(ch["id"])
            msg = f"{e}."
            if rollback_failed:
                msg += f" ВНИМАНИЕ: не удалось вернуть платежи {rollback_failed}."
            else:
                msg += " Ничего не записано, попробуйте ещё раз."
            st.session_state[RECEIPT_KEY] = {**base, "ok": False, "error": msg}
            st.rerun()
        st.session_state[RECEIPT_KEY] = {**base, "ok": True, "applied": plan["applied"], "extra": plan["extra"]}
        st.rerun()
        return

    if not sale:
        st.error("Не выбран договор.")
        return
    room = float(debt_left) if debt_left is not None else 0.0
    if room <= 0.5:
        st.error("По договору долга нет.")
        return
    take = min(amount, room)
    try:
        supabase.table("credit_payments").insert({
            "sale_id": sale.get("id"),
            "client_id": sale.get("client_id") or client_id,
            "due_date": now.strftime("%Y-%m-%d"),
            "amount_expected": take,
            "amount_paid": take,
            "status": "Оплачен",
        }).execute()
        supabase.table("cash_operations").insert({
            "date": now.strftime("%d.%m.%Y %H:%M"),
            "amount": take,
            "comment": f"Погашение рассрочки (аванс) от {client_name}",
        }).execute()
    except Exception as e:
        st.session_state[RECEIPT_KEY] = {**base, "ok": False, "error": str(e)}
        st.rerun()
    extra = max(amount - take, 0.0)
    st.session_state[RECEIPT_KEY] = {**base, "ok": True, "applied": take, "extra": extra}
    st.rerun()


def shift_remaining(unpaid, pay_day):
    for p in unpaid:
        due = parse_due(p.get("due_date")) or datetime.now().date()
        new_due = datetime(due.year, due.month, min(pay_day, 28)).date()
        supabase.table("credit_payments").update({
            "due_date": new_due.strftime("%Y-%m-%d")
        }).eq("id", p["id"]).execute()
    st.success("Даты оставшихся платежей обновлены")
    st.rerun()


def save_single_payment(sale, sale_pays, row_id, new_due, new_amount):
    from installment_logic import plan_single_row_edit
    from installment_admin import NotAdmin, apply_schedule_plan
    try:
        plan = plan_single_row_edit(sale, sale_pays, row_id, new_due, new_amount)
    except ValueError as e:
        st.error(str(e))
        return
    if plan.get("errors"):
        for err in plan["errors"]:
            st.error(err)
        return
    try:
        apply_schedule_plan(sale, plan, reason="правка одного платежа из Клиенты")
        st.session_state["inst_flash"] = "Дата и сумма платежа сохранены"
        st.rerun()
    except NotAdmin:
        st.error("Нужен вход администратора")
    except Exception as e:
        st.error(f"Не удалось сохранить: {e}")


def rebuild_schedule(sale, sale_pays, months):
    from installment_logic import plan_rebuild_unpaid
    from installment_admin import NotAdmin, apply_schedule_plan
    try:
        plan = plan_rebuild_unpaid(sale, sale_pays, months, datetime.now().date())
    except ValueError as e:
        st.error(str(e))
        return
    if plan.get("errors"):
        for err in plan["errors"]:
            st.error(err)
        return
    try:
        apply_schedule_plan(sale, plan, reason="пересоздание неоплаченных из Клиенты")
        st.success("Неоплаченные платежи пересозданы, оплаченные не тронуты")
        st.rerun()
    except NotAdmin:
        st.error("Нужен вход администратора")
    except Exception as e:
        st.error(f"Не удалось пересоздать: {e}")


def show_base_tab(clients):
    st.subheader("База клиентов")
    if not clients:
        st.info("Клиентов пока нет.")
        return
    df = pd.DataFrame([{
        "ФИО": c.get("fio"),
        "Телефон": c.get("phone"),
        "Адрес": c.get("address"),
        "ПИН": c.get("pin"),
        "Комментарий": c.get("comment") or "",
    } for c in clients])
    st.dataframe(df, width="stretch", hide_index=True)


def show_extra_tab(user_role, clients, clients_map, sales, payments):
    st.subheader("Аналитика и договор")
    total_credit = sum(float(s.get("credit_balance", 0) or 0) for s in sales)
    total_paid = sum(float(p.get("amount_paid", 0) or 0) for p in payments)
    st.metric("Сумма всех рассрочек", f"{int(total_credit):,}".replace(",", " "))
    st.metric("Уже оплачено по графикам", f"{int(total_paid):,}".replace(",", " "))
    st.metric("Остаток по всем", f"{int(total_credit - total_paid):,}".replace(",", " "))
