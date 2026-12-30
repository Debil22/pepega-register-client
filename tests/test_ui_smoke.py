"""Необязательный smoke-тест GUI (запускается только при наличии дисплея и customtkinter)."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _gui_available() -> bool:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        import tkinter  # noqa: F401

        import customtkinter  # noqa: F401
    except Exception:
        return False
    return True


@unittest.skipUnless(_gui_available(), "нет дисплея или customtkinter")
class TestUiSmoke(unittest.TestCase):
    def setUp(self):
        from pepega_register import core, ui

        self.ui = ui
        self.core = core
        self.app = ui.RegisterApp()
        self.app.withdraw()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass

    def _wait(self, predicate, timeout: float = 5.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.update()
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def test_success_flow_threads_and_enables_buttons(self):
        ui = self.ui
        fake = self.core.RegisterResult(True, config='[servers.pepega]\nnickname = "ab"\n')
        app = self.app
        self.assertEqual(app.copy_btn.cget("state"), "disabled")
        self.assertEqual(app.save_btn.cget("state"), "disabled")
        app.login_var.set("ab")
        app.password_var.set("secret1")
        app.confirm_var.set("mismatch")
        app.on_register()
        self.assertIn("не совпадают", app.status_label.cget("text"))
        self.assertFalse(app._busy)

        with mock.patch.object(ui, "register_account", return_value=fake) as mocked:
            app.confirm_var.set("secret1")
            app.on_register()
            # запрос уходит в фоновом потоке, UI не блокируется
            self.assertTrue(app._busy)
            self.assertTrue(self._wait(lambda: not app._busy))
            mocked.assert_called_once_with("ab", "secret1")

        self.assertEqual(app._last_config, fake.config)
        self.assertEqual(app._last_login, "ab")
        self.assertEqual(app.copy_btn.cget("state"), "normal")
        self.assertEqual(app.save_btn.cget("state"), "normal")
        self.assertEqual(app.password_var.get(), "")
        self.assertEqual(app.confirm_var.get(), "")
        self.assertIn("Готово", app.status_label.cget("text"))

        app.copy_config()
        self.assertIn("буфер", app.status_label.cget("text"))

    def test_save_uses_result_login_and_private_file(self):
        ui = self.ui
        core = self.core
        app = self.app
        fake = core.RegisterResult(True, config='[servers.pepega]\nnickname = "ab"\n')
        app.login_var.set("ab")
        app.password_var.set("secret1")
        app.confirm_var.set("secret1")
        with mock.patch.object(ui, "register_account", return_value=fake):
            app.on_register()
            self.assertTrue(self._wait(lambda: not app._busy))
        # пользователь поменял логин после успеха — имя файла всё равно от результата
        app.login_var.set("someone_else")
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "halloy_ab.toml")
            save_dialog = mock.patch.object(
                ui.filedialog, "asksaveasfilename", return_value=target
            )
            with save_dialog as dialog:
                app.save_config()
            self.assertEqual(dialog.call_args.kwargs["initialfile"], "halloy_ab.toml")
            with open(target, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), fake.config)
            if os.name == "posix":
                self.assertEqual(os.stat(target).st_mode & 0o777, 0o600)
            self.assertIn("Сохранено", app.status_label.cget("text"))
            # отказ от перезаписи не меняет файл
            with mock.patch.object(ui.filedialog, "asksaveasfilename", return_value=target), \
                    mock.patch.object(ui.messagebox, "askyesno", return_value=False):
                app.save_config()
            with open(target, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), fake.config)
            # ошибка записи показывается в статусе
            bad_path = os.path.join(tmp, "missing-dir", "config.toml")
            with mock.patch.object(ui.filedialog, "asksaveasfilename", return_value=bad_path):
                app.save_config()
            self.assertIn("Не удалось сохранить", app.status_label.cget("text"))

    def test_failure_flow_keeps_password(self):
        ui = self.ui
        core = self.core
        app = self.app
        fake = core.RegisterResult(False, error="Ошибка сервера (500): boom", status_code=500)
        app.login_var.set("ab")
        app.password_var.set("secret1")
        app.confirm_var.set("secret1")
        with mock.patch.object(ui, "register_account", return_value=fake):
            app.on_register()
            self.assertTrue(self._wait(lambda: not app._busy))
        self.assertIn("Ошибка сервера (500): boom", app.status_label.cget("text"))
        self.assertEqual(app.password_var.get(), "secret1")
        self.assertEqual(app.copy_btn.cget("state"), "disabled")
        self.assertFalse(app._busy)


if __name__ == "__main__":
    unittest.main()
