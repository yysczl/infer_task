import { ref, reactive } from 'vue'
import { worker } from '@/utils/workerConfig.js'

export const taskParams = reactive({
  config: ref({}),
  benchmark_config: ref({}),
  multi_benchmark_config: ref({})
})

export const taskSchemaDefaults = {
  "model": "local-completions",
  "tasks": "gsm8k",
  "endpoint": "/openai/v1/completions",
  "batch_size": "auto",
  "cache_requests": "true",
  "gen_kwargs": {
    "temperature": 1.2,
    "top_p": 0.7,
    "frequency_penalty": 0.1,
    "presence_penalty": 0.1,
    "do_sample": true,
    "logprobs": false,
  },
  "trust_remote_code": true,
  "model_args": {
    "model": "zroleplay",
    "tokenizer": "",
    "num_concurrent": 80,
    "max_retries": 1,
    "tokenized_requests": "False",
    "timeout": 86400,
    "max_length": 4096
  },
}

// 任务参数schema
export const taskParamSchema = ref({
  model: { label: 'model' , props: {clearable: true}},
  tasks: { label: 'tasks' , props: {clearable: true}},
  "endpoint": { label: 'endpoint' , props: {clearable: true}},
  "batch_size": { label: 'batch_size' , props: {clearable: true}},
  "limit": { label: 'limit' , props: {clearable: true}},
  "cache_requests": { label: 'cache_requests' , props: {clearable: true}},

  // 嵌套参数示例
  gen_kwargs: {
    component: 'group',
    label: '生成参数',
    children: {
      temperature: { label: 'temperature' , props: {clearable: true}},
      top_p: { label: 'top_p' , props: {clearable: true}},
      frequency_penalty: { label: 'frequency_penalty' , props: {clearable: true}},
      presence_penalty: { label: 'presence_penalty' , props: {clearable: true}},
      do_sample: { label: 'do_sample' , props: {clearable: true}},
      logprobs: { label: 'logprobs' , props: {clearable: true}}
    }
  },

  trust_remote_code: { label: 'trust_remote_code' , props: {clearable: true}},

  model_args: {
    component: 'group',
    label: '模型参数',
    children: {
      model: { label: 'model' , props: {clearable: true}},
      tokenizer: { label: 'tokenizer' , props: {clearable: true}},
      num_concurrent: { label: 'num_concurrent' , props: {clearable: true}},
      max_retries: { label: 'max_retries' , props: {clearable: true}},
      tokenized_requests: { label: 'tokenized_requests' , props: {clearable: true}},
      timeout: { label: 'timeout' , props: {clearable: true}},
      max_length: { label: 'max_length' , props: {clearable: true}}
    }
  },
})


export const benchmarkSchema = ref({
  "host": { label: 'host', required: true , props: {clearable: true}},
  "backend": { label: 'backend' , props: {clearable: true}},
  "endpoint": { label: 'endpoint' , props: {clearable: true}},
  "dataset-name": { label: 'dataset-name', required: true , props: {clearable: true}},
  "dataset-path": { label: 'dataset-path', required: true , props: {clearable: true}},
  "model": { label: 'model', required: true , props: {clearable: true}},
  "tokenizer": { label: 'tokenizer', required: true , props: {clearable: true}},
  "max-concurrency": { label: 'max-concurrency' , props: {clearable: true}},
  "num-prompts": { label: 'num-prompts' , props: {clearable: true}},
  "random-input-len": { label: 'random-input-len' , props: {clearable: true}},
  "random-output-len": { label: 'random-output-len' , props: {clearable: true}},
  "goodput": { label: 'goodput' , props: {clearable: true}},
  "ignore-eos": {
    label: 'ignore-eos',
    component: 'el-switch',  // 使用开关组件
    activeValue: true,       // 开启时绑定true
    inactiveValue: false,    // 关闭时绑定false
  }
})


export const benchmarkSchemaDefaults = {
  "host": "127.0.0.1",
  "backend": "vllm-worker",
  "endpoint": "/worker_generate_stream",
  "dataset-name": "random",
  "dataset-path": "random",
  "model": '',
  "tokenizer": '',
  "max-concurrency": "24",
  "num-prompts": "100",
  "random-input-len": "2000",
  "random-output-len": "45",
  "goodput": "ttft:2500 tpot:50",
  "ignore-eos": true,
}

export const multiBenchmarkSchema = ref({
  "endpoint": { label: 'endpoint', required: true },
  "conversation-repeat-time-gap": { label: 'conversation-repeat-time-gap', required: true},
  "avg-input-len": { label: 'avg-input-len', required: true},
  "avg-output-len": { label: 'avg-output-len', required: true},
  "num-clients": { label: 'num-clients', required: true},
  "per-client-completed-conversations": { label: 'per-client-completed-conversations', required: true},
  "num-turns": { label: 'num-turns', required: true},
  "model": { label: 'model', required: true},
  "model-name": { label: 'model-name', required: true},
  "start-turns": { label: 'start-turns'},
  "common-prefix-len": { label: 'common-prefix-len'},
  "is-trucate": {
    label: 'is-trucate',
    component: 'el-switch',
    activeValue: true,
    inactiveValue: false,
  }
})

export const multiBenchmarkSchemaDefaults = {
  "endpoint": "/worker_generate_stream",
  "conversation-repeat-time-gap": "15",
  "avg-input-len": "2000",
  "avg-output-len": "50",
  "num-clients": "24",
  "per-client-completed-conversations": "1",
  "is-trucate": true,
  "is-warmup": false,
  "num-turns": "60",
  "model": "",
  "start-turns": "20",
  "model-name": "zroleplay",
  "common-prefix-len": "0"
}


