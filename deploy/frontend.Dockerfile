# syntax=docker/dockerfile:1
# Bridge UI: Vite build served as static files. Build context: bridge/
# Order: package files + npm ci first (cached by the lock file, npm cache mount), source and build last.
FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --no-audit --no-fund --prefer-offline
COPY . .
# Same origin as the page: Caddy routes /v1, /engine-deck and /health to the ship server.
ARG VITE_SHIP_API_URL=/
ENV VITE_SHIP_API_URL=$VITE_SHIP_API_URL
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY --from=build /src/dist /usr/share/nginx/html
COPY <<'NGINX' /etc/nginx/conf.d/default.conf
server {
    listen 8080;
    server_tokens off;
    root /usr/share/nginx/html;

    # The service worker and the page must be revalidated, or an update never reaches the bridge.
    location = /sw.js         { add_header Cache-Control "no-cache"; }
    location = /index.html    { add_header Cache-Control "no-cache"; }
    location = /manifest.webmanifest { add_header Cache-Control "no-cache"; }
    location /assets/         { add_header Cache-Control "public, max-age=31536000, immutable"; }
    location /                { try_files $uri $uri/ /index.html; }
}
NGINX
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --retries=3 CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/"]
