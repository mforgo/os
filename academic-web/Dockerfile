# syntax=docker/dockerfile:1
#
# Production image for academic-web (design/05, design/06 §6.3).
#
# Build context is academic-web/ itself:
#   docker build -f academic-web/Dockerfile academic-web
#
# The SPA is static; nginx serves the hashed assets and proxies /api/ to the
# internal `api` service so the browser only ever talks to one origin.

FROM node:22-alpine AS build

WORKDIR /app
ENV CI=true
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1/healthz >/dev/null || exit 1
