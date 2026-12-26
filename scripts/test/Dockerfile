# What `run.py linux` builds and plays in. Holds tools only; the code and the ROMs are copied to a volume on this computer.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq software-properties-common && add-apt-repository -y ppa:ubuntu-toolchain-r/test && \
 apt-get install -y -qq gcc-15 g++-15 cmake ninja-build binutils python3 python3-venv git ca-certificates pkg-config \
 libsdl2-dev zlib1g-dev libgl-dev libgl1-mesa-dri libegl1 xvfb && rm -rf /var/lib/apt/lists/*
ENV CC=gcc-15 CXX=g++-15
RUN ln -sf gcc-15 /usr/bin/gcc && ln -sf g++-15 /usr/bin/g++
CMD ["sleep", "infinity"]
