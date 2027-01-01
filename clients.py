# Магазин «Сулайман-Тоо» — Клиенты и рассрочки
# Версия: 1.21 (OCR паспорта без сохранения фото)
from pathlib import Path
_dir = Path(__file__).resolve().parent
_src = (_dir / "_c_part0.py").read_text(encoding="utf-8") + (_dir / "_c_part1.py").read_text(encoding="utf-8")
exec(compile(_src, str(_dir / "clients.py"), "exec"), globals())
