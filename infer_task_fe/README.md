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
# 安装依赖
npm ci

# 本地连接真实后端（默认）
npm run dev

# 本地开启纯前端演示模式
VITE_DEMO_MODE=true npm run dev

# 生产构建
npm run build

# Docker 部署
docker-compose up --build
```

## 演示模式

设置 `VITE_DEMO_MODE=true` 后，所有 `/api` 请求都会由浏览器内的 Mock 适配器处理，不需要启动后端。演示数据会保存在当前浏览器的 `localStorage` 中，页面右上角可随时重置。

演示模式包括：

- Ray 集群资源数据与刷新；
- 服务列表、启动服务、停止服务、查看日志；
- Job 列表、提交、队列、取消、失败日志和结果对比；
- daily stats 筛选、图表和手动触发；
- 业务方请求配置及模拟 Chat Completions 响应。

生产构建默认读取 `.env.production`，当前 `show` 分支默认开启演示模式。若要连接真实后端，可在构建环境中覆盖：

```dotenv
VITE_DEMO_MODE=false
VITE_API_BASE_URL=https://your-api.example.com
```

`VITE_API_BASE_URL` 应填写后端 API 根地址。当前 FastAPI 路由本身没有 `/api` 前缀，请填写类似 `https://api.example.com`；请求层会自动把前端使用的 `/api` 前缀移除。浏览器直接访问跨域后端时，后端还必须允许该 Vercel 域名的 CORS，并建议使用 HTTPS。

注意：所有 `VITE_` 变量都会进入浏览器产物，禁止把密钥、Token 或数据库密码放入这些变量。

## 部署到 Vercel

仓库同时包含前后端，因此在 Vercel 导入 Git 仓库后需要设置：

- Production Branch：`show`（如果只想把该分支作为演示站）；
- Root Directory：`infer_task_fe`；
- Framework Preset：`Vite`；
- Build Command：`npm run build`；
- Output Directory：`dist`；
- Install Command：保留默认值（Vercel 会根据 `package-lock.json` 使用 npm）。

演示站无需额外环境变量，`.env.production` 已默认启用 Mock。若希望在 Vercel 控制配置，可在 Project Settings → Environment Variables 中添加：

```dotenv
VITE_DEMO_MODE=true
VITE_DEMO_USER_TAG=demo-user
VITE_MOCK_DELAY=350
```

环境变量修改后需要重新部署才会生效。`vercel.json` 已包含 Vue Router history 模式所需的 SPA rewrite，因此直接刷新 `/deployment/jobs`、`/stats` 等路径不会返回 404。

也可以使用 Vercel CLI（需先安装并登录）：

```bash
# 在仓库根目录关联项目；首次关联时将 Root Directory 选择为 infer_task_fe
vercel link --repo

# 创建预览部署
vercel

# 创建生产部署
vercel --prod
```
## 页面展示

![alt text](image.png)
