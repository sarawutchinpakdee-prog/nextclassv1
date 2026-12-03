# Next Class — single container: FastAPI API + built React app (Phase 5).
# docker build -t next-class .  &&  docker run -p 8000:8000 --env-file backend/.env next-class
# School server (Proxmox VM): deploy-school/ runs this image with PostgreSQL, Caddy and daily backups.
FROM node:20-slim AS web
# web and API share one origin in this image, so the browser calls /api on the same host (no CORS)
ARG VITE_API_URL=""
ENV VITE_API_URL=${VITE_API_URL}
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ENVIRONMENT=production FRONTEND_DIST=/app/web DATABASE_URL=sqlite:////data/next_class.db
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-prod.txt
COPY backend/app ./app
COPY backend/sample_data ./sample_data
COPY backend/scripts ./scripts
COPY --from=web /web/dist /app/web
# files copied from Windows/zip can arrive without read permission for other users
RUN chmod -R a+rX /app && useradd -m nextclass && mkdir -p /data && chown nextclass /data
USER nextclass
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
