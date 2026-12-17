FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f
WORKDIR /check
COPY package*.json ./
RUN npm ci --no-audit --ignore-scripts --no-fund
COPY check.mjs .
USER 65534:65534
CMD ["node","/check/check.mjs"]
COPY project.mjs .
