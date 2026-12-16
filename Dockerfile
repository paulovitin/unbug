FROM python:3.13-alpine@sha256:2dd78ad5cf13a0b68f5134dc49aa9950203a8cf4b7463431b9f3b398287c5059

WORKDIR /app

ENV HOST=0.0.0.0 \
    PORT=8787 \
    SKILLS_DIR=/app/skills \
    ASSETS_DIR=/app/assets \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY server/server.py server/locales.py server/web.py /app/server/
COPY server/static /app/server/static
COPY skills /app/skills
COPY assets /app/assets

USER 65534:65534

EXPOSE 8787

CMD ["python", "/app/server/server.py"]
