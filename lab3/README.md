# Лабораторна робота №3. Serverless-обробка даних IoT

Робота реалізована на AWS у регіоні `eu-north-1`.

Емулятор надсилає дані температури, вологості, освітленості та камери. API Gateway і Lambda приймають повідомлення, SQS передає їх до обробника. Оброблені дані зберігаються в RDS MySQL, сирі — у DynamoDB, зображення — у S3. Історія доступна через HTTP API. Для помилкових повідомлень налаштовано DLQ.

Публічна адреса приймача на момент розгортання:
`https://j6jgbynhs1.execute-api.eu-north-1.amazonaws.com/measurements`

## Структура

- `emulator/` — емулятор, конфігурація, Dockerfile та інструкція запуску.
- `functions/ingest/` — приймання повідомлень і URL для камери.
- `functions/storage/` — обробка, MySQL, DynamoDB та читання історії.
- `terraform/` — опис інфраструктури AWS.
- `docs/` — документація до завдань і схема архітектури.

## Запуск

Після підготовки пакетів Lambda та розгортання Terraform отримати адресу і ключ (PowerShell, з каталогу `lab3`):

```powershell
cd terraform
$env:SENSOR_API_URL = terraform output -raw ingest_url
$env:SENSOR_API_KEY = terraform output -raw api_key
cd ..
$env:DURATION_SECONDS = "300"
.\.venv\Scripts\python.exe emulator/run_all.py
```

Історія: `GET /sensors/{sensor_id}/history?limit=5&source=sql` або `source=nosql`. Запити до API потребують заголовка `x-api-key`.

Секрети та Terraform state не додаються до Git. Після захисту ресурси видаляються командою `terraform destroy` з каталогу `terraform`.

## Фінальне тестування

Емулятор працював протягом 300 секунд.

| Датчик | Запитів | Успішних | Помилок |
|---|---:|---:|---:|
| Температура | 5708 | 5695 | 13 |
| Вологість | 3811 | 3806 | 5 |
| Освітленість | 2887 | 2882 | 5 |
| Камера | 15 | 15 | 0 |
| Разом | 12421 | 12398 | 23 |

На початку запуску виникло 23 помилки надсилання.
Надалі нових помилок не зафіксовано.

Камера успішно завантажила всі 15 зображень у S3.