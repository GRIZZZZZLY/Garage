"""Встроенные примеры и постоянные файлы живут в разных местах у Garage Lab.exe."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# В сборке PyInstaller __file__ указывает на временный каталог распаковки.
# Путь к данным не зависит от рабочего каталога ярлыка или версии Garage Lab.
DATA = (
    Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ROOT
) / "data"
