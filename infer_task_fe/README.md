# 模型评测平台 - 前端项目说明

## 项目简介

基于 Vue3 + Vite 构建的模型评测平台前端页面项目，支持 Docker 容器化部署，包含标准化的工程结构、环境变量管理和前后端分离设计。
项目地址：https://git.zuoyebang.cc/znzt_llm/infer_task_fe

## 项目目录结构图示
```
frontend
├── public                 # 静态资源目录
└── src                    # 核心代码目录
    ├── api                # 接口请求封装
    ├── components         # 公共组件库
    ├── router             # 路由配置
    ├── stores             # 全局状态管理(Pinia)
    ├── utils              # 工具函数库
    ├── views              # 页面视图组件
    ├── App.vue            # 根组件
    ├── main.js            # 应用入口文件
├── .env.development   # 开发环境变量
├── .env.production    # 生产环境变量
├── docker-compose.yml # Docker容器编排配置
├── Dockerfile         # Docker镜像构建配置
├── index.html         # 主入口HTML
├── package.json       # 依赖与脚本管理
├── README.md          # 项目文档
└── vite.config.js     # Vite工程化配置
```
## 快速启动
```
#docker部署
docker-compose up --build
#服务启动指令
yarn dev
```
## 页面展示

![alt text](image.png)
