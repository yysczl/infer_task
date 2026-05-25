# 项目整体讲解（开发者视角）

## 1. 项目定位

这个项目是一个大模型推理任务自动化平台，主要面向模型上线前验证、离线评测、性能压测、量化和结果沉淀场景。

从开发者视角看，它的核心不是“调用某个推理框架”，而是把大模型上线前验证中分散的人工步骤抽象成稳定的平台能力。原来的流程通常需要人工找 GPU 机器、手动拉模型、启动 worker、配置 API、执行 benchmark/evaluation、检查日志、整理结果、回收服务。这个平台把这些步骤统一成接口和 Job 流水线。

它不是直接实现大模型推理算法，而是把大模型运行和验证流程工程化、平台化：

- 通过 `FastAPI` 提供统一后端控制接口。
- 通过 `Ray` 调度分布式任务和 GPU 资源。
- 通过 `vLLM` / `FastChat` 启动模型推理服务。
- 通过 `Job/Pipeline/Node` 抽象编排评测、压测、量化和上线前流水线。
- 通过 `MySQL` 保存 Job、Service、结果和统计数据。
- 通过 Vue 前端提供可视化操作入口。

一句话概括：

> 该项目把原本依赖人工脚本执行的模型上线前验证流程，封装成可提交、可调度、可观察、可回收的平台化任务系统。

## 1.1 业务问题与量化价值

项目要解决的真实业务问题是：

- 模型上线前验证步骤多，人工操作链路长。
- GPU 资源需要人工协调，容易出现资源空占或抢占。
- 服务启动参数复杂，worker、API、proxy、环境变量和端口配置容易出错。
- benchmark/evaluation/quantization 结果分散，难以复盘和对比。
- 服务和任务失败后，需要人工登录机器查日志。
- 任务完成后如果忘记回收服务，会长期占用 GPU。

上线前验证的典型人工流程大约需要 1 小时，包括服务启动、参数配置、等待服务 ready、执行评测或压测、收集结果和清理资源。平台化后，用户只需要在前端或接口提交任务，系统自动完成调度、执行、收集和回收，单次处理时间缩短到约半小时。

可以在面试中这样表达业务收益：

> 我把模型上线前验证从人工串脚本的方式改造成自动化 Job 流水线，单次处理时间从约 1 小时缩短到约 30 分钟，同时减少了服务参数配置、资源回收和结果整理中的人工错误。

## 1.2 我在项目中的角色

这个项目几乎由我一个人完成，因此介绍时可以突出端到端能力，而不是只讲某一个模块。

可以概括为：

- 我从业务流程中抽象出 `Service`、`Task`、`Job` 三层模型。
- 我设计了 v1 版本的 `Job/Pipeline/Node` 编排体系。
- 我基于 `Ray Actor` 封装了 worker、API、proxy 和命令执行器。
- 我实现了 `ResourceManager` 和 `JobManager`，解决任务排队、资源预占和释放问题。
- 我接入了 `benchmark`、`evaluation`、`quantization`、`preproduct` 等核心任务。
- 我实现了前端服务管理、Job 提交、状态查询、日志查看、资源监控和结果可视化页面。

这类项目在面试中最能体现的是：

- 业务抽象能力。
- 后端平台架构能力。
- 分布式资源调度能力。
- 长任务生命周期治理能力。
- 前后端端到端落地能力。

## 2. 仓库结构

项目根目录主要包含两部分：

```text
infer_task/
├── infer_task/       # 后端服务
└── infer_task_fe/    # 前端页面
```

后端核心目录：

```text
infer_task/
├── actors/        # Ray Actor，负责启动 worker/API 或执行命令
├── conf/          # 环境配置
├── convertor/     # 数据转换逻辑
├── db/            # MySQL 数据库访问
├── exector/       # 执行器，包含 service/task/job 执行入口
├── global_conf/   # 默认配置和资源配置
├── jobs/          # Job 定义，v1 是当前主要编排模型
├── manager/       # JobManager、ResourceManager、周期任务等
├── mpcomm/        # 多进程状态通信结构
├── scheduler/     # Ray 调度逻辑
├── services/      # 推理服务、proxy、FastChat 等
├── tasks/         # benchmark/evaluation/quantization 等任务脚本
├── utils/         # 工具函数
└── main.py        # FastAPI 入口
```

前端核心目录：

```text
infer_task_fe/
├── src/api/          # 后端接口封装
├── src/components/   # 公共组件
├── src/router/       # 路由配置
├── src/stores/       # Pinia 状态
├── src/utils/        # 表单 schema、参数转换、请求工具
├── src/views/        # 页面
├── src/App.vue
├── src/main.js
└── vite.config.js
```

## 3. 核心概念

这三个概念是整个系统的开发主线。面试时不要把它们讲成名词解释，而要说明为什么需要这些抽象。

```mermaid
flowchart TD
  Job["Job：一次完整业务流程"] --> Pipeline["Pipeline：一条执行流水线"]
  Pipeline --> Node["Node：可调度执行单元"]
  Node --> ServiceCtx["Service Context：worker/API/proxy"]
  Node --> CmdCtx["Command Context：benchmark/evaluation/quantization"]
  Node --> ResourceCtx["Resource Context：GPU/节点/目录"]
```

### 3.1 Task

`Task` 是服务中可运行的最小任务单元，例如：

- `benchmark`
- `evaluation`
- `quantization`
- `remote_fetch_model`
- `push_model`
- `custom`

任务代码位于 `infer_task/tasks/`。

每类任务通常包含：

- `params_processor.py`：把请求参数转换成命令行参数。
- 对应 shell 脚本：真正执行 benchmark、evaluation、quantization 等逻辑。

低层接口是：

```text
POST /run_task
```

入口在 `infer_task/main.py`，实际执行逻辑在 `infer_task/exector/task_exector.py`。

开发上的关键点是：`Task` 本身不直接绑定业务页面，而是通过 `params_processor.py` 把结构化请求转换为命令行。这样任务脚本可以保持相对独立，平台只负责参数转换、资源调度、执行状态和结果回收。

这种设计的好处：

- 新增任务类型时，只需要新增目录和参数转换器。
- shell 脚本、Python 脚本和第三方工具都可以纳入平台。
- 低层 `/run_task` 可以直接调试单任务，高层 `Job` 可以复用同一套任务能力。

### 3.2 Service

`Service` 是需要长期运行的推理服务，典型包括：

- `vLLM Worker`
- OpenAI-compatible API
- API Proxy

Service 的职责是：

- 启动模型推理 worker。
- 启动 API 服务。
- 管理端口、IP、配置文件和环境变量。
- 做服务健康检查。
- 到期或手动停止后释放资源。

接口包括：

```text
POST /start_service
POST /stop_service
GET  /get_all_services
POST /get_user_services
```

相关代码：

- `infer_task/main.py`
- `infer_task/exector/service_exector.py`
- `infer_task/scheduler/service_scheduler.py`
- `infer_task/services/v1/service.py`

开发上的关键点是：`Service` 不是简单启动进程，而是要管理完整生命周期。

完整生命周期包括：

1. 参数合并：把用户参数和默认配置合并。
2. 参数校验：检查是否启动 worker/API、是否提供远端 host/port、是否缺少模型路径。
3. 资源声明：把 worker/API 所需资源转换为 Ray 资源。
4. 进程启动：通过 Ray Actor 启动底层服务。
5. 健康检查：等待 `/ready` 成功。
6. 状态写入：写入共享内存和 MySQL。
7. 超时回收：超过 `close_time` 自动停止服务。
8. 失败日志：保存 actor id 和错误日志供前端查询。

这部分体现的是长生命周期服务治理能力，而不是简单 `subprocess.Popen`。

### 3.3 Job

`Job` 是更高层的任务组，用于把服务启动、命令执行、结果收集、资源释放等流程串起来。

当前主要 Job 类型包括：

- `offline_evaluation`
- `offline_benchmark`
- `offline_multi_turn_benchmark`
- `preproduct`
- `unittest_job`

高层接口是：

```text
POST /submit_job
```

入口在 `infer_task/main.py`，调度管理在 `infer_task/manager/job_manager.py`。

开发上的关键点是：`Job` 是面向业务场景的编排层，不直接等同于一个命令。

例如：

- `offline_benchmark`：启动或连接 worker，然后执行性能压测，再收集结果。
- `offline_evaluation`：启动或连接 API，然后执行 `lm-eval` 精度评测。
- `preproduct`：串联模型拉取、量化、评估、推送、通知。

因此，`Job` 需要负责：

- 参数预处理。
- 资源需求声明。
- 构建 Pipeline。
- 处理节点依赖。
- 聚合结果。
- 发送通知。
- 持久化状态。

### 3.4 Job/Pipeline/Node

v1 Job 使用 `Job/Pipeline/Node` 作为编排抽象。

- `Job`：用户提交的一次完整任务。
- `Pipeline`：Job 内的一条执行流水线。
- `Node`：流水线中的一个执行节点。

一个 Node 可以包含：

- `worker_ctx`：是否启动 worker、worker 参数、worker 资源。
- `api_ctx`：是否启动 API、API 参数、API 资源。
- `cmds_ctx`：要执行的命令和命令资源。
- `resource_ctx`：节点级资源上下文。

相关代码：

- `infer_task/jobs/v1/base_job.py`
- `infer_task/jobs/v1/models/pipeline.py`
- `infer_task/jobs/v1/models/node.py`

我设计这层抽象时的核心考虑是：不同 Job 的执行步骤不同，但它们都可以统一表达为“节点 + 依赖 + 上下文 + 结果”。

这样带来的好处：

- 单节点任务和多节点流水线共用一套调度逻辑。
- `preproduct` 这类复杂流程可以通过节点依赖表达。
- 节点执行器 `schedule_node` 不需要关心具体 Job 类型。
- 后续新增 Job 时，只需要构建 Pipeline，不需要重写调度器。
- 资源释放和状态更新可以在 JobManager 中统一处理。

## 4. 后端请求链路

以提交 `offline_benchmark` 为例：

```mermaid
flowchart TD
  A["前端提交 Job"] --> B["FastAPI /submit_job"]
  B --> C["创建 OfflineBenchmarkJob"]
  C --> D["JobManager.pre_process"]
  D --> E["ResourceManager 预占资源"]
  E --> F["build_job 构建 Pipeline/Node"]
  F --> G["schedule_node 调度 Node"]
  G --> H["启动 vLLM Worker/API"]
  H --> I["替换 worker_ip/worker_port 占位符"]
  I --> J["CustomV2Actor 执行 benchmark 命令"]
  J --> K["ResultWriter 收集 JSON 结果"]
  K --> L["更新 Job 状态并释放资源"]
```

主要代码路径：

- `infer_task/main.py`
- `infer_task/manager/job_manager.py`
- `infer_task/jobs/v1/offline_benchmark_job.py`
- `infer_task/scheduler/node_scheduler.py`
- `infer_task/actors/customv2.py`

这里有几个实现细节是面试中可以重点讲的：

- JobManager 会先做业务层资源预占，而不是直接创建 Ray Actor。
- Node 启动服务后，会把 `{worker_ip}`、`{worker_port}`、`{api_ip}`、`{api_port}` 替换成真实地址。
- 命令执行和服务启动都被包装成 Ray Actor，底层执行方式统一。
- ResultWriter 不依赖前端，而是由后端节点执行结束后主动读取结果文件。
- 失败时会区分 service 阶段和 cmd 阶段，便于定位问题。

## 5. 主要 Job 类型

### 5.1 offline_evaluation

代码位置：

```text
infer_task/jobs/v1/offline_evaluation_job.py
```

作用：

- 启动或连接 API 服务。
- 使用 `lm-eval` 进行精度评测。
- 支持 API backend 和 vLLM backend。
- 读取评测结果 JSON 并返回到 Job 结果中。

特点：

- 任务参数支持用 `@` 做笛卡尔展开。
- 通过 `{api_ip}`、`{api_port}` 占位符把运行时服务地址注入命令。

开发重点：

- 通过 `service-params` 统一支持临时启动服务和复用远端服务。
- 通过 `tasks` 数组支持多组评测参数。
- 对包含 `@` 的参数做笛卡尔展开，自动生成多条子任务。
- 每个子任务生成独立结果文件名，避免并发结果覆盖。
- ResultWriter 读取 `result-dir` 中对应 JSON，聚合到 Job 结果。

### 5.2 offline_benchmark

代码位置：

```text
infer_task/jobs/v1/offline_benchmark_job.py
```

作用：

- 启动或连接 vLLM worker。
- 执行 benchmark 脚本。
- 收集吞吐、延迟、goodput 等性能数据。

特点：

- 可以直接压测 worker 接口。
- 支持不同输入输出长度、并发数、请求数等参数组合。
- `input-output-lens` 可以展开为多组 benchmark。

开发重点：

- benchmark 默认直连 worker，更贴近推理服务真实性能。
- 支持随机数据集和自定义数据集。
- 支持 `goodput` 参数，方便表达业务可接受性能目标。
- 支持 `input-output-lens` 参数把不同输入/输出长度组合展开为多个子任务。
- 结果以结构化 JSON 回收，后续可以进入对比页面和数据库沉淀。

### 5.3 offline_multi_turn_benchmark

代码位置：

```text
infer_task/jobs/v1/offline_multiturn_benchmark_job.py
```

作用：

- 面向多轮对话场景做压测。
- 根据平均输入长度、输出长度、轮次、客户端数量等参数生成请求配置。

特点：

- 支持对话截断。
- 支持 common prefix。
- 支持 warmup。

开发重点：

- 多轮压测不是简单重复单轮请求，而是需要构造对话状态。
- 代码会根据平均输入长度、输出长度、轮次数、客户端数生成请求配置。
- 支持截断策略，模拟线上多轮对话上下文控制。
- 支持 common prefix，用于模拟 prefix cache 相关场景。

### 5.4 preproduct

代码位置：

```text
infer_task/jobs/v1/pre_product_job.py
```

作用：

上线前自动化流水线，通常包含：

1. 模型拉取。
2. 模型量化。
3. 精度评估。
4. 模型推送。
5. 通知结果。

特点：

- 支持 `local`、`git`、`oss` 模型来源。
- 支持 `fp8`、`full`、`nvfp4` 等量化方式。
- 使用 `Placeholder` 机制把前置节点生成的路径（量化输出目录）传给后续节点。
- 对 `nvfp4` 这类任务可以强制使用特定 GPU 类型，例如 `gpu_5090`。

开发重点：

- 这是整个项目最能体现平台编排能力的 Job。
- 它不是一个单命令任务，而是完整上线前流水线。
- 它需要处理模型来源、资源目录、GPU 类型、量化输出、评估结果和推送分支。
- 量化节点的输出路径运行前不一定知道，所以需要 Placeholder。
- 对 `oss` 模型来源，还需要申请模型目录资源，避免不同任务写入冲突。
- 对特殊集群场景，可以构建第二条 Pipeline 做跨集群处理。

## 6. 前端页面

前端基于 Vue3 + Vite + Element Plus。

主要路由在：

```text
infer_task_fe/src/router/index.js
```

主要页面：

- `/resource`：Ray 集群资源监控。
- `/deployment/start`：启动服务。
- `/deployment/status`：查看服务状态。
- `/deployment/execute`：提交 Job。
- `/deployment/jobs`：查看 Job 状态、取消任务、查看日志和结果。
- `/comparison`：结果对比与保存。
- `/stats`：线上 daily stats 可视化。

接口封装在：

```text
infer_task_fe/src/api/task.js
```

Vite 代理配置在：

```text
infer_task_fe/vite.config.js
```

前端请求 `/api/*` 会被代理到后端 `http://localhost:18860`。

## 7. 配置文件

后端默认配置集中在：

```text
infer_task/global_conf/
```

常见配置：

- `default_vllm_worker.json`：vLLM worker 默认参数。
- `default_service_config.json`：服务默认参数。
- `default_benchmark.json`：benchmark 默认参数。
- `default_eval.json`：evaluation 默认参数。
- `basic_resources.json`：任务和服务的基础 Ray 资源需求。
- `repo_resources.json`：模型目录、仓库目录等资源。
- `worker_model_relation.json`：worker repo 与模型名映射。

## 8. 数据存储

MySQL 主要用于保存：

- Job/Service 状态。
- benchmark 结果。
- daily stats。
- API 业务方请求模板。

核心表在：

```text
infer_task/db/rds/mysql/sql/create.sql
```

其中 `job_service_status` 用于保存 Job、Service、Cmd 的状态。

状态持久化逻辑主要在：

```text
infer_task/db/rds/busi_db_operation.py
```

## 9. 面试时的开发者讲解顺序

面试时建议按“问题 -> 架构 -> 核心实现 -> 难点 -> 价值”的顺序讲，而不是按文件学习顺序讲。

1. 先讲业务问题  
   模型上线前验证依赖人工脚本，单次人工操作约 1 小时，存在资源占用不可控、失败难定位、结果难追踪的问题。

2. 再讲系统目标  
   把模型验证流程做成自动化平台，提交任务后自动启动服务、调度资源、执行任务、收集结果和回收资源。

3. 再讲架构分层  
   `FastAPI` 控制面、`JobManager` 编排层、`ResourceManager` 资源层、`Ray Actor` 执行层、`vLLM/FastChat` 推理层、Vue 展示层。

4. 重点讲核心抽象  
   `Service` 管服务生命周期，`Task` 管命令任务，`Job/Pipeline/Node` 管复杂流水线。

5. 讲一个完整链路  
   用 `offline_benchmark` 或 `preproduct` 作为例子，从前端提交讲到 Ray Actor 执行和 ResultWriter 收集结果。

6. 讲技术难点  
   GPU 资源调度、服务健康检查、多进程状态同步、失败日志定位、资源释放、Placeholder 参数传递。

7. 最后讲业务价值  
   单次验证从人工约 1 小时缩短到自动化约 30 分钟，且减少人工配置错误和资源遗留。

如果面试官要求看代码，可以按下面文件展开：

- `infer_task/main.py`：接口入口。
- `infer_task/manager/job_manager.py`：Job 队列和资源预占。
- `infer_task/jobs/v1/base_job.py`：Job 抽象。
- `infer_task/jobs/v1/pre_product_job.py`：复杂流水线。
- `infer_task/scheduler/node_scheduler.py`：Node 调度。
- `infer_task/actors/worker.py`：vLLM worker Actor。
- `infer_task/actors/customv2.py`：命令执行 Actor。

## 10. 开发实现主线

最重要的链路是：

```text
前端表单
  -> /submit_job
  -> JobManager
  -> BaseJob
  -> Pipeline/Node
  -> schedule_node
  -> Ray Actor
  -> vLLM/API/Cmd
  -> ResultWriter
  -> Job 状态页
```

这条链路体现了项目的核心工程价值：

- 前端负责降低使用门槛。
- `FastAPI` 负责统一控制面。
- `JobManager` 负责队列和任务生命周期。
- `ResourceManager` 负责业务资源预占。
- `Ray Actor` 负责分布式执行。
- `vLLM/FastChat` 负责推理服务。
- `ResultWriter` 负责结果回收。
- MySQL 负责状态和结果持久化。

面试中可以用这条链路说明：你做的是一个完整平台，而不是零散脚本集合。
