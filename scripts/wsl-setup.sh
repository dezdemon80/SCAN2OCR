#!/usr/bin/env bash
# Installing Docker inside WSL Debian (run this once after a restart).
set -eu
sudo apt update
sudo apt install -y docker.io iptables
sudo service docker start
docker run --rm hello-world
