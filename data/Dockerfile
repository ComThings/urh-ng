# URH-NG in a container, built from this source tree with every packaged SDR backend.
#
# Build (from the repository root):
#     docker build -t urh-ng -f data/Dockerfile .
# Run with the host X server and USB SDRs:
#     xhost +local:docker
#     docker run --rm -it -e DISPLAY -v /tmp/.X11-unix:/tmp/.X11-unix \
#         -v "$HOME/urh-data:/data" --device /dev/bus/usb urh-ng
# Command line interface:
#     docker run --rm -it --device /dev/bus/usb urh-ng urh_cli --help
FROM debian:trixie-slim

ENV DEBIAN_FRONTEND=noninteractive

# Compiler + headers stay in the image: URH compiles device extensions on the fly at runtime.
# The libxcb*/libxkbcommon/libEGL libraries are what the PyQt6 wheel's xcb plugin loads.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-dev build-essential pkg-config \
        libusb-1.0-0-dev librtlsdr-dev libhackrf-dev libairspy-dev libbladerf-dev \
        liblimesuite-dev libiio-dev libuhd-dev \
        libgl1 libegl1 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 \
        libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
        libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

COPY . /tmp/urh-ng
RUN python3 -m venv /opt/urh-ng \
 && /opt/urh-ng/bin/pip install --no-cache-dir /tmp/urh-ng \
 && { /opt/urh-ng/bin/python /tmp/urh-ng/data/check_native_backends.py || true; } \
 && rm -rf /tmp/urh-ng \
 && mkdir -p -m 0700 /tmp/runtime-root /data

ENV PATH=/opt/urh-ng/bin:$PATH \
    XDG_RUNTIME_DIR=/tmp/runtime-root
WORKDIR /data
CMD ["urh-ng"]
