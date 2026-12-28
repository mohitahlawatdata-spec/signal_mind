# Development server for `docker compose up`. Production needs no image:
# `npm run build` writes the whole site to out/ as plain files.
FROM node:24-slim

WORKDIR /app
RUN chown node:node /app
USER node

COPY --chown=node:node package.json package-lock.json ./
RUN npm ci

COPY --chown=node:node . .
ENV NEXT_TELEMETRY_DISABLED=1
CMD ["npm", "run", "dev"]
