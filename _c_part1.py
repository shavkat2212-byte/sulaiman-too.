
        apply_schedule_plan(sale, plan, reason="пересоздание неоплаченных из Клиенты")
        st.success("Неоплаченные платежи пересозданы")
        st.rerun()
    except NotAdmin:
        st.error("Нужен вход администратора")
    except Exception as e:
        st.error(f"Не удалось: {e}")


def _passport_ocr_box(prefix: str, title: str = "📷 Заполнить из фото паспорта"):
    """Камера / галерея → OCR → поля формы. Фото в базу не пишется."""
    with st.expander(title, expanded=False):
        st.caption(
            "Сфотографируйте паспорт (лицевая и при желании оборот) или выберите из галереи. "
            "Картинки **не сохраняются** в облако — только текст в поля ниже. Проверьте и нажмите «Сохранить»."
        )
        c1, c2 = st.columns(2)
        with c1:
            cam = st.camera_input("Камера", key=f"{prefix}_cam")
            up_front = st.file_uploader(
                "Лицевая сторона (файл)", type=["jpg", "jpeg", "png", "webp"], key=f"{prefix}_up_front"
            )
        with c2:
            up_back = st.file_uploader(
                "Оборот (необязательно)", type=["jpg", "jpeg", "png", "webp"], key=f"{prefix}_up_back"
            )
        if st.button("Распознать", key=f"{prefix}_ocr_btn", type="primary"):
            blobs = []
            if cam is not None:
                blobs.append(cam.getvalue())
            if up_front is not None:
                blobs.append(up_front.getvalue())
            if up_back is not None:
                blobs.append(up_back.getvalue())
            if not blobs:
                st.warning("Добавьте хотя бы одно фото.")
            else:
                try:
                    from passport_ocr import extract_from_bytes, apply_to_session
                    with st.spinner("Читаю паспорт…"):
                        data = extract_from_bytes(blobs)
                    found = apply_to_session(prefix, data)
                    st.session_state[f"{prefix}_ocr_data"] = data
                    if found:
                        st.success("Найдено: " + ", ".join(found) + ". Проверьте поля и сохраните.")
                    else:
                        st.warning(
                            "Текст прочитан, но поля не удалось разобрать автоматически. "
                            "Можно посмотреть сырой текст ниже и вписать вручную."
                        )
                    raw = (data or {}).get("_ocr_text") or (data or {}).get("raw_preview") or ""
                    if raw:
                        with st.expander("Что увидел OCR (для проверки)"):
                            st.code(raw[:3000])
                except Exception as e:
                    st.error(f"Не удалось распознать: {e}")


def show_base_tab(clients):
    st.caption("Фото паспорта используются только для подстановки текста и нигде не сохраняются.")
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Новый клиент")
        _passport_ocr_box("reg")
        with st.form("client_reg", clear_on_submit=True):
            fio = st.text_input("ФИО", value=str(st.session_state.get("reg_fio") or ""), key="reg_fio_form").strip()
            phone = st.text_input("Телефон", value=str(st.session_state.get("reg_phone") or ""), key="reg_phone_form").strip()
            address = st.text_input("Адрес", value=str(st.session_state.get("reg_address") or ""), key="reg_address_form").strip()
            passport = st.text_area("Паспорт", value=str(st.session_state.get("reg_passport") or ""), key="reg_passport_form").strip()
            from obligation import doc_fields_input, client_comment_available
            person_seed = {
                "pin": st.session_state.get("reg_pin"),
                "passport_issued_by": st.session_state.get("reg_issued"),
                "passport_date": st.session_state.get("reg_pdate"),
            }
            extra = doc_fields_input(person_seed, prefix="reg")
            if client_comment_available():
                extra["comment"] = st.text_area("Комментарий").strip() or None
            if st.form_submit_button("Зарегистрировать"):
                fio = (st.session_state.get("reg_fio_form") or fio or "").strip()
                phone = (st.session_state.get("reg_phone_form") or phone or "").strip()
                address = (st.session_state.get("reg_address_form") or address or "").strip()
                passport = (st.session_state.get("reg_passport_form") or passport or "").strip()
                if fio:
                    supabase.table("clients").insert({
                        "fio": fio,
                        "phone": phone or None,
                        "address": address or None,
                        "passport": passport or None,
                        **extra,
                    }).execute()
                    for k in list(st.session_state.keys()):
                        if k.startswith("reg_"):
                            del st.session_state[k]
                    st.success("Клиент добавлен")
                    st.rerun()
                else:
                    st.error("Укажите ФИО")
    with col2:
        st.subheader("Изменить / удалить клиента")
        if clients:
            from client_logic import client_label
            opts = {c["id"]: c for c in clients}
            pick = st.selectbox(
                "Клиент",
                list(opts.keys()),
                index=None,
                format_func=lambda i: client_label(opts[i]),
                placeholder="Начните вводить ФИО...",
                key="client_edit_pick",
            )
            if pick is None:
                st.info("Выберите клиента для изменения.")
            else:
                person = opts[pick]
                _passport_ocr_box(f"edit_{person.get('id')}", title="📷 Дополнить из фото паспорта")
                ocr_p = st.session_state.get(f"edit_{person.get('id')}_ocr_data") or {}
                with st.form("client_edit_form"):
                    new_fio = st.text_input("ФИО", value=str(ocr_p.get("fio") or person.get("fio") or ""))
                    new_phone = st.text_input("Телефон", value=str(person.get("phone") or ""))
                    new_address = st.text_input("Адрес", value=str(ocr_p.get("address") or person.get("address") or ""))
                    new_passport = st.text_area("Паспорт", value=str(ocr_p.get("passport") or person.get("passport") or ""))
                    from obligation import doc_fields_input, client_comment_available
                    merged = dict(person)
                    if ocr_p.get("pin"):
                        merged["pin"] = ocr_p["pin"]
                    if ocr_p.get("passport_issued_by"):
                        merged["passport_issued_by"] = ocr_p["passport_issued_by"]
                    if ocr_p.get("passport_date"):
                        merged["passport_date"] = ocr_p["passport_date"]
                    extra = doc_fields_input(merged, prefix=f"edit_{person.get('id')}")
                    if client_comment_available():
                        extra["comment"] = st.text_area("Комментарий", value=str(person.get("comment") or "")).strip() or None
                    save = st.form_submit_button("💾 Сохранить")
                    if save:
                        supabase.table("clients").update({
                            "fio": new_fio.strip(),
                            "phone": new_phone.strip() or None,
                            "address": new_address.strip() or None,
                            "passport": new_passport.strip() or None,
                            **extra,
                        }).eq("id", person["id"]).execute()
                        st.success("Сохранено")
                        st.rerun()
                st.markdown("---")
                confirm = st.checkbox(f"Точно удалить «{person.get('fio') or 'клиента'}»?", key=f"del_confirm_{person['id']}")
                if st.button("🗑️ Удалить клиента", type="secondary", disabled=not confirm, key=f"del_btn_{person['id']}"):
                    try:
                        sales = (
                            supabase.table("sales").select("id, credit_balance, payment")
                            .eq("client_id", person["id"]).eq("payment", "Рассрочка").execute().data or []
                        )
                        active = []
                        for s in sales:
                            pays = supabase.table("credit_payments").select("amount_paid").eq("sale_id", s["id"]).execute().data or []
                            paid = sum(float(p.get("amount_paid", 0) or 0) for p in pays)
                            debt = float(s.get("credit_balance", 0) or 0) - paid
                            if debt > 0.5:
                                active.append(s["id"])
                        if active:
                            st.error("Нельзя удалить: есть незакрытая рассрочка. Сначала закройте долг или перенесите договор.")
                        else:
                            supabase.table("clients").delete().eq("id", person["id"]).execute()
                            st.success("Клиент удалён")
                            st.rerun()
                    except Exception as e:
                        st.error(f"Не удалось удалить: {e}")
        else:
            st.info("Клиентов пока нет.")

    if clients:
        st.markdown("---")
        st.caption(f"Всего клиентов: {len(clients)}")
        df = pd.DataFrame(clients).drop(columns=["created_at"], errors="ignore")
        st.dataframe(df, width="stretch", hide_index=True)


def show_extra_tab(clients_map, sales, payments):
    st.subheader("Аналитика")
    total_credit = sum(float(s.get("credit_balance", 0) or 0) for s in sales)
    total_paid = sum(float(p.get("amount_paid", 0) or 0) for p in payments)
    st.metric("Сумма всех рассрочек", f"{int(total_credit):,}".replace(",", " "))
    st.metric("Уже оплачено", f"{int(total_paid):,}".replace(",", " "))
    st.metric("Остаток", f"{int(total_credit - total_paid):,}".replace(",", " "))
    rows = []
    for s in sales:
        sale_pays = [p for p in payments if ids_match(p.get("sale_id"), s.get("id"))]
        paid = sum(float(p.get("amount_paid", 0) or 0) for p in sale_pays)
        balance = float(s.get("credit_balance", 0) or 0)
        debt = balance - paid
        if debt <= 0.5:
            continue
        fio = clients_map.get(s.get("client_id"), {}).get("fio", "—")
        rows.append({
            "Клиент": fio,
            "Договор": str(s.get("name", ""))[:40],
            "Себест.": int(s.get("total_cost", 0) or 0),
            "Продажа": int(s.get("total_sale", 0) or 0),
            "Взнос": int(s.get("down_payment", 0) or 0),
            "Долг + наценка": int(balance),
            "Остаток": int(debt),
        })
    if rows:
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.info("Активных рассрочек нет.")
    st.markdown("---")
    st.subheader("Скачать договор")
    if not sales:
        return
    sale_opts = {
        f"{clients_map.get(s.get('client_id'), {}).get('fio', '')} | {str(s.get('name', ''))[:40]}": s
        for s in sales
    }
    label = st.selectbox("Договор", list(sale_opts.keys()), key="contract_pick")
    sale = sale_opts[label]
    client = clients_map.get(sale.get("client_id"), {})
    sale_pays = [p for p in payments if ids_match(p.get("sale_id"), sale.get("id"))]
    months = len(sale_pays) or 6
    if st.button("Сформировать Word"):
        try:
            from contract_generator import fill_contract, generate_payment_schedule
            if not os.path.exists("contract_template.docx"):
                st.error("Нет файла contract_template.docx")
                return
            down = float(sale.get("down_payment", 0) or 0)
            credit = float(sale.get("credit_balance", 0) or 0)
            total = down + credit if credit > 0 else float(sale.get("total_sale", 0) or 0)
            schedule = generate_payment_schedule(total, down, months)
            doc = fill_contract(
                template_path="contract_template.docx",
                contract_number=str(sale.get("id", "б/н")),
                contract_date=datetime.now().strftime("%d.%m.%Y"),
                client_name=client.get("fio", ""),
                client_address=client.get("address") or "—",
                client_passport=client.get("passport") or "—",
                total_amount=total,
                months=months,
                product_name=sale.get("name", "Товар"),
                product_qty=int(sale.get("qty", 1) or 1),
                product_price=total,
                down_payment=down,
                schedule=schedule,
            )
            st.download_button(
                "Скачать договор",
                data=doc,
                file_name=f"Dogovor_{client.get('fio', 'client')}.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        except Exception as e:
            st.error(f"Ошибка договора: {e}")
