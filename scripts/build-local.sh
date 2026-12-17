#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
model=.tools/local-model
mkdir -p "$model"
if [ ! -f "$model/model.gguf" ]; then
  curl -fSL --retry 2 'https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf' -o "$model/download.part"
  echo "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046  $model/download.part" | shasum -a 256 -c -
  mv "$model/download.part" "$model/model.gguf"
fi
echo "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046  $model/model.gguf" | shasum -a 256 -c -
docker build --network=none -t aisc-local:1 -f infrastructure/docker/local/Dockerfile "$model"
docker build -t aisc-check:1 infrastructure/docker/check
docker pull python@sha256:cacea6413405af7efdaae645a67f890109dc8a3b5f138162491a2e56e87306a8
