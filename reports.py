# Магазин «Сулайман-Тоо» — Модуль: Отчеты
# Версия: 2.7 (даты day/date + загрузка без лимита 1000)
from pathlib import Path
_dir = Path(__file__).resolve().parent
_src = "".join((_dir / f"_r_part{i}.py").read_text(encoding="utf-8") for i in range(3))
exec(compile(_src, str(_dir / "reports.py"), "exec"), globals())
