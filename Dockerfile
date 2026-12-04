# 官方 Playwright image：已內建 Chromium 與所有系統相依套件
# 版本必須與 requirements.txt 的 playwright==1.50.0 一致
FROM mcr.microsoft.com/playwright/python:v1.50.0-jammy

WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 10000
CMD gunicorn --workers 1 --threads 4 --timeout 180 --bind 0.0.0.0:${PORT:-10000} main:app
