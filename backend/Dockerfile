FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY frontend/ ./frontend/
WORKDIR /srv/backend
ENV FRONTEND_DIR=/srv/frontend PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && if [ \"$SEED_DEMO_DATA\" = \"true\" ]; then python -m app.seed; fi && if [ -n \"$ADMIN_EMAIL\" ]; then python -m app.bootstrap; fi && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
