FROM node:24-bookworm-slim AS web
WORKDIR /app/studio
COPY studio/package.json studio/package-lock.json ./
RUN npm ci
COPY studio/ ./
RUN npm run build && npm prune --omit=dev

FROM python:3.13-slim-bookworm
WORKDIR /app
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY study/requirements.txt study/requirements.txt
RUN python -m venv .venv-gait \
  && grep -v "^mujoco==" study/requirements.txt > /tmp/fea-requirements.txt \
  && .venv-gait/bin/pip install --no-cache-dir --only-binary=:all: -r /tmp/fea-requirements.txt
COPY study/*.py study/
COPY out/gait-fea/source.json out/gait-fea/gait-source.npz out/gait-fea/fea-source-coarse-z9.json out/gait-fea/fea-source-fine-z9.json out/gait-fea/topology-comparison.json out/gait-fea/topology-advanced.json out/gait-fea/topology-volumetric-report.json out/gait-fea/topology-cavity-search.json out/gait-fea/topology-cavity-boundary.json out/gait-fea/solo12-gait-topology*.stl out/gait-fea/
COPY --from=web /app/studio studio/
USER 65534:65534
WORKDIR /app/studio
ENV PORT=8080
CMD ["node", "generation/staging-server.js"]
