# One image for both containers: Caddy + the app (server), curl with HTTP/3 (client),
# and tc/ethtool to add delay and packet loss.
FROM caddy:2 AS caddy

FROM debian:sid-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl ethtool iproute2 openssl python3-hypercorn python3-starlette \
    && rm -rf /var/lib/apt/lists/*
COPY --from=caddy /usr/bin/caddy /usr/bin/caddy

# Test certificate for the container name "server". It exists only in this local image.
RUN mkdir /certs && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
        -keyout /certs/server.key -out /certs/server.pem -days 30 \
        -subj "/CN=server" -addext "subjectAltName=DNS:server"

COPY netem/Caddyfile /etc/caddy/Caddyfile
COPY server.py /app/server.py
WORKDIR /app
