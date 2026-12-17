FROM node:22-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -r radar && mkdir /data && chown radar /data
COPY backend/ backend/
COPY --from=ui /ui/dist frontend/dist/
USER radar
EXPOSE 3000
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--port","3000","--no-access-log"]
