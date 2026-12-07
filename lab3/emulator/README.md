## Результати локального тестування

Дата тестування: 07.12.2026.
Тривалість: 30 секунд.

| Датчик | Надіслано | Помилки |
|---|---:|---:|
| temperature | 534 | 0 |
| humidity | 382 | 0 |
| light | 285 | 0 |
| Разом | 1201 | 0 |

Усі повідомлення успішно прийняті локальним
HTTP-приймачем із кодом відповіді 202 Accepted.

Успішність надсилання становить 100%.

## Камера та запуск усіх датчиків

Камера генерує PNG-зображення кожні 20 секунд (налаштування `CAMERA_INTERVAL_SECONDS`, 10–30 с). Після завантаження в S3 надсилає метадані до API. Для спільного запуску з каталогу lab3:

```powershell
$env:DURATION_SECONDS = "300"
.\.venv\Scripts\python.exe emulator/run_all.py
```

Docker: `docker build -t lab3-emulator ./emulator`, потім `docker run --rm -e SENSOR_API_URL -e SENSOR_API_KEY -e DURATION_SECONDS lab3-emulator`.
