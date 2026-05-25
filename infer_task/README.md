# auto_infer_task服务说明

## 项目地址与结构
https://git.zuoyebang.cc/znzt_llm/infer_task/-/tree/auto_infer_task
```
infer_task
├── actors // ray调度的actor
├── conf // 默认的配置
|── convertor // 数据转换适配方法
├── exector // 执行器，控制不同的执行流
├── jobs // job类定义与实现
├── main.py // 入口
├── db // 数据库
├── scheduler // 调度器，执行actor具体调度逻辑
├── tasks // 任务配置
└── utils // 工具方法
```

## 服务概念
### task
一段时间内预期可完成的程序，服务可运行的最小单位之一。目前支持benchmark、quantization、evaluation三个。

任务都按名称存在于tasks目录下，每个目录下有对应的可运行脚本与必要的程序文件。例如，evaluation的任务，里面需要提供一个shell脚本和其他可支持的文件如python或可运行文件等。

该任务后续可以由接入者自行接入，接入后根据任务配置可自行配置任务与解析代码。

### service
需要长期运行的一段程序，可提供给任务或者其他场景进行调用。目前支持zrole_infer_api和zrole_infer_worker。

服务启动以及响应参数配置在service下，新接入需要开发。计划计入zlm对应的api和worker。支持直接使用线上的worker pod作为服务启动。

### job
任务与服务的集合，用于完成任务后，会主动完成结果获取、资源回收等工作。目前支持offline_benchmark、offline_evaluation、preproduct三个job。

job任务定义在下jobs目录下，统一实现了接口进行任务的处理工作。

### 关系
Job是同类tasks和services的集合
```mermaid
block-beta
  columns 3
  Job:3
  block:group1:1
    columns 1
    evaluation_task1
    evaluation_task2
    evaluation_task3
    ...
  end
  block:group2:2
    %% columns auto (default)
    api_service worker_service
  end
```

# 服务接口
## low-level接口
底层接口，提供给使用者进行小单位任务或者服务启动的方式，提供更灵活的数据体验
- /start_service

启动服务的接口，可以选择启动api、worker等，请求如下。其中vllm-worker中除了model-path和served-model-name必填其余可选，其他默认参数在conf/default_vllm_worker.json中。如果没有写入的参数也直接配置，启动时会默认生效

服务启动后会返回服务的id和对应的服务端口等信息，后续可直接使用。服务最长启动24h，24h后自动回收资源，避免资源长期占用
```
## 需要启动worker时
curl -v -X POST "http://127.0.0.1:18861/start_service" \
-H "Content-Type: application/json" \
-d '{
        "start-worker": true,
        "vllm-worker": {
            "host": "0.0.0.0",
            "model-path": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model/pytorch_model_fp8_full",
            "num-gpus": 1,
            "multi-token-steps": 5,
            "gpu-memory-utilization": 0.85,
            "block-size": 16,
            "max-num-seqs": 128,
            "max-model-len": 4096,
            "kv-cache-dtype": "auto",
            "distributed-executor-backend": "mp",
            "served-model-name": "zroleplay",
            "no-register": true,
            "disable-sliding-window": true,
            "use-v2-block-manager": true,
            "enable-prefix-caching": true,
            "model-env": {
                "CUDA_VISIBLE_DEVICES": "4",
                "VLLM_ATTENTION_BACKEND": "XFORMERS"
            }
        },
        "start-api": true
    }'


    ## 无需启动worker时
    curl -v -X POST "http://127.0.0.1:18861/start_service" \
-H "Content-Type: application/json" \
-d '{
        "start-worker": false,
        "worker-host": "10.134.2.54",
        "worker-port": 8099,
        "start-api": true
    }'
```
- /stop_service

停止服务接口，手动资源回收，使用start_service返回的服务id即可
```
curl -v -X POST "http://127.0.0.1:18861/stop_service" \
-H "Content-Type: application/json" \
-d '{
        "service-id": "3f0ba18e-9298-40af-b858-3df6ba6c6522"
    }'
```
- /get_all_services

方便统计当前服务的整体情况，返回所有任务的id、ip和port情况
```
curl -v -X GET "http://127.0.0.1:18861/get_all_services"
```
- /get_service

获得单个服务的情况
```
curl -v -X POST "http://127.0.0.1:18861/get_service" \
-H "Content-Type: application/json" \
-d '{
        "service-id": "3f0ba18e-9298-40af-b858-3df6ba6c6522"
    }'
```

- /run_task

运行某个单独的任务，目前使用接入了benchmark、evaluation、quantization。
```
## 运行evaluation任务
curl -v -X POST "http://127.0.0.1:18861/run_task" \
-H "Content-Type: application/json" \
-d '{
        "task-type": "evaluation",
        "service-id": "eca611c8-1322-43af-8c3f-4ff6848e6b5c",
        "envs": {},
        "resources": {},
        "model_args": {
            "model": "zroleplay",
            "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model/pytorch_model_fp8_full"
        }
    }'

## 运行benchmrak任务
curl -v -X POST "http://127.0.0.1:18861/run_task" \
-H "Content-Type: application/json" \
-d '{
        "task-type": "benchmark",
        "service-id": "eca611c8-1322-43af-8c3f-4ff6848e6b5c",
        "envs": {},
        "resources": {},
        "backend": "vllm-worker",
        "endpoint": "/worker_generate_stream",
        "dataset-name": "random",
        "dataset-path": "random",
        "model": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model/pytorch_model_fp8_full",
        "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model/pytorch_model_fp8_full"
    }'

## 运行quantization任务
curl -v -X POST "http://127.0.0.1:18861/run_task" \
-H "Content-Type: application/json" \
-d '{
        "task-type": "quantization",
        "envs": {
            "CUDA_VISIBLE_DEVICES": "4,7"
        },
        "resources": {},
        "business": "poly",
        "model-dir": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model"
    }'
```

## high-level接口

高层接口主要面向任务组的，会进行一系列任务，并根据任务启动对应的api或worker，比如，执行offline_evaluation任务，那么可以使用下面的请求。

service-params内部的内容和start_service相同；tasks下支持不同配置的不同参数，同时如果某个task需要自己配置的服务，那么也可以加入service-params，那么会单独为其启动服务来执行该任务。

```
curl -v -X POST "http://127.0.0.1:18861/submit_job" \
-H "Content-Type: application/json" \
-d '{
        "job-type": "offline_evaluation",
        "service-params": {
            "start-worker": true,
            "vllm-worker": {
                "host": "0.0.0.0",
                "model-path": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model/pytorch_model_fp8_full",
                "num-gpus": 1,
                "multi-token-steps": 5,
                "gpu-memory-utilization": 0.85,
                "block-size": 16,
                "max-num-seqs": 128,
                "max-model-len": 4096,
                "kv-cache-dtype": "auto",
                "distributed-executor-backend": "mp",
                "served-model-name": "zroleplay",
                "no-register": true,
                "disable-sliding-window": true,
                "use-v2-block-manager": true,
                "enable-prefix-caching": true,
                "model-env": {
                    "CUDA_VISIBLE_DEVICES": "4",
                    "vllm-attention-backend": "XFORMERS"
                }
            },
            "start-api": true,
            "config-file": "/home/homework/zrole_infer_api/conf/auto_infer_server.yaml"
        },
        "tasks":[
            {
                "task-params": {
                    "model_args": {
                        "model": "zroleplay",
                        "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model/pytorch_model_fp8_full/"
                    }
                }
            }
        ]
    }'
```

另外我们还有上线前的量化与eval任务，可以如下命令，zlm也支持。
```
curl -v -X POST "http://127.0.0.1:18861/submit_job" \
-H "Content-Type: application/json" \
-d '{
        "job-type": "preproduct",
        "business": "poly",
        "recipe": "kv",
        "CUDA_VISIBLE_DEVICES": "5,7",
        "model-dir": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model"
    }'
```

# 工作流
以最长链路Job的工作流为例子展示，task和service是其中一部分 TODO
```mermaid
sequenceDiagram
    actor user
    user->>WEB: /submit_job
    WEB-->>Job Module: Test
```

# 计划

目前项目有个雏形，可初步支持上线和离线工作，为提高易用性，目前计划迭代：

- [x] run_task任务改造
- [x] service服务接入zlm相关服务
- [ ] 接入图形化界面，使操作更简单
    - [x] 上线任务开发
    - [x] benchmark任务页面开发
    - [x] 启动服务接口
    - [x] evaluation任务页面开发
    - [x] 存储结果页面开发
    - [ ] 进度状态展示
    - [ ] 低功能接口页面开发
- [x] 结果写入保存
    - [x] 存储设计
    - [x] 存储逻辑
    - [x] 存储查询
- [x] GPU调度 
- [x] 模型远端获取逻辑设计
- [x] 任务进度展示与任务提交后取消
- [ ] 支持任务热插拔
- [ ] job接入接口化
- [ ] service服务接入便利化