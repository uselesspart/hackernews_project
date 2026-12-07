# Работающая установка

Адрес: https://hn-tracker.duckdns.org. Домен DuckDNS направлен на `45.144.175.10`.
HTTP-запросы к домену перенаправляются на HTTPS. Прямой доступ по IP сохранён: http://45.144.175.10.

Nginx принимает HTTP на порту 80 и HTTPS на порту 443, проксируя запросы в FastAPI на `127.0.0.1:8000`.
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

## Домен и HTTPS

Подключён `hn-tracker.duckdns.org`; в локальном `.env` записан `DEPLOY_DOMAIN`.
Сертификат Let's Encrypt выпущен через HTTP-01 и webroot `/var/www/hn-acme`.
Конфигурация домена: `/etc/nginx/sites-available/hnanalytics-domain`.
Сертификат: `/etc/letsencrypt/live/hn-tracker.duckdns.org/fullchain.pem`.
Закрытый ключ остаётся на сервере и в артефакты не копируется.

Certbot установлен отдельно от приложения: `/opt/hackernews/certbot`.
Таймер `hnanalytics-certbot-renew.timer` проверяет продление дважды в сутки
со случайной задержкой. После успешного продления выполняются `nginx -t` и reload nginx.
Пробное продление `certbot renew --dry-run` проверено.

```bash
sudo systemctl status hnanalytics-certbot-renew.timer --no-pager
sudo systemctl list-timers hnanalytics-certbot-renew.timer --no-pager
sudo /opt/hackernews/certbot/bin/certbot certificates
sudo /opt/hackernews/certbot/bin/certbot renew --dry-run --no-random-sleep-on-renew
sudo journalctl -u hnanalytics-certbot-renew.service -n 50 --no-pager
```

Проверены HTTPS и HTTP-редирект, главная страница и вычисление соседей Word2Vec
на настольном и мобильном экранах. Результаты и публичная конфигурация сохранены
в `artifacts/deployment-domain-2026-12-07/`.
Резервная копия исходного HTTP-vhost: `/opt/hackernews/rollback/https-before-20261207/`.
