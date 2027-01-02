FROM node:22-alpine AS build
RUN mkdir -p /usr/src/app
WORKDIR /usr/src/app
COPY package*.json yarn.lock ./
ENV NODE_ENV=production
COPY scripts/install-build-deps.mjs scripts/
ARG BOX_BUILD_MIRROR=official
RUN node scripts/install-build-deps.mjs
COPY . .
ARG VITE_BACKEND_URL=
ENV VITE_BACKEND_URL=${VITE_BACKEND_URL}
ARG VITE_PHONE_CODE_LOGIN_ENABLED=false
ENV VITE_PHONE_CODE_LOGIN_ENABLED=${VITE_PHONE_CODE_LOGIN_ENABLED}
RUN yarn build && \
    sed -i 's@<head>@<head><script src="/box-runtime-config.js"></script>@' dist/build/h5/index.html && \
    grep -q 'src="/box-runtime-config.js"' dist/build/h5/index.html && \
    node -e 'const c=require("./profiles/stations.json"); for(const [k,v] of Object.entries(c)) if (/^[a-z][a-z0-9-]{0,39}$/.test(k) && v.name?.trim()) console.log(k)' > /tmp/box-stations.list

FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY scripts/start-nginx.sh /
COPY --from=build /tmp/box-stations.list /etc/box-stations.list
RUN chmod +x /start-nginx.sh
RUN addgroup -g 10001 app && adduser -D -u 10001 -G app app && \
    sed -i -e '/^user /d' -e 's@pid[[:space:]][^;]*;@pid /tmp/nginx.pid;@' /etc/nginx/nginx.conf && \
    chown -R 10001:10001 /usr/share/nginx/html
COPY --chown=10001:10001 --from=build /usr/src/app/dist/build/h5 /usr/share/nginx/html

USER 10001:10001
EXPOSE 8080
ENTRYPOINT []

CMD ["sh", "/start-nginx.sh"]
