# Single-container deployment for free hosts (Render, Fly, Railway, HF Spaces):
# API + built web app + in-process MCP servers + GigSim, open profile via a hosted open-model provider.
FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
RUN npm run build

FROM gigbid-python-base
COPY --from=web /web/dist apps/web/dist
COPY scripts/dev_single.sh scripts/dev_single.sh
ENV GIGBID_PROFILE=open GIGSIM_START_OFFSET_HOURS=240 PORT=8000
EXPOSE 8000
CMD ["sh", "scripts/dev_single.sh"]
