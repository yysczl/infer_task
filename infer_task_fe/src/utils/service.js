import { ref, reactive } from 'vue'
import { demoUserTag, isDemoMode } from '@/config/runtime'

// 用户tag相关
const savedUserTag = typeof window !== 'undefined'
    ? window.sessionStorage.getItem('serviceUserTag')
    : ''
const initialUserTag = savedUserTag || (isDemoMode ? demoUserTag : '')

if (typeof window !== 'undefined' && isDemoMode && !savedUserTag) {
    window.sessionStorage.setItem('serviceUserTag', initialUserTag)
}

export const userTag = ref(initialUserTag)
export const submitted = ref(Boolean(initialUserTag))

export const service = reactive({
    use_custom_worker: ref(false), // 是否使用自定义worker
    start_worker: ref(null),
    start_api: ref(null),
    worker_config: ref({}),
    api_config: ref({}),
    remote_config: ref({}),
    api_remote_config: ref({}),
    worker_resources: {},
    api_env: {},
    close_time: 1,
    description: ref(null)
})

export const serviceWorkerSchema = ref({

    // 嵌套对象处理示例
    "model-env": {
        label: '模型环境',
        component: 'group',
        allowAdd: true,
        children: {
            VLLM_ATTENTION_BACKEND: { label: 'VLLM_ATTENTION_BACKEND' },
            VLLM_ENGINE_ITERATION_TIMEOUT_S: { label: 'VLLM_ENGINE_ITERATION_TIMEOUT_S' }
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
    "multi-token-steps": { label: 'multi-token-steps', component: 'el-input-number' },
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
    "kv-cache-dtype": { label: 'kv-cache-dtype' },
    "disable-sliding-window": { label: 'disable-sliding-window' },
    "served-model-name": { label: 'served-model-name', required: true, trigger: 'blur' },
})

// 自定义worker的schema
export const customServiceWorkerSchema = ref({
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

export const serviceApiSchema = ref({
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
        }
    }
})

export const serviceRemotePodSchema = {
    host: { label: 'Worker Host', required: true },
    port: {
        label: 'Worker Port',
        component: 'el-input-number',
        required: true,
        props: { min: 1, max: 65535 }
    }
}

export const serviceApiRemotePodSchema = {
    host: { label: 'Api Host', props: { clearable: true } },
    port: {
        label: 'Api Port',
        component: 'el-input-number',
        props: { min: 1, max: 65535 }
    }
}


export const serviceAdvancedSchema = {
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
                component: 'el-select',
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

export const serviceApiEnvSchema = {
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
