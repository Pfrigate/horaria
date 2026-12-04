# Contexto de build: raíz del repositorio (el backend importa horario_cpsat sin modificarlo).
#   docker build -f backend/Dockerfile -t horaria-backend ..
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/backend:/app \
    SOLVER_PATH=/app

RUN groupadd --system app && useradd --system --gid app --home /app app

WORKDIR /app/backend
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install -r requirements.txt

# Motor de optimización y sus pruebas, tal cual están en el repositorio.
COPY horario_cpsat /app/horario_cpsat
COPY tests /app/tests
COPY backend /app/backend

RUN DJANGO_SECRET_KEY=collectstatic DATABASE_URL=sqlite:////tmp/build.db \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    python manage.py collectstatic --noinput \
    && sed -i 's/\r$//' /app/backend/docker/entrypoint.sh \
    && chmod +x /app/backend/docker/entrypoint.sh \
    && chown -R app:app /app

USER app
EXPOSE 8000
ENTRYPOINT ["/app/backend/docker/entrypoint.sh"]
CMD ["api"]
