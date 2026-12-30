"""Бизнес-логика регистрации на IRC pepega.top.

Модуль не зависит от GUI (tkinter/customtkinter): валидация, запрос к API,
разбор ошибок и сохранение конфига тестируются отдельно.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import DEFAULT_API_URL, __version__

DEFAULT_TIMEOUT = 60.0
DEFAULT_CONNECT_TIMEOUT = 10.0
MAX_ERROR_DETAIL = 300
USER_AGENT = f"pepega-register/{__version__}"

LOGIN_MIN = 2
LOGIN_MAX = 32
PASSWORD_MIN = 6
PASSWORD_MAX = 64

# IRC-ник: латиница, цифры и _ - [ ] \ ^ { } | `, первый символ — буква.
LOGIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-\[\]\\^{}|`]{1,31}")

LOGIN_CHARS_HINT = "латиница, цифры и _ - [ ] \\ ^ { } | `"
LOGIN_FORMAT_ERROR = (
    f"Логин может содержать {LOGIN_CHARS_HINT} и должен начинаться с буквы"
)


@dataclass(frozen=True)
class RegisterResult:
    """Результат попытки регистрации."""

    ok: bool
    config: str | None = None
    error: str | None = None
    status_code: int | None = None
    retry_after: int | None = None


# ---------------------------------------------------------------------------
# Валидация
# ---------------------------------------------------------------------------

def validate_login(login: str) -> str | None:
    """Вернуть текст ошибки для логина или None, если логин корректен."""
    if not login:
        return "Введите логин"
    if len(login) < LOGIN_MIN or len(login) > LOGIN_MAX:
        return f"Логин должен быть от {LOGIN_MIN} до {LOGIN_MAX} символов"
    if not LOGIN_RE.fullmatch(login):
        return LOGIN_FORMAT_ERROR
    return None


def validate_password(password: str) -> str | None:
    """Вернуть текст ошибки для пароля или None, если пароль корректен."""
    if not password:
        return "Введите пароль"
    if len(password) < PASSWORD_MIN:
        return f"Пароль должен быть минимум {PASSWORD_MIN} символов"
    if len(password) > PASSWORD_MAX:
        return f"Пароль должен быть не длиннее {PASSWORD_MAX} символов"
    if any(ch.isspace() for ch in password):
        return "Пароль не должен содержать пробелов"
    return None


def validate_credentials(login: str, password: str, confirm: str | None = None) -> str | None:
    """Проверить логин, пароль и (необязательно) подтверждение пароля."""
    error = validate_login(login) or validate_password(password)
    if error:
        return error
    if confirm is not None and password != confirm:
        return "Пароли не совпадают"
    return None


# ---------------------------------------------------------------------------
# Разбор ответов и ошибок API
# ---------------------------------------------------------------------------

def _clip(text: str, limit: int = MAX_ERROR_DETAIL) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _format_detail(detail: object) -> str:
    if detail is None:
        return ""
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts: list[str] = []
        for item in detail:
            if isinstance(item, dict):
                msg = item.get("msg") or item.get("message") or ""
                loc = item.get("loc")
                if isinstance(loc, (list, tuple)):
                    loc = ".".join(
                        str(part) for part in loc if part not in ("body", "query", "path")
                    )
                if loc and msg:
                    parts.append(f"{loc}: {msg}")
                elif msg:
                    parts.append(str(msg))
                else:
                    parts.append(json.dumps(item, ensure_ascii=False))
            else:
                parts.append(str(item))
        return "; ".join(parts)
    if isinstance(detail, dict):
        msg = detail.get("msg") or detail.get("message")
        if msg:
            return str(msg)
        return json.dumps(detail, ensure_ascii=False)
    return str(detail)


def extract_error_detail(response: httpx.Response) -> str:
    """Достать человекочитаемую деталь ошибки из JSON или текста ответа."""
    data: object = None
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        if "detail" in data:
            return _format_detail(data["detail"])
        for key in ("message", "error", "msg"):
            if data.get(key):
                return _format_detail(data[key])
    text = (response.text or "").strip()
    if text.startswith("<"):
        match = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
        if match:
            return _format_detail(match.group(1))
        return "сервер вернул HTML-страницу ошибки"
    if not text and data is not None:
        return _format_detail(data)
    return text


def _retry_after_seconds(response: httpx.Response) -> int | None:
    raw = (response.headers.get("Retry-After") or "").strip()
    if raw.isdigit():
        return int(raw)
    return None


def _human_wait(seconds: int) -> str:
    if seconds <= 0:
        return "попробуйте ещё раз"
    if seconds < 60:
        return f"через {seconds} сек."
    if seconds < 3600:
        return f"через {(seconds + 59) // 60} мин."
    return f"через {(seconds + 3599) // 3600} ч."


def format_http_error(response: httpx.Response) -> str:
    """Собрать понятное сообщение об ошибке по HTTP-ответу сервера."""
    status = response.status_code
    detail = _clip(extract_error_detail(response))
    if status == 429:
        retry = _retry_after_seconds(response)
        wait = _human_wait(retry) if retry is not None else "через час"
        return f"Слишком много попыток. Попробуйте {wait}."
    if status in (400, 422):
        if detail:
            return f"Проверьте данные: {detail}"
        return "Проверьте данные: сервер отклонил запрос"
    if status >= 500:
        return f"Ошибка сервера ({status}): {detail}" if detail else f"Ошибка сервера ({status})"
    if status in (401, 403):
        return f"Доступ запрещён ({status}): {detail}" if detail else f"Доступ запрещён ({status})"
    if status == 404:
        return "Сервис регистрации не найден (404). Возможно, API переехал или сервер недоступен."
    return f"Ошибка {status}: {detail}" if detail else f"Ошибка {status}"


def handle_response(response: httpx.Response) -> RegisterResult:
    """Преобразовать HTTP-ответ сервера в RegisterResult."""
    status = response.status_code
    if 200 <= status < 300:
        try:
            data = response.json()
        except ValueError:
            return RegisterResult(
                False, error="Некорректный ответ сервера: ожидался JSON", status_code=status
            )
        config = data.get("config") if isinstance(data, dict) else None
        if not isinstance(config, str) or not config.strip():
            return RegisterResult(
                False,
                error="Некорректный ответ сервера: отсутствует поле config",
                status_code=status,
            )
        return RegisterResult(True, config=config, status_code=status)
    retry_after = _retry_after_seconds(response) if status == 429 else None
    return RegisterResult(
        False,
        error=format_http_error(response),
        status_code=status,
        retry_after=retry_after,
    )


def register_account(
    login: str,
    password: str,
    *,
    api_url: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    client: httpx.Client | None = None,
) -> RegisterResult:
    """Зарегистрировать аккаунт через API и вернуть конфиг Halloy.

    Сетевые ошибки и ошибки сервера не выбрасываются наружу, а возвращаются
    как RegisterResult(ok=False, error="..."), чтобы их можно было показать в UI.
    """
    url = (api_url or os.environ.get("PEPEGA_API_URL", "").strip() or DEFAULT_API_URL)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    def send(http: httpx.Client) -> RegisterResult:
        response = http.post(url, json={"login": login, "password": password}, headers=headers)
        return handle_response(response)

    try:
        if client is not None:
            return send(client)
        with httpx.Client(
            timeout=httpx.Timeout(timeout, connect=connect_timeout),
        ) as owned:
            return send(owned)
    except httpx.TimeoutException:
        return RegisterResult(
            False,
            error=(
                "Сервер не ответил вовремя. Если аккаунт успел создаться, "
                "попробуйте войти с этим паролем или подождите."
            ),
        )
    except httpx.ConnectError:
        host = urlsplit(url).netloc or url
        return RegisterResult(
            False,
            error=(
                f"Не удалось подключиться к {host}. Проверьте подключение к интернету, "
                "VPN/файрвол (порт 8443) или доступность сервера."
            ),
        )
    except httpx.RequestError as exc:
        detail = _clip(str(exc) or type(exc).__name__, 200)
        return RegisterResult(False, error=f"Сетевая ошибка: {detail}")


# ---------------------------------------------------------------------------
# Файлы конфигурации
# ---------------------------------------------------------------------------

def default_halloy_dir() -> Path | None:
    """Каталог конфигурации Halloy для текущей ОС (может ещё не существовать)."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return Path(appdata) / "halloy" if appdata else None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "halloy"
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    return base / "halloy"


def write_config_file(path: str | os.PathLike[str], content: str) -> None:
    """Записать конфиг в файл с правами 0600 (в конфиге лежит пароль)."""
    path_str = os.fspath(path)
    fd = os.open(path_str, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        handle = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        handle.write(content)
    if os.name == "posix":
        try:
            os.chmod(path_str, 0o600)
        except OSError:
            pass
