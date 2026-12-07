# Build the .deb for Astra Linux SE (bookworm base == Astra 1.8).
#
# models/ and vendor/ must be fetched on the HOST before docker build —
# they are gitignored and not in the repository:
#   python3 scripts/fetch-models.py
#   python3 scripts/fetch-wheels.py && python3 scripts/vendor-wheels.py
FROM debian:bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential dpkg-dev debhelper devscripts fakeroot \
    python3 python3-tk python3-setuptools \
    poppler-utils pandoc libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build-src

COPY . .

# No pip install step here: the .deb embeds vendor/ (the unpacked wheels),
# so the build itself needs no third-party Python packages.

# dpkg-buildpackage writes its artifacts into the PARENT of the source tree
# (/), so copy them from there. No `|| true`: a failed build must fail the
# image build instead of silently producing an image without the package.
RUN dpkg-buildpackage -us -uc -b
RUN mkdir -p /output && cp /*.deb /*.changes /output/

WORKDIR /output
