# RecoverX frontend. Multi-stage: build the static Vite bundle, then serve
# it with a minimal nginx — no Node runtime needed in the final image.
FROM node:20-slim AS build
WORKDIR /app
COPY package.json ./
RUN npm install
COPY . .
# VITE_API_BASE_URL is baked in at BUILD time (Vite convention — env vars
# are inlined into the static bundle, not read at container runtime). Pass
# it via --build-arg / docker-compose build args, never as a runtime -e flag.
ARG VITE_API_BASE_URL=http://localhost:8000
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
