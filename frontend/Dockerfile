# Build stage: Vite bakes VITE_* variables into the bundle at build time
# (they cannot be changed at container-start time like a normal server env
# var), so they are passed as build args here, not as a runtime environment
# section in Compose. They must be BROWSER-reachable addresses (the
# frontend's JavaScript runs in the user's browser, outside the Docker
# network - it cannot resolve Docker service names like "backend"), so the
# defaults are the same host-published ports the rest of this project
# already uses. Override with --build-arg for a different host/port.
FROM node:22-alpine AS build
ARG VITE_BACKEND_URL=http://127.0.0.1:8081
ARG VITE_AI_SERVICE_URL=http://127.0.0.1:8000
ENV VITE_BACKEND_URL=${VITE_BACKEND_URL} \
    VITE_AI_SERVICE_URL=${VITE_AI_SERVICE_URL}
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Runtime stage: nginx serves the static production build. nginx's own
# entrypoint drops request-handling worker processes to the unprivileged
# "nginx" user by default (see /etc/nginx/nginx.conf's "user nginx;"); the
# master process needs root only to bind the port and supervise workers, so
# this is nginx's normal, already-reasonable security posture, not something
# this project weakens further.
FROM nginx:1.27-alpine
COPY --from=build /build/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
# 127.0.0.1, not "localhost": nginx.conf declares both listen 80 and
# listen [::]:80, but wget resolving "localhost" to ::1 first in some
# environments raced ahead of the IPv6 listener and reported a false
# failure - explicit 127.0.0.1 removes that ambiguity entirely.
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
    CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
