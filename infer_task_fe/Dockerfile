FROM image-docker.zuoyebang.cc/base/node:20-slim

WORKDIR /app

COPY package.json ./
RUN yarn config set registry https://registry.npmmirror.com && \
    yarn install --frozen-lockfile --network-timeout 1000000

# 可以选择不同的编译命令
# RUN yarn && yarn build
COPY . .
RUN yarn build:prod
RUN npm install -g serve