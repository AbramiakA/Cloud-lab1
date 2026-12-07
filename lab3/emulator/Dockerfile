FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY emulator.py .
COPY config.json .

ENV PYTHONUNBUFFERED=1
ENV DURATION_SECONDS=300

COPY camera.py run_all.py ./
CMD ["python", "run_all.py"]