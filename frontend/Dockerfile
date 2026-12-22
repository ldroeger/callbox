FROM node:20-alpine AS builder
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/40-callbox-access.sh /docker-entrypoint.d/40-callbox-access.sh
COPY docker/403.html /usr/share/nginx/callbox/403.html
RUN chmod +x /docker-entrypoint.d/40-callbox-access.sh \
 && echo "# wird beim Start ersetzt" > /etc/nginx/callbox-access.conf
COPY --from=builder /app/dist /usr/share/nginx/html
EXPOSE 3000
