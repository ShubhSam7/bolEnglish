# BolEnglish web app (Next.js). See docs/DEPLOY.md.
#
#   docker build -t bolenglish-frontend --build-arg BACKEND_URL=http://127.0.0.1:8000 frontend
#
# BACKEND_URL is read when the app is built (Next bakes rewrites into the build), so it is a build arg.
# Runtime secrets (DATABASE_URL, BETTER_AUTH_SECRET, BETTER_AUTH_URL, ...) come from the environment.
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG BACKEND_URL=http://127.0.0.1:8000
ENV BACKEND_URL=$BACKEND_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:20-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build /app ./
EXPOSE 3000
CMD ["npx", "next", "start", "-H", "127.0.0.1", "-p", "3000"]
