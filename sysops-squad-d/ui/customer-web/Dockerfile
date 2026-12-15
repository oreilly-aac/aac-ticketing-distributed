# syntax=docker/dockerfile:1
# customer-web (React SPA behind its own nginx reverse proxy). Build context is this directory:
#   docker build -t local/customer-web:latest ui/customer-web
# The SPA is built inside the container; the host needs only Docker.

# ---- builder: Node 24 (LTS) ----------------------------------------------------------------
FROM node:24-alpine AS builder
WORKDIR /build
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY index.html vite.config.js ./
COPY public ./public
COPY src ./src
RUN npm run build

# ---- runtime: nginx (stable branch) serving the static files and proxying /svc/... -----------
FROM nginx:1.30-alpine
COPY --from=builder /build/dist /usr/share/nginx/html
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/sysops-proxy.conf /etc/nginx/sysops-proxy.conf
COPY nginx/10-sysops-dns.envsh nginx/30-sysops-config.sh /docker-entrypoint.d/
# Only SYSOPS_* variables are substituted into the template; nginx's own $variables are kept.
ENV NGINX_ENVSUBST_FILTER="^SYSOPS_" UI_THEME=dark API_BASE=/svc
EXPOSE 8080
