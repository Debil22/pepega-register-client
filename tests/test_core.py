"""Тесты бизнес-логики клиента регистрации (без GUI)."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pepega_register import DEFAULT_API_URL, __version__, core  # noqa: E402
from pepega_register.core import (  # noqa: E402
    RegisterResult,
    default_halloy_dir,
    extract_error_detail,
    format_http_error,
    handle_response,
    register_account,
    validate_credentials,
    validate_login,
    validate_password,
    write_config_file,
)


def make_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def ok_config() -> str:
    return '[servers.pepega]\nnickname = "ab"\nserver = "irc.pepega.top"\n'


class TestValidation(unittest.TestCase):
    def test_valid_logins(self):
        for login in ("ab", "User123", "A_b-c[]\\^{}|`", "A" + "b" * 31, "nick[away]"):
            with self.subTest(login=login):
                self.assertIsNone(validate_login(login))

    def test_invalid_logins(self):
        cases = {
            "": "Введите логин",
            "a": "от 2 до 32",
            "A" + "b" * 32: "от 2 до 32",
            "1abc": "начинаться с буквы",
            "ab cd": "начинаться с буквы",
            "абв": "начинаться с буквы",
            "a.b": "начинаться с буквы",
            "a@b": "начинаться с буквы",
            "-abc": "начинаться с буквы",
        }
        for login, fragment in cases.items():
            with self.subTest(login=login):
                error = validate_login(login)
                self.assertIsNotNone(error)
                self.assertIn(fragment, error)

    def test_passwords(self):
        self.assertIsNone(validate_password("secret"))
        self.assertIsNone(validate_password("x" * 64))
        self.assertIn("минимум 6", validate_password("12345"))
        self.assertIn("Введите пароль", validate_password(""))
        self.assertIn("не длиннее 64", validate_password("x" * 65))
        for bad in ("abc def", "abcdef ", " abcdef", "abc\tdef", "abc\ndef"):
            with self.subTest(password=bad):
                self.assertIn("пробелов", validate_password(bad))

    def test_credentials_and_confirmation(self):
        self.assertIsNone(validate_credentials("ab", "secret", "secret"))
        self.assertIsNone(validate_credentials("ab", "secret"))
        self.assertIn("не совпадают", validate_credentials("ab", "secret", "other"))
        self.assertIn("Введите логин", validate_credentials("", "secret", "secret"))
        self.assertIn("минимум 6", validate_credentials("ab", "123", "123"))


class TestErrorFormatting(unittest.TestCase):
    def test_extract_error_detail_variants(self):
        self.assertEqual(
            extract_error_detail(httpx.Response(400, json={"detail": "логин занят"})),
            "логин занят",
        )
        self.assertEqual(
            extract_error_detail(httpx.Response(400, json={"message": "nope"})), "nope"
        )
        self.assertEqual(
            extract_error_detail(
                httpx.Response(
                    422, json={"detail": [{"loc": ["body", "login"], "msg": "bad login"}]}
                )
            ),
            "login: bad login",
        )
        self.assertEqual(
            extract_error_detail(
                httpx.Response(500, text="<html><title>502 Bad Gateway</title></html>")
            ),
            "502 Bad Gateway",
        )
        self.assertEqual(
            extract_error_detail(httpx.Response(500, text="<html><body>oops</body></html>")),
            "сервер вернул HTML-страницу ошибки",
        )
        self.assertEqual(
            extract_error_detail(httpx.Response(500, text="plain failure")), "plain failure"
        )
        self.assertEqual(
            extract_error_detail(
                httpx.Response(
                    500, content=b"not json", headers={"content-type": "application/json"}
                )
            ),
            "not json",
        )
        self.assertEqual(
            extract_error_detail(
                httpx.Response(400, text="", headers={"content-type": "text/plain"})
            ),
            "",
        )

    def test_format_http_error(self):
        self.assertEqual(
            format_http_error(httpx.Response(400, json={"detail": "пароль слишком простой"})),
            "Проверьте данные: пароль слишком простой",
        )
        self.assertEqual(
            format_http_error(httpx.Response(400, text="")),
            "Проверьте данные: сервер отклонил запрос",
        )
        err = format_http_error(
            httpx.Response(422, json={"detail": [{"loc": ["body", "login"], "msg": "invalid"}]})
        )
        self.assertEqual(err, "Проверьте данные: login: invalid")
        self.assertNotIn("[{", err)
        self.assertEqual(
            format_http_error(httpx.Response(500, json={"detail": "db down"})),
            "Ошибка сервера (500): db down",
        )
        self.assertEqual(
            format_http_error(httpx.Response(500, text="<title>Bad Gateway</title>")),
            "Ошибка сервера (500): Bad Gateway",
        )
        self.assertEqual(format_http_error(httpx.Response(500, text="")), "Ошибка сервера (500)")
        self.assertEqual(
            format_http_error(httpx.Response(401, json={"detail": "nope"})),
            "Доступ запрещён (401): nope",
        )
        self.assertIn(
            "не найден (404)",
            format_http_error(httpx.Response(404, json={"detail": "Not Found"})),
        )
        self.assertEqual(
            format_http_error(httpx.Response(418, json={"detail": "teapot"})),
            "Ошибка 418: teapot",
        )
        self.assertEqual(format_http_error(httpx.Response(418)), "Ошибка 418")

    def test_too_many_requests(self):
        err = format_http_error(httpx.Response(429))
        self.assertEqual(err, "Слишком много попыток. Попробуйте через час.")
        err = format_http_error(httpx.Response(429, headers={"Retry-After": "30"}))
        self.assertIn("через 30 сек.", err)
        err = format_http_error(httpx.Response(429, headers={"Retry-After": "120"}))
        self.assertIn("через 2 мин.", err)
        err = format_http_error(httpx.Response(429, headers={"Retry-After": "7200"}))
        self.assertIn("через 2 ч.", err)

    def test_long_detail_is_clipped(self):
        err = format_http_error(httpx.Response(400, json={"detail": "x" * 1000}))
        self.assertLessEqual(len(err), len("Проверьте данные: ") + core.MAX_ERROR_DETAIL)
        self.assertTrue(err.endswith("…"))

    def test_handle_response(self):
        res = handle_response(httpx.Response(200, json={"config": ok_config()}))
        self.assertTrue(res.ok)
        self.assertEqual(res.config, ok_config())
        self.assertEqual(res.status_code, 200)
        res = handle_response(httpx.Response(201, json={"config": ok_config()}))
        self.assertTrue(res.ok)
        res = handle_response(httpx.Response(200, text="not json"))
        self.assertFalse(res.ok)
        self.assertIn("ожидался JSON", res.error)
        res = handle_response(httpx.Response(200, json={"detail": "x"}))
        self.assertFalse(res.ok)
        self.assertIn("отсутствует поле config", res.error)
        for bad in ({"config": ""}, {"config": "   "}, {"config": 123}, {"config": None}, ["x"]):
            res = handle_response(httpx.Response(200, json=bad))
            self.assertFalse(res.ok, bad)
            self.assertIn("отсутствует поле config", res.error)
        res = handle_response(
            httpx.Response(429, headers={"Retry-After": "90"}, json={"detail": "slow down"})
        )
        self.assertFalse(res.ok)
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.retry_after, 90)
        self.assertIn("через 2 мин.", res.error)


class TestRegisterAccount(unittest.TestCase):
    def test_success_request_shape(self):
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json={"config": ok_config()})

        with make_client(handler) as client:
            result = register_account("ab", "secret", client=client)
            self.assertFalse(client.is_closed)
        self.assertTrue(result.ok)
        self.assertEqual(result.config, ok_config())
        self.assertEqual(len(seen), 1)
        req = seen[0]
        self.assertEqual(req.method, "POST")
        self.assertEqual(str(req.url), DEFAULT_API_URL)
        self.assertEqual(json.loads(req.content), {"login": "ab", "password": "secret"})
        self.assertEqual(req.headers["accept"], "application/json")
        self.assertEqual(req.headers["user-agent"], f"pepega-register/{__version__}")

    def test_custom_api_url(self):
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json={"config": "x"})

        with make_client(handler) as client:
            register_account("ab", "secret", api_url="https://example.test/register", client=client)
        self.assertEqual(str(seen[0].url), "https://example.test/register")

    def test_posting_safely_handles_http_errors(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"detail": "логин уже занят"})

        with make_client(handler) as client:
            result = register_account("ab", "secret", client=client)
        self.assertFalse(result.ok)
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.error, "Проверьте данные: логин уже занят")

    def test_network_errors(self):
        def connect_error(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        with make_client(connect_error) as client:
            result = register_account("ab", "secret", client=client)
        self.assertFalse(result.ok)
        self.assertIsNone(result.status_code)
        self.assertIn("Не удалось подключиться к api.pepega.top:8443", result.error)
        self.assertIn("8443", result.error)

        def timeout(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=request)

        with make_client(timeout) as client:
            result = register_account("ab", "secret", client=client)
        self.assertFalse(result.ok)
        self.assertIn("не ответил вовремя", result.error)
        self.assertIn("попробуйте войти", result.error)

        def proto_error(request: httpx.Request) -> httpx.Response:
            raise httpx.RemoteProtocolError("peer closed connection", request=request)

        with make_client(proto_error) as client:
            result = register_account("ab", "secret", client=client)
        self.assertFalse(result.ok)
        self.assertIn("Сетевая ошибка", result.error)
        self.assertIn("peer closed connection", result.error)


class TestFilesAndMeta(unittest.TestCase):
    def test_write_config_file_sets_private_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "halloy_ab.toml")
            write_config_file(path, ok_config())
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), ok_config())
            if os.name == "posix":
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
                # existing file with looser permissions gets tightened
                os.chmod(path, 0o644)
                write_config_file(path, "new content")
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
                with open(path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read(), "new content")

    def test_write_config_file_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "no-such-dir", "config.toml")
            with self.assertRaises(OSError):
                write_config_file(missing, "x")

    def test_default_halloy_dir(self):
        with mock.patch.object(core.sys, "platform", "linux"), mock.patch.dict(
            os.environ, {"XDG_CONFIG_HOME": "/xdg"}, clear=True
        ):
            self.assertEqual(default_halloy_dir(), Path("/xdg/halloy"))
        with mock.patch.object(core.sys, "platform", "linux"), mock.patch.dict(
            os.environ, {"HOME": "/home/u", "USERPROFILE": "/home/u"}, clear=True
        ):
            self.assertEqual(default_halloy_dir(), Path("/home/u/.config/halloy"))
        with mock.patch.object(core.sys, "platform", "win32"), mock.patch.dict(
            os.environ, {"APPDATA": "C:/Users/u/AppData/Roaming"}, clear=True
        ):
            self.assertEqual(default_halloy_dir(), Path("C:/Users/u/AppData/Roaming/halloy"))
        with mock.patch.object(core.sys, "platform", "win32"), mock.patch.dict(
            os.environ, {}, clear=True
        ):
            self.assertIsNone(default_halloy_dir())
        with mock.patch.object(core.sys, "platform", "darwin"), mock.patch.dict(
            os.environ, {"HOME": "/Users/u", "USERPROFILE": "/Users/u"}, clear=True
        ):
            self.assertEqual(
                default_halloy_dir(), Path("/Users/u/Library/Application Support/halloy")
            )

    def test_version_and_no_gui_import(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, pepega_register.core; "
                "assert 'customtkinter' not in sys.modules; "
                "assert 'tkinter' not in sys.modules",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_modules_compile(self):
        import py_compile

        for rel in ("client.py", "pepega_register/__init__.py", "pepega_register/core.py",
                    "pepega_register/ui.py"):
            with self.subTest(module=rel):
                py_compile.compile(str(ROOT / rel), doraise=True)

    def test_register_result_is_frozen_dataclass(self):
        res = RegisterResult(True, config="x")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            res.ok = False  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
