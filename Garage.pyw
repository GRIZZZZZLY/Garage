"""Старые ярлыки Garage по-прежнему запускают Garage Lab."""

from pathlib import Path
from runpy import run_path


if __name__ == "__main__":
    run_path(str(Path(__file__).with_name("Garage Lab.pyw")), run_name="__main__")
