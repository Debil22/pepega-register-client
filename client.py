#!/usr/bin/env python3
"""Запуск GUI-клиента регистрации на IRC pepega.top."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from pepega_register.ui import main as ui_main
    except ModuleNotFoundError as exc:
        if exc.name in ("customtkinter", "httpx"):
            print(
                "Не установлены зависимости. Выполните: pip install -r requirements.txt",
                file=sys.stderr,
            )
            return 1
        raise
    ui_main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
