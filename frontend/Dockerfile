# Exclusive React frontend image (deploy independently of backend).
#
# Build (from frontend/ directory):
#   docker build -t llmops-frontend:latest \
#     --build-arg VITE_BACKEND_URL=https://api.your-cloud.com \
#     .
#
# Or from repo root:
#   docker build -f frontend/Dockerfile -t llmops-frontend:latest \
#     --build-arg VITE_BACKEND_URL=https://api.your-cloud.com \
#     ./frontend
#
# Run:
#   docker run --rm -p 8501:80 llmops-frontend:latest
#
# The browser calls VITE_BACKEND_URL directly (no nginx → backend hop).
# Ensure the FastAPI CORS config allows your frontend origin.

FROM node:22-alpine AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# Public API origin for the SPA (required for split-cloud deploys).
# Examples:
#   https://api.example.com
#   http://localhost:8000   (local / compose host mapping)
ARG VITE_BACKEND_URL=http://localhost:8000
ENV VITE_BACKEND_URL=$VITE_BACKEND_URL

# Optional Supabase auth (leave empty for AUTH_REQUIRED=false backends)
ARG VITE_SUPABASE_URL=
ARG VITE_SUPABASE_ANON_KEY=
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY

RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=5 \
  CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1

CMD ["nginx", "-g", "daemon off;"]
