FROM ghcr.io/ggml-org/llama.cpp@sha256:8ac42d1a7f3f8987a5aae1a9bc32a53ee88748e617f8e634540090caefca86dd
COPY model.gguf /model.gguf
RUN echo 'cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046  /model.gguf' | sha256sum -c -
ENV HOME=/workspace
USER 65534:65534
ENTRYPOINT ["/bin/sh","-ec","cat > /workspace/input && exec /app/llama-completion -m /model.gguf -c 4096 -t 4 -n 768 --temp 0 --no-display-prompt -no-cnv -f /workspace/input"]
CMD []
