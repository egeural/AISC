FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f
WORKDIR /adapter
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm cache clean --force
ENV HOME=/workspace/home CODEX_HOME=/workspace/home/.codex
USER 65534:65534
RUN --network=none test "$(CODEX_HOME=/adapter ./node_modules/.bin/codex --version)" = "codex-cli 0.178.0"
COPY bridge.mjs schema.json ./
CMD ["node","/adapter/bridge.mjs"]
