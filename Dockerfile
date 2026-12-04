# Playwright image includes Chromium and its Linux system dependencies.
# Keep this version aligned with playwright==1.50.0 in requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.50.0-jammy

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 10000
CMD ["sh", "-c", "gunicorn --workers 1 --threads 4 --timeout 180 --bind 0.0.0.0:${PORT:-10000} main:app"]
