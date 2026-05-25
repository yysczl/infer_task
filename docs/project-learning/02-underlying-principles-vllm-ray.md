# 底层原理：vLLM、Ray 与任务调度

## 1. 项目的底层技术角色

这个项目底层主要依赖几类技术：

- `vLLM`：真正负责大模型高吞吐推理。
- `FastChat`：提供 worker/API/server 等推理服务框架，本项目内嵌并改造了 FastChat。
- `Ray`：负责分布式 Actor 执行、GPU 调度和自定义资源调度。
- `FastAPI`：提供平台控制面接口。
- `MySQL`：保存 Job、Service、结果和统计数据。
- `Vue`：提供前端可视化操作入口。

可以把系统理解成：

```mermaid
flowchart LR
  User["用户 / 前端"] --> FastAPI["FastAPI 控制面"]
  FastAPI --> Job["Job 编排层"]
  Job --> ResourceManager["ResourceManager 业务资源预占"]
  Job --> Ray["Ray 调度层"]
  Ray --> Worker["vLLM Worker"]
  Ray --> API["OpenAI API / Proxy"]
  Ray --> Cmd["Benchmark / Evaluation / Quantization"]
  Worker --> GPU["GPU 推理"]
  Cmd --> Result["结果文件 / MySQL"]
```

从开发者视角看，这些技术并不是并列堆叠，而是分工明确：

- `FastAPI` 是控制面，负责把用户操作变成服务或 Job 请求。
- `JobManager` 是任务状态机和队列调度器，决定任务什么时候能运行。
- `ResourceManager` 是业务资源协调层，负责先占住 GPU、目录等资源。
- `Ray` 是实际执行层，负责把 Actor 调度到满足资源标签的节点。
- `vLLM/FastChat` 是推理服务层，负责模型 serving。
- `CustomV2Actor` 是命令执行层，把 benchmark、evaluation、quantization 等脚本纳入统一调度。

这个项目的开发难点在于把这些层之间的边界切清楚：控制面不直接操作 GPU，Job 不直接启动进程，Ray Actor 不理解业务 Job，ResultWriter 不依赖前端页面。这样系统才可以扩展任务类型，也方便排查问题。

## 2. vLLM 的作用

`vLLM` 是大模型推理引擎，解决的是大模型 serving 场景中的吞吐和显存利用问题。

在本项目中，`vLLM` 主要承担：

- 加载模型权重。
- 管理 GPU 显存。
- 接收文本生成请求。
- 执行 prefill 和 decode。
- 输出流式或非流式生成结果。
- 作为 worker 被 benchmark/evaluation/API 调用。

项目代码并不重点修改 vLLM 内核，而是把 vLLM worker 纳入平台的自动化体系：

- 自动生成启动参数。
- 通过 Ray 调度到指定 GPU 节点。
- 做健康检查。
- 暴露 worker 或 API 地址。
- 支持压测、评测、量化后验证。
- 任务结束后自动回收。

相关代码：

```text
infer_task/actors/worker.py
infer_task/services/nlp_infer_worker/start.sh
infer_task/global_conf/default_vllm_worker.json
```

我在项目中对 vLLM 做的不是算法级改造，而是工程化封装：

- 把 vLLM worker 启动参数标准化。
- 把 `model-path`、`served-model-name`、`num-gpus`、`max-model-len` 等参数暴露给平台。
- 把 vLLM worker 作为 Ray Actor 启动，而不是用户手动登录机器启动。
- 把 worker 的 IP、port、pod id、actor id 写入服务状态。
- 用 `/ready` 作为健康检查入口。
- 把 worker 失败日志接入平台日志查询。
- 在任务结束或服务超时后自动停止 worker 并释放资源。

面试时可以强调：我不是简单“用了 vLLM”，而是把 vLLM 纳入了一套可调度、可观测、可回收的服务治理体系。

## 3. vLLM 的关键原理

### 3.1 KV Cache

Transformer 解码时，每生成一个 token 都会依赖之前 token 的 Key/Value。

如果每一步都重新计算完整上下文，成本会很高。KV Cache 的作用是缓存历史 token 的 Key/Value，后续 decode 时直接复用。

KV Cache 的好处：

- 降低重复计算。
- 提高 decode 速度。
- 支持长上下文和多轮生成。

问题是：

- KV Cache 会占用大量显存。
- 不同请求长度不同，容易造成显存碎片。
- 并发请求多时，缓存管理会成为瓶颈。

### 3.2 PagedAttention

PagedAttention 是 vLLM 的核心能力之一。

它的思想类似操作系统分页内存：

- 不把 KV Cache 存成一整块连续显存。
- 把 KV Cache 切成多个 block。
- 请求按需分配 block。
- 不同请求可以更灵活地复用和释放显存块。

带来的价值：

- 降低显存碎片。
- 提高可并发请求数。
- 提高 GPU 显存利用率。
- 更适合多用户、多长度请求混合的 serving 场景。

### 3.3 Continuous Batching

传统 batching 是收集一批请求，一起执行，等整批结束后再处理下一批。

大模型生成请求长度差异很大，如果按传统 batch：

- 短请求会等待长请求。
- GPU 会出现空转。
- 延迟和吞吐都不理想。

Continuous Batching 的做法是：

- 每个 decode step 动态调度请求。
- 已完成的请求及时退出。
- 新请求可以加入正在运行的 batch。
- GPU 尽量持续满载。

这也是 vLLM 适合在线推理服务的原因之一。

### 3.4 Tensor Parallel

当模型过大，单张 GPU 放不下或性能不足时，需要多卡并行。

Tensor Parallel 会把模型中的大矩阵计算切分到多张 GPU 上。

项目里相关参数包括：

- `num-gpus`
- `tensor_parallel_size`
- `max-model-len`
- `gpu-memory-utilization`

在 `preproduct` 的 evaluation 中，也会根据 GPU 数量拼接 vLLM evaluation 参数。

## 4. Ray 的作用

`Ray` 是项目的分布式执行和资源调度层。

项目需要解决的问题包括：

- 任务应该跑在哪台机器。
- 任务需要几张 GPU。
- 任务需要哪种 GPU，例如 `gpu_4090`、`gpu_A100`、`gpu_5090`。
- 任务需要哪个集群，例如 `ks`、`ali`、`online`。
- 任务需要哪个环境，例如 `vllm-0141`。
- API 服务是否需要网络可访问节点。
- 服务启动失败后如何定位和回收。

这些问题适合用 Ray Actor 和自定义资源解决。

在项目里，Ray 承担的是执行层，而不是完整业务调度层。也就是说：

- Ray 负责“这个 Actor 能不能放到某台机器上执行”。
- JobManager 负责“这个业务任务什么时候应该开始执行”。
- ResourceManager 负责“这个 Job 是否已经预占到足够业务资源”。

这三层如果混在一起，代码会很难维护。比如直接依赖 Ray 创建 Actor 来判断资源是否够，会导致任务在执行中途失败，用户体验和资源一致性都不好。因此我在 Ray 之上额外做了业务资源预占和队列调度。

## 5. Ray Actor 在项目中的封装

项目中主要有四类 Ray Actor。

我把不同执行目标统一封装成 Actor，是为了让服务启动和命令执行都走同一套分布式资源模型：

```text
InferWorkerActor  -> 长生命周期 vLLM worker
InferAPIActor     -> 长生命周期 API server
APIProxyActor     -> 长生命周期 proxy server
CustomV2Actor     -> 短生命周期命令任务
```

这种设计的好处是：

- 统一使用 Ray 自定义资源。
- 统一获取 actor id、node ip、pod id。
- 统一做日志定位。
- 统一做资源持有和释放。
- JobManager 不需要关心底层是服务还是命令，只需要调度 Node。

### 5.1 InferWorkerActor

代码位置：

```text
infer_task/actors/worker.py
```

职责：

- 启动 vLLM worker。
- 分配可用端口。
- 注入环境变量。
- 处理自定义 worker 路径。
- 设置 `CUDA_VISIBLE_DEVICES`。
- 停止 worker 进程并释放资源。

实现细节：

- 启动前通过 `find_available_port` 选择可用端口。
- 如果传入 `worker-path`，会切换到自定义 worker 环境。
- 如果传入 `PYTHONPATH`，可以替换 FastChat 启动路径。
- 如果传入 `DOCKERFILE_PATH`，会解析 Dockerfile 环境变量并转成启动参数。
- 根据 `max-model-len` 写入 `MODEL_MAX_LEN` 环境变量。
- 通过进程组启动 worker，停止时 kill 整个进程组，避免子进程残留。

### 5.2 InferAPIActor

代码位置：

```text
infer_task/actors/api.py
```

职责：

- 启动 OpenAI-compatible API。
- 读取并修改 API 配置文件。
- 把 worker 地址写入 API 配置。
- 提供 `/ready` 健康检查。
- 停止 API 进程并删除临时配置。

实现细节：

- 从默认 `auto_infer_server.yaml` 读取配置。
- 把 worker 地址动态写入 API 配置。
- 为每个 API 实例生成临时配置文件。
- 支持通过 `PYTHONPATH` 切换 API server 启动文件。
- 停止时删除临时配置并 kill API 进程组。

### 5.3 APIProxyActor

代码位置：

```text
infer_task/actors/api_proxy.py
```

职责：

- 启动业务 API proxy。
- 用于在 API 层做业务请求格式转换或代理。

### 5.4 CustomV2Actor

代码位置：

```text
infer_task/actors/customv2.py
```

职责：

- 执行 shell 命令。
- 跑 benchmark、evaluation、quantization、push_model 等任务。
- 持有和释放 placement group。
- 调用 ResultWriter 生成结果。

实现细节：

- 接收命令数组，例如 `["bash", "tasks/benchmark/benchmark.sh", "..."]`。
- 执行前调用 `hold_resources` 持有 GPU placement group。
- 每条命令执行失败都会立即返回失败状态。
- 命令全部执行成功后调用 `result_writer.generate_result()` 收集结构化结果。
- 执行结束后释放 placement group。

## 6. Ray 自定义资源

Ray 节点启动时可以注册自定义资源。

项目通过：

```text
infer_task/ray_start_online_worker.sh
```

注册类似资源：

```text
gpu_4090
gpu_5090
gpu_A100
ks
ali
online
base
net-accessible
vllm-0141
quantization_llmcompressor
quantization_autofp8
gpu_device_{ip}_{cuda_id}
pod_id_{uuid}
```

创建 Actor 时可以指定：

```python
InferWorkerActor.options(
    num_gpus=1,
    resources={
        "ks": 1,
        "gpu_4090": 1,
        "base": 1
    }
)
```

Ray 会把 Actor 调度到满足这些资源标签的节点。

这个项目中自定义资源大致分为几类：

| 类型 | 示例 | 作用 |
| --- | --- | --- |
| GPU 类型 | `gpu_4090`、`gpu_5090` | 控制任务使用哪类显卡 |
| 集群/机房 | `ks`、`ali`、`online` | 控制任务调度到哪个集群 |
| 能力标签 | `base`、`net-accessible` | 控制节点是否具备基础执行或网络访问能力 |
| 版本标签 | `vllm-0141` | 控制任务使用哪个推理框架环境 |
| 量化环境 | `quantization_llmcompressor` | 控制量化任务调度到有对应环境的节点 |
| 具体 GPU | `gpu_device_{ip}_{cuda_id}` | 控制具体物理 GPU 的占用 |

这套标签体系让平台可以表达比较复杂的调度约束。例如：

- `offline_benchmark` 需要网络可访问节点执行压测。
- `evaluation` 的 vLLM backend 需要指定 vLLM 版本环境。
- `preproduct` 的 `nvfp4` 量化需要强制使用 `gpu_5090`。
- 启动 API 服务需要 `net-accessible`，否则外部请求可能访问不到。

## 7. 为什么还需要 ResourceManager

Ray 可以做 Actor 级调度，但项目还实现了业务层 `ResourceManager`。

原因是 Ray 不能完整解决下面这些业务问题：

- Job 提交时就判断整体资源是否足够。
- 多用户任务并发时按队列顺序分配资源。
- 一个 Job 可能需要先整体预占 GPU，再构建后续节点。
- `preproduct` 可能需要模型目录、repo 目录等非 Ray 原生资源。
- 资源不足时需要等待，而不是直接创建 Actor 失败。
- 任务执行完要把业务资源归还给等待队列。

所以项目采用两层资源模型：

```text
ResourceManager：业务资源预占、排队、释放
Ray resources：Actor 实际调度到具体节点
```

相关代码：

```text
infer_task/manager/resource_manager.py
infer_task/manager/job_manager.py
```

`ResourceManager` 的核心能力是维护嵌套资源池：

```text
gpu:
  local:
    ks:
      gpu_4090:
        10.x.x.x: 8
repo_dirs:
  model:
    ks:
      repo_name:
        - /path/to/dir1
        - /path/to/dir2
```

Job 提交后，会先声明资源需求，例如：

```text
("gpu", ["local", "ks"], 2)
```

含义是：从 `gpu` 资源池中，在 `local/ks` 范围下申请 2 个 GPU。

如果资源不足：

- 队列中还有运行任务，则当前 Job 等待。
- 如果没有运行任务仍然资源不足，说明请求本身超出资源池能力，直接失败。

这个设计避免了“任务已经启动一半才发现资源不够”的问题。

## 8. GPU 使用与 placement group

`BaseActor` 中有 GPU 持有逻辑：

```text
infer_task/actors/base.py
```

核心思想：

1. 从环境变量或 Ray 上下文读取可见 GPU。
2. 查询 GPU 空闲度。
3. 过滤掉空闲度不足的卡。
4. 根据 `num_gpus` 选择具体 GPU。
5. 创建 placement group 占住对应 `gpu_device_{ip}_{cuda}` 资源。
6. 设置 `CUDA_VISIBLE_DEVICES`。
7. 任务结束后释放 placement group。

这样可以避免多个任务错误地抢同一张物理 GPU。

这里有一个重要设计点：Ray 的 `num_gpus` 只表达 GPU 数量，不一定能表达“具体哪张卡”。项目额外注册 `gpu_device_{ip}_{cuda_id}` 资源，再配合 placement group，目的是把 GPU 从“数量”细化到“具体物理卡”。

这样可以解决两个问题：

- 用户指定 `CUDA_VISIBLE_DEVICES` 时，平台能尽量尊重用户指定。
- 多个 Actor 在同一节点上运行时，不会同时认为自己拿到了同一张空闲卡。

## 9. Service 启动链路

以启动 worker + API 为例：

```mermaid
sequenceDiagram
  participant FE as 前端
  participant API as FastAPI
  participant SE as ServiceExecutor
  participant SS as ServiceScheduler
  participant Ray as Ray
  participant W as InferWorkerActor
  participant A as InferAPIActor

  FE->>API: POST /start_service
  API->>SE: start_service_backend
  SE->>SE: prepare_service_params
  SE->>SS: 子进程 start_infer_api_and_worker
  SS->>Ray: 创建 InferWorkerActor
  Ray->>W: start worker
  SS->>W: 等待 /ready
  SS->>Ray: 创建 InferAPIActor
  Ray->>A: start api
  SS->>A: 等待 /ready
  SS->>SE: 写入 worker_ip/api_ip/port
  SE->>API: 返回 service_id 和服务信息
```

核心代码：

```text
infer_task/main.py
infer_task/exector/service_exector.py
infer_task/scheduler/service_scheduler.py
infer_task/actors/worker.py
infer_task/actors/api.py
```

Service 启动中最容易出问题的是状态同步和失败回收，因此实现上做了几类保护：

- Actor 创建后先检查 Ray actor 是否存活。
- worker 最长等待约 600 秒 ready，因为模型加载时间较长。
- API 最长等待约 60 秒 ready，因为 API 本身启动较快。
- 如果启动超时，会抓取 actor 错误日志。
- 如果 service 被手动停止，会把共享状态置为 `FORCE_STOPPING`。
- service scheduler 循环检测到停止或超时后，统一停止 worker/API 并更新状态。

面试时可以说：这个模块真正处理的是服务生命周期治理，而不是只执行一条启动命令。

## 10. Job 执行链路

以 `offline_benchmark` 为例：

```mermaid
sequenceDiagram
  participant FE as 前端
  participant API as FastAPI
  participant JM as JobManager
  participant Job as OfflineBenchmarkJob
  participant NS as NodeScheduler
  participant Ray as Ray
  participant Cmd as CustomV2Actor

  FE->>API: POST /submit_job
  API->>Job: 创建 Job
  API->>JM: submit_job_to_queue
  JM->>Job: pre_process
  JM->>JM: acquire_resources_batch
  JM->>Job: build_job
  Job->>Job: 构建 Pipeline/Node
  JM->>NS: schedule_node
  NS->>Ray: 启动 worker/api actor
  NS->>NS: 替换 {worker_ip}/{worker_port}
  NS->>Ray: 启动 CustomV2Actor
  Ray->>Cmd: 执行 benchmark.sh
  Cmd->>Job: ResultWriter 生成结果
  JM->>JM: 释放资源并更新状态
```

核心代码：

```text
infer_task/manager/job_manager.py
infer_task/jobs/v1/offline_benchmark_job.py
infer_task/scheduler/node_scheduler.py
infer_task/actors/customv2.py
```

Job 执行中最关键的是状态机。一个 v1 Job 大致有这些状态：

```text
INIT -> PENDING -> RUNNING -> FINISHED
                         \-> FAILED
                         \-> CANCELED
```

执行过程中 JobManager 做几件事：

1. 调用 `pre_process()` 做参数校验和资源声明。
2. 放入等待队列并标记 `PENDING`。
3. 资源足够后出队并标记运行。
4. 调用 `build_job()` 构建 Pipeline/Node。
5. 找出所有 runnable Node 并提交给 AsyncProcessManager。
6. Node 完成后更新 Pipeline 和 Job 状态。
7. 释放节点资源。
8. 所有 Pipeline 成功后执行 `post_process_job()`。
9. 保存结果、发送通知、释放 Job 预占资源。

这个链路是面试时最值得讲的，因为它体现了你把业务流程抽象成状态机和调度器的能力。

## 11. API 服务和 Worker 服务的关系

Worker 是模型推理后端，API 是对外协议层。

```mermaid
sequenceDiagram
  participant Client as Client / Eval Tool
  participant API as Infer API
  participant Worker as vLLM Worker
  participant GPU as GPU

  Client->>API: OpenAI-style request
  API->>Worker: internal generate request
  Worker->>GPU: prefill + decode
  GPU-->>Worker: tokens
  Worker-->>API: generated text / stream
  API-->>Client: OpenAI-compatible response
```

这种分层带来的好处：

- benchmark 可以直接压测 worker。
- evaluation 可以走 OpenAI-compatible API。
- proxy 可以适配业务请求格式。
- worker 和 API 可以分别启动、停止和排查日志。

## 12. preproduct 的底层编排

`preproduct` 是项目中最能体现编排能力的 Job。

它可能包含以下节点：

```text
p0_model_node  -> 拉取模型
p0_quant_node  -> 量化模型
p0_eval_node   -> 评估 base 模型和量化模型
p0_push_node   -> 推送模型
p1_model_node  -> 特殊场景下跨集群二次处理
p1_push_node   -> 特殊场景下再次推送
```

它的难点在于：

- 模型来源可能是 local、git、oss。
- 量化输出路径运行前不一定知道。
- 评估节点依赖量化节点输出。
- 推送节点依赖评估和量化结果。
- 不同量化方式需要不同资源。
- `nvfp4` 需要指定 GPU 类型。

项目通过：

- Pipeline/Node 表达节点依赖。
- Placeholder 传递运行时输出。
- ResourceManager 预占 GPU 和模型目录。
- Ray Actor 执行具体命令。

相关代码：

```text
infer_task/jobs/v1/pre_product_job.py
infer_task/jobs/v1/models/placeholder.py
```

`preproduct` 中有几个典型开发难点：

1. 模型来源差异  
   `local` 模型不需要拉取，`git` 模型需要 clone 或切分支，`oss` 模型需要下载并放入分配到的模型目录。

2. 量化输出不确定  
   `full`、`fp8`、`nvfp4` 的输出路径和配置不同，后续 evaluation 和 push 需要依赖运行结果。

3. 资源目录冲突  
   多个 Job 同时处理模型时，不能写入同一目录，所以需要 ResourceManager 申请 `repo_dirs`。

4. 跨集群处理  
   某些场景需要在一个集群下载或量化，在另一个集群推送或处理，因此 Pipeline 需要支持依赖和资源替换。

5. 结果可读性  
   evaluation 结果会整理为 Markdown，便于上线前人工确认。

这些都不是简单脚本能稳定解决的问题，所以需要平台化编排。

## 13. 系统设计中的关键取舍

### 13.1 为什么不是简单脚本

简单脚本很难解决：

- 多用户并发提交。
- GPU 资源抢占。
- 长任务状态查询。
- 服务健康检查。
- 失败日志查看。
- 任务结果沉淀。
- 服务超时回收。

平台化后，用户只需要提交任务，系统负责调度、执行和回收。

### 13.2 为什么使用 Ray

Ray 的优势：

- 支持分布式 Actor。
- 原生支持 GPU。
- 支持自定义资源标签。
- 适合长时间运行的服务和任务。
- 可以把 worker、API、cmd 都统一成 Actor 执行模型。

### 13.3 为什么使用 vLLM

vLLM 的优势：

- 高吞吐。
- 显存利用率高。
- 支持 continuous batching。
- 支持多 GPU tensor parallel。
- 有 serving 生态和 OpenAI-compatible 接口。

### 13.4 为什么保留 FastChat

项目内嵌 FastChat，主要用于：

- 复用 worker/API 服务框架。
- 接入已有模型服务协议。
- 扩展自定义 API、worker、prompt builder、reasoning parser。

### 13.5 为什么同时支持低层 Task 和高层 Job

低层 Task 适合调试或临时执行单个命令，高层 Job 适合稳定业务流程。

这种分层有两个好处：

- 开发新任务时，可以先通过 `/run_task` 调试参数转换和脚本执行。
- 流程稳定后，再封装成 Job，纳入资源预占、状态查询、结果收集和通知体系。

### 13.6 为什么要做前端

纯接口虽然能满足工程自动化，但模型验证场景里很多用户并不想直接拼 JSON。前端页面解决了：

- 用户自助启动服务。
- 可视化配置 worker/API。
- 查看 Job 状态和日志。
- 查看 Ray 资源。
- 对比 benchmark/evaluation 结果。

这让平台从“开发者工具”变成“业务可用系统”。

## 14. 一句话总结

这个项目的底层原理可以概括为：

> 用 `FastAPI` 做控制面，用 `ResourceManager` 做业务资源预占，用 `Ray Actor` 做分布式执行，用 `vLLM/FastChat` 做推理服务，用 `Job/Pipeline/Node` 把服务启动、任务执行、结果收集和资源回收编排成自动化流水线。

## 15. 面试中可以强调的底层能力

可以重点强调四件事：

1. 我理解 `vLLM` 的 serving 原理，但项目价值主要在工程化封装和服务治理。
2. 我使用 `Ray` 做分布式执行，但没有把业务调度完全交给 Ray，而是在上层设计了 `ResourceManager` 和 `JobManager`。
3. 我把 worker、API、proxy、cmd 都封装为 `Ray Actor`，统一了执行模型。
4. 我把模型上线前验证从约 1 小时的人工流程压缩到约 30 分钟自动化流程，这说明平台设计确实解决了业务效率问题。
