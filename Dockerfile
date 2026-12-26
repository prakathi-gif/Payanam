# The public website: the React pages and the Python server in one image.
FROM node:24-slim AS pages
WORKDIR /pages
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
RUN useradd --create-home payanam
COPY backend/ backend/
# Editable, because the code looks for data/ and frontend/dist beside backend/.
RUN pip install --no-cache-dir -e backend
COPY data/ data/
COPY --from=pages /pages/dist frontend/dist
RUN mkdir -p data/app data/cache && chown -R payanam data
USER payanam
ENV PUBLIC=on MODE=replay LLM_PROVIDER=rules PYTHONUNBUFFERED=1
CMD ["python", "-m", "payanam.api.main"]
