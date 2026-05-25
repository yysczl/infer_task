export const rawData = {
    "-1": {
        "service-1_task0_subtask0": {
            "task-params": {
                "host": "127.0.0.1",
                "backend": "vllm-worker",
                "endpoint": "/worker_generate_stream",
                "dataset-name": "random",
                "dataset-path": "random",
                "model": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "max-concurrency": "8",
                "num-prompts": "100",
                "random-input-len": "2000",
                "random-output-len": "45",
                "goodput": "ttft:2500 tpot:50",
                "ignore-eos": true,
                "save-result": true,
                "result-dir": "/nfs-znzt-sfgc-alibj/huke/auto_infer_task/results/benchmark_result"
            },
            "service-params": {
                "start-worker": true,
                "vllm-worker": {
                    "model-env": {
                        "CUDA_VISIBLE_DEVICES": "4",
                        "VLLM_ATTENTION_BACKEND": "XFORMERS",
                        "VLLM_ENGINE_ITERATION_TIMEOUT_S": 90
                    },
                    "host": "0.0.0.0",
                    "num-gpus": 1,
                    "multi-token-steps": 5,
                    "gpu-memory-utilization": 0.85,
                    "block-size": 16,
                    "max-num-seqs": 128,
                    "max-model-len": 4096,
                    "kv-cache-dtype": "fp8",
                    "distributed-executor-backend": "mp",
                    "no-register": true,
                    "disable-sliding-window": true,
                    "use-v2-block-manager": true,
                    "enable-prefix-caching": true,
                    "model-path": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                    "served-model-name": "zzz"
                },
                "start-api": false,
                "worker-resources": {
                    "vllm-065": 1,
                    "4090": 1
                }
            },
            "result": {
                "batch": 8,
                "input avg": "2000.0",
                "output avg": "45.0",
                "duration avg(ms)": "1664.1",
                "duration p99(ms)": "1939.1",
                "TTFT avg(ms)": "660.17",
                "TTFT p99(ms)": "1239.61",
                "TPOT avg(ms,tok/s)": "22.82, 43.8",
                "TPOT p99(ms,tok/s)": "33.92, 29.5",
                "rps": "4.7",
                "rps-goodput": "4.7",
                "output throughput(tok/s)": "210.73",
                "total throughput(tok/s)": "9576.59"
            }
        },
        "service-1_task0_subtask1": {
            "task-params": {
                "host": "127.0.0.1",
                "backend": "vllm-worker",
                "endpoint": "/worker_generate_stream",
                "dataset-name": "random",
                "dataset-path": "random",
                "model": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "max-concurrency": "24",
                "num-prompts": "100",
                "random-input-len": "2000",
                "random-output-len": "45",
                "goodput": "ttft:2500 tpot:50",
                "ignore-eos": true,
                "save-result": true,
                "result-dir": "/nfs-znzt-sfgc-alibj/huke/auto_infer_task/results/benchmark_result"
            },
            "service-params": {
                "start-worker": true,
                "vllm-worker": {
                    "model-env": {
                        "CUDA_VISIBLE_DEVICES": "4",
                        "VLLM_ATTENTION_BACKEND": "XFORMERS",
                        "VLLM_ENGINE_ITERATION_TIMEOUT_S": 90
                    },
                    "host": "0.0.0.0",
                    "num-gpus": 1,
                    "multi-token-steps": 5,
                    "gpu-memory-utilization": 0.85,
                    "block-size": 16,
                    "max-num-seqs": 128,
                    "max-model-len": 4096,
                    "kv-cache-dtype": "fp8",
                    "distributed-executor-backend": "mp",
                    "no-register": true,
                    "disable-sliding-window": true,
                    "use-v2-block-manager": true,
                    "enable-prefix-caching": true,
                    "model-path": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                    "served-model-name": "zzz"
                },
                "start-api": false,
                "worker-resources": {
                    "vllm-065": 1,
                    "4090": 1
                }
            },
            "result": {
                "batch": 24,
                "input avg": "2000.0",
                "output avg": "45.0",
                "duration avg(ms)": "3155.6",
                "duration p99(ms)": "3304.1",
                "TTFT avg(ms)": "1304.33",
                "TTFT p99(ms)": "2467.65",
                "TPOT avg(ms,tok/s)": "42.08, 23.8",
                "TPOT p99(ms,tok/s)": "67.61, 14.8",
                "rps": "7.1",
                "rps-goodput": "4.7",
                "output throughput(tok/s)": "320.52",
                "total throughput(tok/s)": "14566.01"
            }
        }
    },

    "0": {
        "service0_task0_subtask0": {
            "task-params": {
                "host": "127.0.0.1",
                "backend": "vllm-worker",
                "endpoint": "/worker_generate_stream",
                "dataset-name": "random",
                "dataset-path": "random",
                "model": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "max-concurrency": "8",
                "num-prompts": "100",
                "random-input-len": "2000",
                "random-output-len": "45",
                "goodput": "ttft:2500 tpot:50",
                "ignore-eos": true,
                "save-result": true,
                "result-dir": "/nfs-znzt-sfgc-alibj/huke/auto_infer_task/results/benchmark_result"
            },
            "service-params": {
                "start-worker": true,
                "vllm-worker": {
                    "model-env": {
                        "CUDA_VISIBLE_DEVICES": "4",
                        "VLLM_ATTENTION_BACKEND": "XFORMERS",
                        "VLLM_ENGINE_ITERATION_TIMEOUT_S": 90
                    },
                    "host": "0.0.0.0",
                    "num-gpus": 1,
                    "multi-token-steps": 5,
                    "gpu-memory-utilization": 0.85,
                    "block-size": 16,
                    "max-num-seqs": 128,
                    "max-model-len": 4096,
                    "kv-cache-dtype": "fp8",
                    "distributed-executor-backend": "mp",
                    "no-register": true,
                    "disable-sliding-window": true,
                    "use-v2-block-manager": true,
                    "enable-prefix-caching": true,
                    "model-path": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                    "served-model-name": "xxx"
                },
                "start-api": false,
                "worker-resources": {
                    "vllm-084": 1,
                    "A100": 1
                }
            },
            "result": {
                "batch": 8,
                "input avg": "2000.0",
                "output avg": "45.0",
                "duration avg(ms)": "1664.1",
                "duration p99(ms)": "1939.1",
                "TTFT avg(ms)": "660.17",
                "TTFT p99(ms)": "1239.61",
                "TPOT avg(ms,tok/s)": "22.82, 43.8",
                "TPOT p99(ms,tok/s)": "33.92, 29.5",
                "rps": "4.7",
                "rps-goodput": "4.7",
                "output throughput(tok/s)": "210.73",
                "total throughput(tok/s)": "9576.59"
            }
        },
        "service0_task0_subtask1": {
            "task-params": {
                "host": "127.0.0.1",
                "backend": "vllm-worker",
                "endpoint": "/worker_generate_stream",
                "dataset-name": "random",
                "dataset-path": "random",
                "model": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "tokenizer": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                "max-concurrency": "24",
                "num-prompts": "100",
                "random-input-len": "2000",
                "random-output-len": "45",
                "goodput": "ttft:2500 tpot:50",
                "ignore-eos": true,
                "save-result": true,
                "result-dir": "/nfs-znzt-sfgc-alibj/huke/auto_infer_task/results/benchmark_result"
            },
            "service-params": {
                "start-worker": true,
                "vllm-worker": {
                    "model-env": {
                        "CUDA_VISIBLE_DEVICES": "4",
                        "VLLM_ATTENTION_BACKEND": "XFORMERS",
                        "VLLM_ENGINE_ITERATION_TIMEOUT_S": 90
                    },
                    "host": "0.0.0.0",
                    "num-gpus": 1,
                    "multi-token-steps": 5,
                    "gpu-memory-utilization": 0.85,
                    "block-size": 16,
                    "max-num-seqs": 128,
                    "max-model-len": 4096,
                    "kv-cache-dtype": "fp8",
                    "distributed-executor-backend": "mp",
                    "no-register": true,
                    "disable-sliding-window": true,
                    "use-v2-block-manager": true,
                    "enable-prefix-caching": true,
                    "model-path": "/nfs-znzt-sfgc-alibj/sunxinkai/repo/zrole_model2/zrole_model/pytorch_model_fp8_full",
                    "served-model-name": "xxx"
                },
                "start-api": false,
                "worker-resources": {
                    "vllm-084": 1,
                    "A100": 1
                }
            },
            "result": {
                "batch": 24,
                "input avg": "2000.0",
                "output avg": "45.0",
                "duration avg(ms)": "3155.6",
                "duration p99(ms)": "3304.1",
                "TTFT avg(ms)": "1304.33",
                "TTFT p99(ms)": "2467.65",
                "TPOT avg(ms,tok/s)": "42.08, 23.8",
                "TPOT p99(ms,tok/s)": "67.61, 14.8",
                "rps": "7.1",
                "rps-goodput": "4.7",
                "output throughput(tok/s)": "320.52",
                "total throughput(tok/s)": "14566.01"
            }
        }
    }
}