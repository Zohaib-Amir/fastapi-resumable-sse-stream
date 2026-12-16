# Web: dependencies and sources (the vitest target), then the built demo page.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./

FROM web AS web-build
RUN npm run build

# Server: dependencies and sources (the pytest target), then the app serving the page.
FROM python:3.13-slim AS server
WORKDIR /app
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server/ ./

FROM server AS app
COPY --from=web-build /web/dist ./static
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
