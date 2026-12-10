FROM node:22-alpine@sha256:9b3daf9d7e9859e656fbee474011092d9235b866b0f845f6da7134b799d05518 AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=frontend /build/dist /srv
COPY deploy/Caddyfile /etc/caddy/Caddyfile
