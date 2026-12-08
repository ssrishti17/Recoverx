# RecoverX single-container image: builds the React UI, then serves UI + API
# from one FastAPI process on one origin (no CORS setup, one URL to share).
#
#     docker build -t recoverx .
#     docker run -p 8000:8000 recoverx          # then open http://localhost:8000
#
# Optional environment (never baked into the image):
#   RECOVERX_LLM_PROVIDER=openai  RECOVERX_LLM_API_KEY=...   real LLM narrative
#   RAZORPAY_KEY_ID=rzp_test_...  RAZORPAY_KEY_SECRET=...    Razorpay Test Mode links
#   RAZORPAY_WEBHOOK_SECRET=...                              signed webhook
#   RECOVERX_TRUST_PROXY=1     behind a reverse proxy, so rate limits use the real client IP
# With none of them set it runs fully offline in simulation mode.

FROM node:20-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
# Empty base URL = same origin as the API that serves this bundle.
ENV VITE_API_BASE_URL=""
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY recoverx/ ./recoverx/
COPY --from=ui /ui/dist ./static

RUN useradd --create-home appuser && mkdir /data && chown appuser /data
USER appuser

# Payment links and processed webhook events are saved here. Mount a volume on
# /data to keep them across restarts (docker-compose.yml does this).
ENV RECOVERX_DB_PATH=/data/recoverx.db
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn recoverx.api.app:app --host 0.0.0.0 --port ${PORT}"]
