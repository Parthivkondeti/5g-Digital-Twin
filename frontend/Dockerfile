# Phase 15: frontend image. Multi-stage: build the static site with Node,
# then serve it with nginx -- the production build never ships Node or
# node_modules, only the compiled static files.

FROM node:20-slim AS build
WORKDIR /app
COPY package.json .
RUN npm install
COPY . .
# Built with an empty API base URL so the compiled app calls relative
# paths (/api/v1/...) instead of a hardcoded localhost:8000 -- nginx.conf
# below proxies those paths to the backend container. This is what lets
# the production build skip CORS entirely (same-origin requests only).
ENV VITE_API_BASE_URL=""
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80

HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=5 \
    CMD wget -q --spider http://127.0.0.1:80/ || exit 1
