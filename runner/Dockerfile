FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c AS build
RUN rm -f /etc/apt/sources.list.d/debian.sources && printf '%s\n' \
    'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261209T000000Z bookworm main' \
    'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/20261209T000000Z bookworm-security main' \
    > /etc/apt/sources.list
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev libseccomp-dev linux-libc-dev \
    && rm -rf /var/lib/apt/lists/*
COPY guard.c /src/guard.c
RUN gcc -O2 -Wall -Wextra -Werror /src/guard.c -lseccomp -o /guard

FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c
RUN rm -f /etc/apt/sources.list.d/debian.sources && printf '%s\n' \
    'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261209T000000Z bookworm main' \
    'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/20261209T000000Z bookworm-security main' \
    > /etc/apt/sources.list
RUN apt-get update && apt-get install -y --no-install-recommends g++ openjdk-17-jdk-headless libseccomp2 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 20000 runner-socket && useradd -u 10002 -g 20000 -M runner \
    && mkdir /work && chown 10002:20000 /work
COPY --from=build /guard /usr/local/bin/guard
COPY server.py healthcheck.py cli.py /opt/runner/
USER 10002:20000
WORKDIR /opt/runner
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "server.py"]
