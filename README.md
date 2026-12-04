# АвтоПрофи-Сервис

Учебная информационная система автосервиса на Flask + Firebase. Дизайн «AUTO PROFI — BLACK EDITION» сохранён. Все рабочие данные хранятся в Cloud Firestore и не теряются при перезапуске сервера.

## Технологии

Python 3.14 · Flask 3.1 · Firebase Authentication · Google Cloud Firestore (Firebase Admin SDK) · HTML5 · CSS3 · JavaScript · Bootstrap 5 · Bootstrap Icons.

## Структура

```
app.py                  фабрика приложения, общая проверка доступа, главная панель
config.py               конфигурация из переменных окружения
app/
  firebase.py           ленивое подключение Firebase Admin SDK
  repository.py         единственный слой работы с Firestore + транзакции
  security.py           роли, матрица прав, переходы статусов, декораторы
  csrf.py               CSRF-токен, привязанный к сессии
  validation.py         VIN, год, Decimal-деньги, CSV-безопасность
  presenters.py         подготовка документов для шаблонов
  routes/               Flask Blueprints (auth, requests, clients, vehicles,
                        work_catalog, parts, employees, reports)
templates/              HTML-шаблоны
static/css/style.css    тёмная тема
static/js/              Firebase Web SDK (логин), CSRF-заголовок
tools/promote_admin.py  назначение первого администратора
tests/                  автотесты (unittest, in-memory Firestore)
```

## Установка (Windows, PowerShell)

```powershell
cd D:\AutoProfi
py -3.14 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Если политика PowerShell запрещает активацию:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

## Firebase

1. Создан проект `autoprofi-service` (ID не меняется).
2. Firebase Console → **Project settings** → **Service accounts** → **Generate new private key**.
3. Положите скачанный JSON в `firebase\serviceAccountKey.json`. Файл в `.gitignore`, в Git не попадёт.
4. Включите Authentication → Sign-in method → Email/Password.
5.-firestore: Database → Cloud Firestore → Create database (если ещё нет). Правила доступа через Admin SDK не зависят от client-side rules; для Web SDK достаточно правил по умолчанию для авторизованных пользователей.

Создайте `.env` в корне (по образцу `.env.example`):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

```dotenv
FLASK_SECRET_KEY=<сгенерированная строка>
FIREBASE_CREDENTIALS=firebase/serviceAccountKey.json
FLASK_COOKIE_SECURE=0
SESSION_LIFETIME_MINUTES=480
FLASK_DEBUG=0
```

`SECRET_KEY` читается **только** из окружения; при отсутствии или длине < 32 приложение откажется запуститься с понятным сообщением.

## Первый вход администратора

1. Зарегистрируйтесь через форму логина — профиль получит роль `user`.
2. Назначьте администратора:
   ```powershell
   python tools/promote_admin.py ваш@email.ru
   ```
3. Войдите заново — роль прочитается из Firestore.

Самостоятельно повысить роль через форму, JS или HTTP-запрос невозможно.

### Резервная копия и очистка демо-данных

```powershell
python tools\backup_firestore.py
python tools\clear_demo_data.py
python tools\clear_demo_data.py --apply
python tools\clear_demo_data.py --apply --delete-auth
```

Первый скрипт сохраняет все коллекции в `backups\<дата-время>.json`. Второй показывает, какие демонстрационные записи будут удалены; `--apply` удаляет только их и никогда не трогает администратора. `--delete-auth` дополнительно удаляет демо-пользователей из Firebase Authentication. Обе папки (`backups`, `exports`) исключены из Git.

Даты демо-записей можно привести к реалистичным относительно текущего дня:

```powershell
python tools\realistic_dates.py
python tools\realistic_dates.py --apply
```

Скрипт распределяет клиентов и автомобили по прошедшим месяцам, а заявки — по статусам (новые — сегодня, завершённые — несколько недель назад) и обновляет историю и складские движения. Seed-скрипт тоже использует относительные даты.

### Демонстрационные сотрудники

```powershell
python tools\seed_staff.py
```

Скрипт создаёт в Firebase Authentication и Firestore четыре учётные записи: приёмщика, механика, кладовщика и директора; назначает механика исполнителем заявок с пустым исполнителем. Существующего администратора он не трогает. Пароли сохраняются локально в `exports\staff_credentials.json` (папка исключена из Git).

## Запуск

```powershell
$env:FLASK_APP="app.py"
$env:FLASK_DEBUG="0"
flask run --host 127.0.0.1 --port 5000
```
либо `python app.py`. Debug включается только явным `$env:FLASK_DEBUG="1"` в локальной разработке.

## Роли и матрица прав

| Раздел / действие | admin | director | receptionist | mechanic | storekeeper | user |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Главная панель | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Заявки: просмотр | ✓ | ✓ | ✓ | ✓ | — | — |
| Заявки: создание, назначение, работы/запчасти | ✓ | ✓ | ✓ | — | — | — |
| Заявки: статусы | по правилам переходов | по правилам переходов | по правилам переходов | только «На диагностике → Ожидает согласования» и «В работе → Готово» | — | — |
| Заявки: удаление | ✓ | — | — | — | — | — |
| Клиенты, автомобили | ✓ | ✓ | ✓ | — | — | — |
| Каталог работ: просмотр | ✓ | ✓ | — | ✓ | — | — |
| Каталог работ: изменение | ✓ | ✓ | — | — | — | — |
| Склад: просмотр и движения | ✓ | ✓ | — | — | ✓ | — |
| Склад: удаление | ✓ | — | — | — | — | — |
| Сотрудники: просмотр | ✓ | ✓ | — | — | — | — |
| Сотрудники: роли и блокировка | ✓ | — | — | — | — | — |
| Отчёты | ✓ | ✓ | — | — | — | — |

Доступ по умолчанию запрещён: маршрут без явной проверки прав закрыт. Роль и флаг `active` перепроверяются в Firestore на **каждом** запросе, поэтому блокировка действует немедленно. Заблокированный пользователь также получает `disabled=true` в Firebase Authentication. Последнего активного администратора нельзя заблокировать или понизить.

Переходы статусов: `Новая → На диагностике → Ожидает согласования → Согласована → В работе → Готово → Выдано`; из активных статусов допустима `Отменена` (право приёмщика/администратора). Произвольные переходы и обход прямым URL отклоняются.

### Заказ-наряд, скидка, оплата

Заявка оформляется на клиента и автомобиль из справочников; нового клиента и его автомобиль можно создать прямо из формы заявки (марка, модель, год, госномер, VIN). В заказ-наряд добавляются работы из каталога и запчасти со склада с указанием количества; стоимость считается в `Decimal` с копейками.

- Скидку в процентах с основанием назначают только `director` и `admin` — серверная проверка действия `requests.discount`, обход прямым POST даёт 403.
- Переход «Ожидает согласования → Согласована» фиксирует состав и сумму. При согласовании запчасти **резервируются** (`reserved`), при выдаче — списываются; каждое движение содержит номер заявки. При нехватке остатка согласование отклоняется.
- Изменение состава или скидки согласованного заказа возвращает его на «Ожидает согласования», резерв снимается, а прежняя сумма сохраняется в `history` (`old_total`).
- Статус «Выдано» устанавливается только после полной оплаты. Оплата фиксирует сумму, способ (наличные / карта / безналичный расчёт), дату и сотрудника. Выручка на главной и в отчётах считается по коллекции `payments` за выбранный период.
- Печатная форма заказ-наряда доступна кнопкой «Заказ-наряд» в карточке заявки.
- Удаление запчасти, которая входит в активную заявку, блокируется; после закрытия заявки удаление доступно.

## Схема Firestore

| Коллекция | Поля | Идентификатор |
|---|---|---|
| `users` | uid, name, email, phone, role, active, created_at | UID Firebase |
| `clients` | name, phone, email, created_at | авто ID |
| `vehicles` | client_id, brand, model, year, plate, vin, created_at | авто ID |
| `work_catalog` | name, category, description, price (строка Decimal), duration, created_at | авто ID |
| `parts` | name, article, category, quantity, reserved, min_quantity, purchase_price, sale_price (строки Decimal), created_at | авто ID |
| `stock_movements` | part_id, part_name, article, type, quantity, comment, request_id, user_id, created_at | авто ID |
| `requests` | client_id, vehicle_id, assignee_id, problem, status, diagnosis, works[], parts[], total_works, total_parts, subtotal, discount_percent, discount_reason, discount_amount, total, history[], created_at, updated_at | авто ID |
| `payments` | request_id, amount, method, paid_at, user_id, created_at | авто ID |

`works[]` / `parts[]` хранят снимок `{line_id, work_id|part_id, name, price, quantity, amount}`; `line_id` уникален и защищает от повторного списания. Списание запчасти, запись движения и обновление заявки выполняются одной транзакцией Firestore. `len()+1` и `max()+1` нигде не используются.

Денежные значения хранятся строками и считаются через `Decimal` (копейки поддерживаются, float не применяется). VIN проверяется по длине 17 и алфавиту без I/O/Q; год — от 1900 до текущего + 1.

## Безопасность

- Flask-сессия: `HttpOnly`, `SameSite=Lax`, `Secure` при `FLASK_COOKIE_SECURE=1`, время жизни ограничено.
- CSRF: синхронизационный токен в сессии; все POST/PUT/PATCH/DELETE требуют поле `csrf_token` или заголовок `X-CSRF-Token` (JS-логин берёт токен из `<meta>`). Реализовано без новых зависимостей.
- Firebase ID-токен проверяется на сервере; роль и активность берутся из Firestore, а не из клиента.
- 401 для неавторизованных API-запросов, 403 для нехватки прав.
- CSV: период, UTF-8 BOM, `;` для Excel, нейтрализация значений начинающихся с `= + - @`.
- Секреты не логируются; `__pycache__`, `.env` и ключ сервисного аккаунта исключены из Git.

## Тесты

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

Тесты на pytest (`tests/test_order_workflow.py`) покрывают расчёт стоимости и скидки, права на скидку, резерв и списание запчастей, запрет выдачи без оплаты, быстрое создание клиента и автомобиля, печатную форму, запрет удаления запчасти из активной заявки и матрицу ролей. Всего 30 тестов, включая 21 unittest-тест; отдельный запуск: `python -m unittest discover -s tests -v` — 21 тест. Все тесты используют in-memory заглушку Firestore и не пишут в рабочую базу. Интеграционная проверка с реальным ключом: `python -m app.firebase_test` (только чтение).

Проверено на реальном проекте `autoprofi-service`: Firestore доступен, коллекция `users` содержит 3 профиля, существующий администратор с ролью `admin` сохранён; все страницы открываются под сессией администратора (HTTP 200), пустые разделы показывают пустые состояния.

## Отчёт по замечаниям преподавателя

| № | Статус | Что исправлено |
|---|---|---|
| 1 | ✓ | Все данные в Firestore, CRUD, авто-ID, транзакции, обработка ошибок |
| 2 | ✓ | Матрица прав, deny by default, перепроверка роли из Firestore, 401/403 |
| 3 | ✓ | SECRET_KEY только из env, валидация длины, `.env.example`, cookie-флаги |
| 4 | ✓ | Регистрация → роль `user`, назначение ролей только админом, блокировка в Auth+Firestore |
| 5 | ✓ | Статистика и отчёты считаются из Firestore, популярность по частоте |
| 6 | ✓ | Заявки ссылаются на клиента, авто, исполнителя; ID проверяются |
| 7 | ✓ | Разрешённые переходы статусов + права по роли, исполнитель выбирается из реальных механиков |
| 8 | ✓ | Работы/запчасти в заявке, Decimal-суммы, остатки, транзакции, история, защита от двойного списания |
| 9 | ✓ | CSRF на всех изменяющих запросах, формы и JS обновлены |
| 10 | ✓ | Сотрудники = users Firestore, роли/блокировка, защита последнего админа |
| 11 | ✓ | requirements.txt, .env.example, README |
| 12 | ✓ | Debug только через FLASK_DEBUG |
| 13 | ✓ | Личные email убраны, тестовая запись в Firestore удалена, pyc удалены |
| 14 | ✓ | Проверка VIN и года |
| 15 | ✓ | Decimal, копейки, подтверждение убыточной цены |
| 16 | ✓ | Фильтр по датам, BOM, заголовки, экранирование формул |
| 17 | ✓ | Подсказка о минимуме 6 символов на странице входа/регистрации и проверка до отправки |
| 18 | ✓ | История движений в Firestore, ID генерируются автоматически |
| 19 | ✓ | Пустой script.js удалён, добавлены автотесты бизнес-процессов и безопасности |

Ограничение: интеграционные тесты с реальной базой требуют наличия `firebase/serviceAccountKey.json` у владельца проекта; в поставку ключ не входит.
