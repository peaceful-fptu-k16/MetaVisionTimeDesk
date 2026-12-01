FROM debian:trixie-slim

ENV DEBIAN_FRONTEND=noninteractive \
    WINEARCH=win64 \
    WINEPREFIX=/wine \
    WINEDEBUG=-all \
    WINEDLLOVERRIDES=winemenubuilder.exe=d

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates unzip wine64 xvfb xauth \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src

CMD ["/src/scripts/windows-build-container.sh"]

