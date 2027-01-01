# Распознавание паспорта / ID (бесплатно, Tesseract).
# Фото в Supabase НЕ сохраняется — только текст в поля формы.

from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO

from PIL import Image, ImageOps, ImageFilter


def _prepare(img: Image.Image) -> Image.Image:
    """Улучшаем картинку для OCR: серый, контраст, чуть резче."""
    img = img.convert("RGB")
    w, h = img.size
    max_side = 1800
    if max(w, h) > max_side:
        scale = max_side / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    g = ImageOps.grayscale(img)
    g = ImageOps.autocontrast(g)
    g = g.filter(ImageFilter.SHARPEN)
    return g


def image_to_text(img: Image.Image) -> str:
    """OCR через pytesseract. Языки: rus + eng (кириллица + MRZ)."""
    try:
        import pytesseract
    except ImportError as e:
        raise RuntimeError(
            "Нет pytesseract. Добавьте в requirements.txt: pytesseract"
        ) from e
    prepared = _prepare(img)
    config = "--psm 6"
    try:
        text = pytesseract.image_to_string(prepared, lang="rus+eng", config=config)
    except Exception:
        text = pytesseract.image_to_string(prepared, lang="eng", config=config)
    return text or ""


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _find_pin(text: str) -> str | None:
    for m in re.finditer(r"(?<!\d)(\d{14})(?!\d)", text):
        return m.group(1)
    spaced = re.search(r"(?<!\d)((?:\d[\s\-]?){14})(?!\d)", text)
    if spaced:
        d = _digits(spaced.group(1))
        if len(d) == 14:
            return d
    return None


def _find_dates(text: str) -> list[str]:
    out = []
    for m in re.finditer(r"\b(\d{2}[./]\d{2}[./]\d{4})\b", text):
        out.append(m.group(1).replace("/", "."))
    return out


def _parse_date(s: str):
    s = (s or "").strip().replace("/", ".")
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except Exception:
            continue
    return None


def _find_passport_no(text: str) -> str | None:
    patterns = [
        r"\b([A-ZА-Я]{1,2}[-\s]?\d{7,9})\b",
        r"\b(ID[-\s]?\d{6,9})\b",
        r"\b(\d{9})\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            return re.sub(r"\s+", "", m.group(1)).upper()
    return None


def _line_after(label_re: str, lines: list[str]) -> str | None:
    for i, line in enumerate(lines):
        if re.search(label_re, line, re.I):
            parts = re.split(r"[:：]\s*", line, maxsplit=1)
            if len(parts) == 2 and len(parts[1].strip()) >= 2:
                return parts[1].strip()
            if i + 1 < len(lines) and lines[i + 1].strip():
                return lines[i + 1].strip()
    return None


def _guess_fio(text: str, lines: list[str]) -> str | None:
    for lab in (
        r"ф\.?\s*и\.?\s*о",
        r"фамилия\s+имя\s+отчество",
        r"аты[-\s]?жөнү",
        r"full\s*name",
    ):
        v = _line_after(lab, lines)
        if v and len(v) >= 5:
            return " ".join(v.split())
    fam = _line_after(r"фамилия|surname", lines)
    nam = _line_after(r"имя(?!н)|given\s*name|name", lines)
    otch = _line_after(r"отчество|patronym", lines)
    parts = [p for p in (fam, nam, otch) if p]
    if parts:
        return " ".join(" ".join(parts).split())
    for line in lines:
        if re.match(r"^[А-ЯЁ][А-ЯЁа-яё\-]+(?:\s+[А-ЯЁ][А-ЯЁа-яё\-]+){1,3}$", line.strip()):
            if not re.search(r"паспорт|кыргыз|республика|identity|date|пол|sex", line, re.I):
                return line.strip()
    return None


def _find_issued_by(lines: list[str]) -> str | None:
    for lab in (r"кем\s*выдан", r"орган", r"issued\s*by", r"берилген"):
        v = _line_after(lab, lines)
        if v and len(v) >= 3:
            return v
    return None


def _find_address(lines: list[str]) -> str | None:
    for lab in (r"адрес|address|жайгашкан|прожива"):
        v = _line_after(lab, lines)
        if v and len(v) >= 5:
            return v
    return None


def parse_passport_text(text: str) -> dict:
    """Из сырого OCR-текста достаём поля карточки клиента."""
    text = (text or "").replace("\x0c", "\n")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    pin = _find_pin(text)
    dates = _find_dates(text)
    passport_date = None
    parsed_dates = []
    for d in dates:
        pd = _parse_date(d)
        if pd and 1980 <= pd.year <= datetime.now().year + 1:
            parsed_dates.append(pd)
    if parsed_dates:
        passport_date = max(parsed_dates)

    return {
        "fio": _guess_fio(text, lines),
        "pin": pin,
        "passport": _find_passport_no(text),
        "passport_issued_by": _find_issued_by(lines),
        "passport_date": passport_date.strftime("%Y-%m-%d") if passport_date else None,
        "address": _find_address(lines),
        "raw_preview": "\n".join(lines[:25]),
    }


def extract_from_images(images: list[Image.Image]) -> dict:
    """Несколько фото (лицевая + оборот) → объединённые поля."""
    if not images:
        return {}
    texts = []
    for im in images:
        if im is None:
            continue
        texts.append(image_to_text(im))
    combined = "\n".join(texts)
    data = parse_passport_text(combined)
    data["_ocr_text"] = combined
    return data


def extract_from_bytes(list_of_bytes: list[bytes]) -> dict:
    images = []
    for b in list_of_bytes:
        if not b:
            continue
        images.append(Image.open(BytesIO(b)))
    return extract_from_images(images)


def apply_to_session(prefix: str, data: dict) -> list[str]:
    """Кладёт распознанное в st.session_state для полей формы. Возвращает список найденных подписей."""
    import streamlit as st

    found = []
    mapping = {
        f"{prefix}_fio": ("fio", "ФИО"),
        f"{prefix}_phone": ("phone", "Телефон"),
        f"{prefix}_address": ("address", "Адрес"),
        f"{prefix}_passport": ("passport", "Паспорт"),
        f"{prefix}_pin": ("pin", "ПИН"),
        f"{prefix}_issued": ("passport_issued_by", "Кем выдан"),
    }
    for key, (field, label) in mapping.items():
        val = data.get(field)
        if val:
            st.session_state[key] = str(val)
            found.append(label)
    if data.get("passport_date"):
        d = _parse_date(data["passport_date"])
        if d:
            st.session_state[f"{prefix}_pdate"] = d.strftime("%d.%m.%Y")
            found.append("Дата выдачи")
    return found
