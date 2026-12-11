"""Entrada para FadeHost: valida la configuracion y arranca el bot."""
from pathlib import Path
import runpy
from check_config import main

if __name__ == "__main__":
    result = main()
    if result:
        raise SystemExit(result)
    runpy.run_path(str(Path(__file__).with_name("bot.py")), run_name="__main__")
