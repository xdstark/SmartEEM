FROM node:20-slim AS frontend-build

WORKDIR /app/src/frontend
COPY src/frontend/package.json src/frontend/package-lock.json ./
RUN npm ci
COPY src/frontend/ ./
RUN npm run build


FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SMARTEEM_HOST=0.0.0.0 \
    SMARTEEM_PORT=8000 \
    SMARTEEM_NO_BROWSER=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/backend/ ./src/backend/
COPY src/core/ ./src/core/
COPY src/run_desktop.py ./src/run_desktop.py
COPY --from=frontend-build /app/src/frontend/dist ./src/frontend_dist

EXPOSE 8000

CMD ["python", "src/run_desktop.py"]
