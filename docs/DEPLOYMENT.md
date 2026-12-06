# Работающая установка

Адрес: http://45.144.175.10 (HTTP по согласованию).

Nginx слушает порт 80 и проксирует запросы в FastAPI на `127.0.0.1:8000`.
Приложение работает от отдельного пользователя `hnanalytics`, один worker, ограничение памяти 512 МБ.
Обе службы включены в автозапуск. Текущий релиз: `/opt/hackernews/releases/20261206-01`.
Ссылка на него: `/opt/hackernews/current`.

## Управление на сервере

```bash
sudo systemctl status hnanalytics nginx --no-pager
sudo systemctl restart hnanalytics
sudo journalctl -u hnanalytics -n 100 --no-pager
sudo nginx -t
```

База с предрасчётом: `/opt/hackernews/shared/hn.db`.
Настройки API: `/opt/hackernews/shared/runtime.env`.
Служба: `/etc/systemd/system/hnanalytics.service`.
Конфигурация nginx: `/etc/nginx/sites-available/hnanalytics`.

Python 3.12 уже имелся в `/opt/python/`; системный Python 3.8 сохранён.
Окружение релиза: `/opt/hackernews/releases/20261206-01/venv`.
Зависимости для API и инференса перечислены в `requirements-server.txt`; тяжёлые зависимости обучения на сервер не устанавливались.
Wheel приложения устанавливается с `--no-deps` после этих зависимостей.

## Проверки

Проверены с внешнего адреса: главная страница, профиль Python, `/api/health`, `/api/evaluation`,
`/api/ml/neighbors?tech=rust&limit=3`, `/api/techs/python/forecast`.
Word2Vec выполняет расчёт при запросе. Человеческие метрики совпадают с локальным срезом.
Сохранены 93 713 статей, 1 045 657 комментариев, 121 набор метрик и 121 статус прогноза.

Пакет установки и результаты проверок находятся в `artifacts/deployment-2026-12-06/`.
Пароль SSH, приватный ключ и исходные ответы разметчика на сервер приложения не копировались.

Для HTTPS нужно заполнить домен и email в локальном `.env`, направить DNS на сервер и настроить TLS в reverse proxy.
