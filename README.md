# pepega-register-client

Клиент для регистрации аккаунтов на IRC-сети **irc.pepega.top**.

---

## Что делает

1. Проверяет логин и пароль локально (те же правила, что на сервере).
2. Отправляет логин и пароль на `https://api.pepega.top:8443/register` в фоновом
   потоке — окно не зависает, пока идёт запрос.
3. Сервер создаёт пользователя, регистрирует аккаунт в Ergo и настраивает bouncer.
4. Клиент получает готовый TOML-конфиг для Halloy.
5. Конфиг можно скопировать в буфер обмена или сохранить в файл (на Linux/macOS
   файл создаётся с правами `0600`, т.к. внутри пароль).

---

## Скачать

Готовые сборки лежат в разделе [**Releases**]:

| ОС      | Файл                             |
|---------|----------------------------------|
| Windows | `pepega-register.exe`            |
| Linux   | `pepega-register-linux.tar.gz`   |

---

## Как использовать

### Windows

1. Скачай `pepega-register.exe` из последнего релиза.
2. Запусти двойным кликом. Если SmartScreen предупреждает — нажми
   **«Подробнее»** → **«Выполнить в любом случае»** (бинарник без подписи).
3. Введи логин, пароль и повтори пароль, нажми **«Регистрация»**.
4. Когда появится зелёное сообщение — нажми **«Сохранить как файл…»**.
5. Сохрани конфиг как `%APPDATA%\halloy\config.toml` (папку `halloy`
   в `%APPDATA%` нужно создать, если её нет).
6. Запусти Halloy — он подключится к сети автоматически.

### Linux

```bash
# Скачать и распаковать архив из релиза
tar -xzf pepega-register-linux.tar.gz
# Запустить
./pepega-register
```

После регистрации сохрани конфиг в `~/.config/halloy/config.toml`
(папку `halloy` создать, если её нет).

---

## Как выглядит конфиг

```toml
[servers.pepega]
nickname = "твой_логин"
server = "irc.pepega.top"
port = 6690
tls = true

[servers.pepega.sasl.plain]
username = "твой_логин"
password = "твой_пароль"
```

Этот файл — обычный конфиг Halloy. Если ты уже пользуешься Halloy
и у тебя есть другие сети — просто добавь секцию `[servers.pepega]`
к своему существующему конфигу.

> **Важно:** в сохранённом конфиге пароль от IRC лежит открытым текстом
> (так требует SASL PLAIN в Halloy). Не публикуй `config.toml` и не вставляй
> его в чужие чаты; на Linux/macOS клиент создаёт файл с правами `0600`.

---

## Требования

- Логин: от 2 до 32 символов, латиница, цифры и ``_ - [ ] \ ^ { } | ` ``,
  начинается с буквы.
- Пароль: от 6 до 64 символов, без пробелов.
- Один IP может создать не больше 3 аккаунтов в час.

Клиент проверяет эти правила до отправки запроса и показывает понятные
сообщения об ошибках сервера (включая `429` с временем повторной попытки).

---

## Частые вопросы

**Программа не подключается к серверу.**
Проверь, что `api.pepega.top:8443` доступен из твоей сети. Иногда корпоративные
файрволы или провайдеры блокируют нестандартные порты.

**Я забыл пароль.**
На сервере пароль хранится не в открытом виде, поэтому восстановить его нельзя —
обратись к администратору сети для сброса. При этом в локальном конфиге Halloy
пароль хранится открытым текстом (см. предупреждение выше), так что не теряй
сохранённый `config.toml`.

**Halloy не подключается после сохранения конфига.**
Проверь путь: файл должен лежать ровно в `config.toml` в папке Halloy,
а не быть вложенным в подпапку. Формат — TOML, не JSON.

---

## Для разработчиков

### Структура

```
client.py                  # точка входа (GUI)
pepega_register/
├── __init__.py            # версия и URL API по умолчанию
├── core.py                # валидация, запрос к API, разбор ошибок, запись файла
└── ui.py                  # интерфейс CustomTkinter
tests/
├── test_core.py           # юнит-тесты логики (без GUI)
└── test_ui_smoke.py       # smoke-тест окна (если есть дисплей и customtkinter)
```

### Запуск из исходников

```bash
git clone https://github.com/Debil22/pepega-register-client.git
cd pepega-register-client

python -m venv venv
source venv/bin/activate     # Linux
# venv\Scripts\activate.bat  # Windows

pip install -r requirements.txt
python client.py
```

Для отладки на другой сервер можно указать переменную окружения
`PEPEGA_API_URL` (по умолчанию `https://api.pepega.top:8443/register`).

### Тесты и линтер

```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
ruff check .
```

Юнит-тесты не требуют GUI и сетевого доступа: HTTP-запросы подменяются через
`httpx.MockTransport`. Smoke-тест интерфейса автоматически пропускается, если
нет дисплея или `customtkinter`.

### Сборка бинарников

```bash
pip install -r requirements-dev.txt
pyinstaller --clean --onefile --windowed \
    --collect-all customtkinter --collect-data certifi \
    --name pepega-register client.py
```

Готовый файл — в `dist/`. На Linux бинарник упаковывается в
`pepega-register-linux.tar.gz`, чтобы сохранить права на запуск.

### Автоматические релизы и CI

- `.github/workflows/ci.yml` — линтер и тесты на Ubuntu и Windows при пушах
  в `main` и pull request'ах.
- `.github/workflows/release.yml` — сборка бинарников для Windows и Linux
  (Ubuntu 22.04) при пуше тега вида `v*` и создание GitHub Release:

```bash
git tag v1.1.0
git push origin v1.1.0
```

### Лицензия

MIT — см. [LICENSE](LICENSE).
