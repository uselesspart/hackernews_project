# Работающая установка

Адрес: https://hn-tracker.duckdns.org. Домен DuckDNS направлен на `45.144.175.10`.
HTTP-запросы к домену перенаправляются на HTTPS. Прямой доступ по IP сохранён: http://45.144.175.10.

Nginx принимает HTTP на порту 80 и HTTPS на порту 443, проксируя запросы в FastAPI на `127.0.0.1:8000`.
Приложение работает от отдельного пользователя `hnanalytics`, один worker, ограничение памяти 512 МБ.
Обе службы включены в автозапуск. Текущий релиз: `/opt/hackernews/releases/20261213-01`.
Ссылка на него: `/opt/hackernews/current`.

## Управление на сервере

```bash
sudo systemctl status hnanalytics nginx --no-pager
sudo systemctl restart hnanalytics
sudo journalctl -u hnanalytics -n 100 --no-pager
sudo nginx -t
```

База с предрасчётом: `/opt/hackernews/shared/datasets/20261213-01/hn.db`.
Настройки API: `/opt/hackernews/shared/runtime.env`.
Служба: `/etc/systemd/system/hnanalytics.service`.
Конфигурация nginx: `/etc/nginx/sites-available/hnanalytics`.

Python 3.12 уже имелся в `/opt/python/`; системный Python 3.8 сохранён.
Окружение релиза: `/opt/hackernews/releases/20261213-01/venv`.
Зависимости для API и инференса перечислены в `requirements-server.txt`; тяжёлые зависимости обучения на сервер не устанавливались.
Wheel приложения устанавливается с `--no-deps` после этих зависимостей.

## Проверки

Проверены с внешнего адреса: главная страница, профиль Python, `/api/health`, `/api/evaluation`,
`/api/ml/neighbors?tech=rust&limit=3`, `/api/techs/python/forecast`.
Word2Vec выполняет расчёт при запросе, словарь новой модели — 86 823 слова.
Человеческие метрики сохранены как результаты прежней проверки; оценка соседей
явно подписана в интерфейсе как проверка предыдущей модели.
В базе 372 981 статья, из них API учитывает 372 963 живых, 589 722 комментария,
121 набор метрик и 121 статус прогноза: 50 доступных, 71 с недостатком данных.

Пакет установки и результаты проверок текущего релиза находятся в `artifacts/deployment-2026-12-13/`.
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

## Обновление данных 13 декабря 2026 года

Снимок покрывает период с 8 декабря 2025 года по 12 декабря 2026 года,
18:17:24 UTC (21:17:24 МСК). Докачка объединена с основной базой по ID:
5 727 новых статей и 9 361 новый комментарий; пересекающиеся записи обновлены.
Полная база и кеши обработки сохранены локально в `D:\HNData\release-2026-12-13`.

Повторно рассчитаны IRR, VADER, слова, соседи и карта, недельные прогнозы.
Пороги VADER общего и аспектного тона — 0,5, в соответствии с человеческой калибровкой.
Word2Vec повторно не обучался при докачке: используется годовая модель от 11 декабря.
Последняя полная неделя прогноза заканчивается 6 декабря; целевая неделя — 7–13 декабря.
Неполная текущая неделя не включается в обучение прогноза.

Из серверного снимка исключены только кеши очистки, токенов и VADER;
статьи, комментарии и предрасчёт API сохранены. База сайта занимает 303 МиБ
вместо примерно 1,1 ГиБ полной базы. Векторы загружаются через read-only mmap.
В контрольной проверке учёт памяти службы составил около 244 МиБ при лимите 512 МиБ.
Обучение на сервере не запускается.

Перед переключением новый релиз проверен отдельной службой на `127.0.0.1:8001`.
После проверки она остановлена. Проверены целостность SQLite, SHA-256 файлов,
API, инференс, профили с достаточными и недостаточными данными и HTTPS.
Локально прошли 33 проверки импорта/пересчёта, 37 тестов интерфейса и
42 браузерных сценария на настольном и мобильном экранах. После публикации
дополнительно прошли 16 браузерных сценариев по настоящему HTTPS-адресу.

База прежнего сайта остаётся в `/opt/hackernews/shared/hn.db`.
Согласованная резервная копия базы, unit-файла, окружения и сведений о прежнем
релизе находится в `/opt/hackernews/rollback/20261213-01/`.
Новый код, модель и интерфейс находятся в каталоге релиза; `current` переключается
отдельно от данных. Проверки после переключения предусматривают автоматический откат.

Ручной возврат к прежнему релизу, пока сохранены перечисленные файлы:

```bash
sudo systemctl stop hnanalytics
sudo cp -p /opt/hackernews/rollback/20261213-01/hnanalytics.service /etc/systemd/system/hnanalytics.service
sudo cp -p /opt/hackernews/rollback/20261213-01/runtime.env /opt/hackernews/shared/runtime.env
sudo ln -sfn /opt/hackernews/releases/20261206-01 /opt/hackernews/current
sudo systemctl daemon-reload
sudo systemctl start hnanalytics
curl --fail http://127.0.0.1:8000/api/meta
```
