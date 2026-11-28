# Сборка .deb для Astra Linux (bookworm / Astra 1.8)
FROM debian:bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential dpkg-dev debhelper devscripts fakeroot \
    python3 python3-pip python3-tk python3-setuptools \
    poppler-utils pandoc libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build-src

# Копируем исходники (включая модели)
COPY . .

# Устанавливаем Python-зависимости
RUN pip3 install --no-cache-dir -r requirements.txt 2>/dev/null || true

# Сборка пакета
RUN dpkg-buildpackage -us -uc -b && \
    cp /build-src/*.deb /build-src/*.changes /output/ 2>/dev/null || true

WORKDIR /output
