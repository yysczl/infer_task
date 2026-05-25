import { ref, reactive } from 'vue'
import { querySearchAsync, handleSelect } from '@/utils/handleForm/handleTaskForm.js'


export const worker = reactive({
  use_custom_worker: ref(false),
  enable: null,
  config: ref({}),
  remote: {},
  extra_config: {}
})

export const api = reactive({
  enable: null,
  config: ref({}),
  remote: {},
  extra_config: {}
})

export const workerSchemaDefaults = {
  "model-env": {
    "VLLM_ATTENTION_BACKEND": "XFORMERS",
    "VLLM_ENGINE_ITERATION_TIMEOUT_S": 90
  },
  "model-path": '',
  "port": null,
  "cluster": "ks",
  "num-gpus": 1,
  "multi-token-steps": 5,
  "gpu-memory-utilization": 0.85,
  "max-num-seqs": 128,
  "max-model-len": 4096,
  "no-register": true,
  "kv-cache-dtype": "auto",
  "disable-sliding-window": true,
  "served-model-name": "znzt_llm"
}

export const customWorkerSchemaDefaults = {
  "model-env": {
  },
  "model-path": '',
  "port": null,
  "cluster": "ks",
  "worker-path": '',
}

export const apiSchemaDefaults = {
  "port": null,
  "use-proxy": false,
  "business": 'zrole'
}

export const workerSchema = ref({
  // 嵌套对象处理示例
  "model-env": {
    label: '模型环境',
    component: 'group',
    allowAdd: true,
    children: {
      VLLM_ATTENTION_BACKEND: {
        label: 'VLLM_ATTENTION_BACKEND',
        props: {
          clearable: true
        }
      },
      VLLM_ENGINE_ITERATION_TIMEOUT_S: {
        label: 'VLLM_ENGINE_ITERATION_TIMEOUT_S',
        props: {
          clearable: true
        }
      }
    }
  },
  "port": {
    label: 'Worker Port',
    component: 'el-input-number',
    props: { min: 1, max: 65535 }
  },
  'model-path': {
    label: '模型路径',
    required: true
  },
  "cluster": {
    label: '机房',
    component: 'el-select',
    options: [
      "ks", "ali"
    ],
    required: true,
    trigger: 'blur',
    validate: (val) => val !== 'unknown' || '必须选择模型正确挂载的cluster',
  },
  "num-gpus": {
    label: 'num-gpus',
    component: 'el-input-number',
    props: { min: 1, max: 8 }
  },
  "multi-token-steps": { label: 'multi-token-steps', component: 'el-input-number', props: { clearable: true } },
  "gpu-memory-utilization": {
    label: 'gpu-memory-utilization',
    component: 'el-input-number',
    props: {
      min: 0,                     // 最小值
      max: 1,                     // 最大值
      step: 0.1,                  // 步长（每次增减0.1）
      precision: 2,               // 保留2位小数
      controlsPosition: 'right'   // 按钮位置
    },
  },
  "max-num-seqs": { label: 'max-num-seqs', component: 'el-input-number' },
  "max-model-len": { label: 'max-model-len', component: 'el-input-number' },
  "kv-cache-dtype": { label: 'kv-cache-dtype', props: { clearable: true } },
  "disable-sliding-window": { label: 'disable-sliding-window', props: { clearable: true } },
  "served-model-name": { label: 'served-model-name', required: true, trigger: 'blur', props: { clearable: true } }
})

export const customWorkerSchema = ref({
  // 嵌套对象处理示例
  "model-env": {
    label: '模型环境',
    component: 'group',
    allowAdd: true,
    children: {
    }
  },
  "worker-path": {
      label: 'Worker路径',
      required: true
  },
  "port": {
    label: 'Worker Port',
    component: 'el-input-number',
    props: { min: 1, max: 65535 }
  },
  'model-path': {
    label: '模型路径',
    required: true
  },
  "cluster": {
    label: '机房',
    component: 'el-select',
    options: [
      "ks", "ali"
    ],
    required: true,
    trigger: 'blur',
    validate: (val) => val !== 'unknown' || '必须选择模型正确挂载的cluster',
  }
})

export const remotePodSchema = {
  host: { label: 'Worker Host', required: true, props: { clearable: true } },
  port: {
    label: 'Worker Port',
    component: 'el-input-number',
    required: true,
    props: { min: 1, max: 65535 }
  }
}


export const apiSchema = ref({
  "port": {
    label: 'Api Port',
    component: 'el-input-number',
    props: { min: 1, max: 65535 }
  },
  "use-proxy": {
    label: '是否经过代理',
    component: 'el-switch',
    props: {},
    required: true
  },
  "business": {
    label: '业务类型',
    component: 'el-select',
    options: [
      'zrole', 'zlm'
    ],
    props: {
      clearable: true,
      placeholder: '请选择业务类型'
    },
  }
})

export const apiRemoteSchema = {
  host: { label: 'Api Host', props: { clearable: true } },
  port: {
    label: 'Api Port',
    component: 'el-input-number',
    props: { min: 1, max: 65535 }
  }
}


export const workerExtraSchema = {
  "vllm-resource": {
    label: 'vllm资源配置',
    component: 'group',
    children: {
      "vllm-version": {
        label: 'vllm-version',
        component: 'el-autocomplete',
        props: { 
          clearable: true,
          placeholder: '请输入或选择vllm版本',
          triggerOnFocus: true
        },
        options: [
          "vllm-0141"
        ],

      },
      "vllm-nums": {
        label: 'vllm-nums',
        component: 'el-input-number',
        props: { min: 0 }
      }
    }
  },
  "gpu-resource": {
    label: 'gpu资源配置',
    component: 'group',
    children: {
      "gpu-type": {
        label: 'gpu-type',
        component: 'el-autocomplete',
        props: { 
          clearable: true,
          placeholder: '请输入或选择gpu类型',
          triggerOnFocus: true
        },
        options: [
          "gpu_4090", "gpu_A100", "gpu_5090"
        ],

      },
      "gpu-nums": {
        label: 'gpu-nums',
        component: 'el-input-number',
        props: { min: 0 }
      }
    }
  }

}

export const apiExtraSchema = {
  "PYTHONPATH": {
        label: 'python环境',
        component: 'group',
        children: {
            "PYTHONPATH": {
                label: 'PYTHONPATH',
                component: 'el-input',
            }
        }
    }
}

export const workerExtraSchemaDefaults = {
  "vllm-resource": {
    "vllm-version": "",
    "vllm-nums": 0
  },
  "gpu-resource": {
    "gpu-type": "",
    "gpu-nums": 0
  }
}

export const apiExtraSchemaDefaults = {
  "PYTHONPATH": {
    "PYTHONPATH": "",
  }
}