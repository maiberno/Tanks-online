# Танчики онлайн (часть 1)

Все файлы лежат в корне репозитория.

- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn server:app --host 0.0.0.0 --port $PORT`
- Instance Type: Free

Комнаты хранятся в памяти: после сна или перезапуска сервера создайте новую.

## Комнаты и сохранение
Добавлен `storage.py` (SQLite, файл `tanks.db`, путь меняется переменной `DB_PATH`).
На бесплатном Render диск временный: после сна, перезапуска или обновления база стирается.
