"""Tkinter/CustomTkinter-интерфейс клиента регистрации IRC pepega.top."""

from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import __version__
from .core import (
    RegisterResult,
    default_halloy_dir,
    register_account,
    validate_credentials,
    write_config_file,
)

BG_COLOR = "#1a1a1a"
FIELD_COLOR = "#242424"
ACCENT = "#1f6aa5"
ACCENT_HOVER = "#155a8a"
OK_COLOR = "#88ff88"
WARN_COLOR = "#ffff88"
ERR_COLOR = "#ff6666"

WINDOW_WIDTH = 460
WINDOW_HEIGHT = 640


class RegisterApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"Регистрация IRC · pepega.top {__version__}")
        self.resizable(False, True)
        self.minsize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.configure(fg_color=BG_COLOR)

        self._last_config = ""
        self._last_login = ""
        self._busy = False
        self._results: queue.Queue[tuple[str, RegisterResult]] = queue.Queue()

        self._build_ui()
        self._center_window()

    def _center_window(self) -> None:
        self.update_idletasks()
        x = max(0, (self.winfo_screenwidth() - WINDOW_WIDTH) // 2)
        y = max(0, (self.winfo_screenheight() - WINDOW_HEIGHT) // 3)
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+{x}+{y}")

    def _build_ui(self) -> None:
        title_font = ctk.CTkFont(size=20, weight="bold")
        label_font = ctk.CTkFont(size=13)
        small_font = ctk.CTkFont(size=12)

        self.login_var = tk.StringVar()
        self.password_var = tk.StringVar()
        self.confirm_var = tk.StringVar()
        self.show_pass_var = tk.BooleanVar(value=False)

        ctk.CTkLabel(
            self,
            text="Регистрация на irc.pepega.top",
            font=title_font,
            text_color="#ffffff",
        ).pack(pady=(22, 2))

        ctk.CTkLabel(
            self,
            text="Создаст аккаунт и вернёт конфиг для Halloy.",
            font=small_font,
            text_color="#999999",
        ).pack(pady=(0, 14))

        ctk.CTkLabel(
            self,
            text="Введите логин",
            font=label_font,
            text_color="#dddddd",
            anchor="w",
        ).pack(fill="x", padx=60)
        self.login_entry = ctk.CTkEntry(
            self,
            width=340,
            height=36,
            font=label_font,
            fg_color=FIELD_COLOR,
            border_color="#333333",
            textvariable=self.login_var,
        )
        self.login_entry.pack(pady=(4, 10))

        ctk.CTkLabel(
            self,
            text="Введите пароль",
            font=label_font,
            text_color="#dddddd",
            anchor="w",
        ).pack(fill="x", padx=60)
        self.password_entry = ctk.CTkEntry(
            self,
            width=340,
            height=36,
            font=label_font,
            show="•",
            fg_color=FIELD_COLOR,
            border_color="#333333",
            textvariable=self.password_var,
        )
        self.password_entry.pack(pady=(4, 10))

        ctk.CTkLabel(
            self,
            text="Повторите пароль",
            font=label_font,
            text_color="#dddddd",
            anchor="w",
        ).pack(fill="x", padx=60)
        self.confirm_entry = ctk.CTkEntry(
            self,
            width=340,
            height=36,
            font=label_font,
            show="•",
            fg_color=FIELD_COLOR,
            border_color="#333333",
            textvariable=self.confirm_var,
        )
        self.confirm_entry.pack(pady=(4, 8))

        ctk.CTkCheckBox(
            self,
            text="Показать пароли",
            variable=self.show_pass_var,
            command=self._toggle_password,
            font=small_font,
            text_color="#aaaaaa",
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            border_color="#444444",
        ).pack(anchor="w", padx=60, pady=(0, 12))

        self.register_btn = ctk.CTkButton(
            self,
            text="Регистрация",
            command=self.on_register,
            width=340,
            height=42,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
        )
        self.register_btn.pack(pady=(2, 10))

        self.status_label = ctk.CTkLabel(
            self,
            text="",
            font=small_font,
            text_color=OK_COLOR,
            wraplength=400,
            justify="center",
        )
        self.status_label.pack(pady=(0, 8), padx=20)

        self.copy_btn = ctk.CTkButton(
            self,
            text="Скопировать конфиг в буфер",
            command=self.copy_config,
            width=340,
            height=36,
            font=small_font,
            fg_color="#3a3a3a",
            hover_color="#4a4a4a",
            state="disabled",
        )
        self.copy_btn.pack(pady=(0, 8))

        self.save_btn = ctk.CTkButton(
            self,
            text="Сохранить как файл…",
            command=self.save_config,
            width=340,
            height=36,
            font=small_font,
            fg_color="#3a3a3a",
            hover_color="#4a4a4a",
            state="disabled",
        )
        self.save_btn.pack(pady=(0, 14))

        for entry in (self.login_entry, self.password_entry, self.confirm_entry):
            entry.bind("<Return>", lambda _event: self.on_register())

    def _toggle_password(self) -> None:
        show = "" if self.show_pass_var.get() else "•"
        self.password_entry.configure(show=show)
        self.confirm_entry.configure(show=show)

    def _set_status(self, text: str, color: str = OK_COLOR) -> None:
        self.status_label.configure(text=text, text_color=color)
        self.update_idletasks()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.register_btn.configure(state=state)
        for entry in (self.login_entry, self.password_entry, self.confirm_entry):
            entry.configure(state=state)

    def _clear_result(self) -> None:
        self._last_config = ""
        self._last_login = ""
        self.copy_btn.configure(state="disabled")
        self.save_btn.configure(state="disabled")

    def on_register(self) -> None:
        if self._busy:
            return

        login = self.login_var.get().strip()
        password = self.password_var.get()
        confirm = self.confirm_var.get()

        self._clear_result()
        error = validate_credentials(login, password, confirm)
        if error:
            self._set_status(error, ERR_COLOR)
            return

        self._set_busy(True)
        self._set_status("Отправка запроса на сервер…", WARN_COLOR)
        threading.Thread(
            target=self._register_worker, args=(login, password), daemon=True
        ).start()
        self.after(50, self._poll_results)

    def _register_worker(self, login: str, password: str) -> None:
        # Рабочий поток не трогает Tk (это не потокобезопасно): результат
        # кладётся в очередь, а главный поток забирает его в _poll_results.
        result = register_account(login, password)
        self._results.put((login, result))

    def _poll_results(self) -> None:
        try:
            login, result = self._results.get_nowait()
        except queue.Empty:
            if self._busy:
                self.after(50, self._poll_results)
            return
        self._on_register_result(login, result)

    def _on_register_result(self, login: str, result: RegisterResult) -> None:
        self._set_busy(False)
        if result.ok and result.config:
            self._last_config = result.config
            self._last_login = login
            self.copy_btn.configure(state="normal")
            self.save_btn.configure(state="normal")
            self.password_var.set("")
            self.confirm_var.set("")
            self._set_status(
                f"Готово! Аккаунт «{login}» создан.\n"
                "Скопируйте конфиг или сохраните его для Halloy.",
                OK_COLOR,
            )
        else:
            self._set_status(result.error or "Неизвестная ошибка", ERR_COLOR)

    def copy_config(self) -> None:
        if not self._last_config:
            return
        self.clipboard_clear()
        self.clipboard_append(self._last_config)
        self.update()
        self._set_status(
            "Конфиг скопирован в буфер обмена (в нём пароль — не вставляйте его в чужие чаты)",
            OK_COLOR,
        )

    def save_config(self) -> None:
        if not self._last_config:
            return
        login = self._last_login or self.login_var.get().strip() or "user"
        halloy_dir = default_halloy_dir()
        initial_dir = str(halloy_dir) if halloy_dir and halloy_dir.is_dir() else str(Path.home())
        path = filedialog.asksaveasfilename(
            defaultextension=".toml",
            initialdir=initial_dir,
            initialfile=f"halloy_{login}.toml",
            filetypes=[("TOML файлы", "*.toml"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        if os.path.exists(path) and not messagebox.askyesno(
            "Перезаписать файл?", f"Файл уже существует:\n{path}\n\nЗаменить его?"
        ):
            return
        try:
            write_config_file(path, self._last_config)
        except OSError as exc:
            self._set_status(f"Не удалось сохранить файл: {exc.strerror or exc}", ERR_COLOR)
            return
        self._set_status(
            f"Сохранено: {path}\n(в файле пароль — не публикуйте его)", OK_COLOR
        )


def main() -> None:
    app = RegisterApp()
    app.mainloop()
