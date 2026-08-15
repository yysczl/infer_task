const benchmarkTask = (batch, rps, ttft, throughput) => ({
  'task-params': {
    backend: 'vllm-worker',
    'dataset-name': 'random',
    'max-concurrency': batch,
    'num-prompts': 100,
    'random-input-len': 2000,
    'random-output-len': 128
  },
  'service-params': {
    'start-worker': true,
    'vllm-worker': {
      'served-model-name': 'demo-model',
      'gpu-memory-utilization': 0.9,
      'max-model-len': 8192
    },
    'worker-resources': {
      'vllm-084': 1,
      A100: 2
    }
  },
  result: {
    batch,
    'input avg': '2000.0',
    'output avg': '128.0',
    'TTFT avg(ms)': ttft,
    rps,
    'output throughput(tok/s)': throughput
  }
})

export const createDemoComparisonResult = () => ({
  'vllm-0.8.4 / A100': {
    'benchmark-concurrency-8': benchmarkTask(8, '5.8', '482.31', '742.40'),
    'benchmark-concurrency-32': benchmarkTask(32, '11.6', '896.74', '1484.80')
  },
  'vllm-0.6.5 / RTX4090': {
    'benchmark-concurrency-8': {
      ...benchmarkTask(8, '4.7', '660.17', '601.60'),
      'service-params': {
        ...benchmarkTask(8, '4.7', '660.17', '601.60')['service-params'],
        'worker-resources': {
          'vllm-065': 1,
          RTX4090: 2
        }
      }
    }
  }
})

const createServices = (userTag) => ({
  'svc-demo-running': {
    status: 1,
    worker_ip: '10.24.18.21',
    worker_port: 8100,
    api_ip: '10.24.18.21',
    api_port: 8000,
    user_tag: userTag,
    res_time: 75600,
    description: 'Qwen Demo 在线推理服务',
    api_actor_ids: ['actor-api-demo'],
    worker_actor_ids: ['actor-worker-demo'],
    error_message: ''
  },
  'svc-demo-failed': {
    status: 3,
    worker_ip: '10.24.18.34',
    worker_port: 8101,
    api_ip: '',
    api_port: null,
    user_tag: userTag,
    res_time: 0,
    description: '用于演示失败日志的服务',
    api_actor_ids: [],
    worker_actor_ids: ['actor-worker-failed'],
    error_message: 'CUDA out of memory while allocating KV cache blocks.'
  },
  'svc-platform-shared': {
    status: 1,
    worker_ip: '10.24.18.50',
    worker_port: 8110,
    api_ip: '10.24.18.50',
    api_port: 8010,
    user_tag: 'platform-team',
    res_time: 151200,
    description: '平台共享服务',
    api_actor_ids: ['actor-api-shared'],
    worker_actor_ids: ['actor-worker-shared'],
    error_message: ''
  }
})

const createJobs = (userTag) => ([
  {
    job_id: 'job-demo-failed',
    job_type: 'offline_evaluation',
    status: 4,
    elapsed_time: '00:01:17',
    service_process: 100,
    cmd_process: 32,
    user_tag: userTag,
    error_actors: ['actor-api-demo', 'actor-worker-demo'],
    results: null
  },
  {
    job_id: 'job-demo-running',
    job_type: 'preproduct',
    status: 1,
    elapsed_time: '00:03:42',
    service_process: 100,
    cmd_process: 68,
    user_tag: userTag,
    error_actors: [],
    results: null
  },
  {
    job_id: 'job-demo-benchmark',
    job_type: 'offline_benchmark',
    status: 3,
    elapsed_time: '00:12:36',
    service_process: 100,
    cmd_process: 100,
    user_tag: userTag,
    error_actors: [],
    results: createDemoComparisonResult()
  }
])

export const createInitialMockState = (userTag = 'demo-user') => {
  return {
    version: 1,
    demoUserTag: userTag,
    services: createServices(userTag),
    jobs: createJobs(userTag),
    apiBusinesses: [
      {
        id: 1,
        business: 'Chat Completions Demo',
        header: JSON.stringify({ 'Content-Type': 'application/json', 'x-demo-user': 'visitor' }, null, 2),
        body: JSON.stringify({
          model: 'demo-model',
          messages: [{ role: 'user', content: '请介绍一下这个演示平台。' }],
          temperature: 0.7,
          max_tokens: 128
        }, null, 2)
      }
    ],
    savedPerformances: []
  }
}
