import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { worker, api, workerSchemaDefaults, customWorkerSchemaDefaults, apiSchemaDefaults, workerExtraSchemaDefaults, apiExtraSchemaDefaults } from '@/utils/workerConfig.js'
import { taskParams, taskSchemaDefaults, benchmarkSchemaDefaults, multiBenchmarkSchemaDefaults } from '@/utils/evalTask.js'
import { form } from '@/utils/rule.js'
import { workerSchema } from '../workerConfig'
import { submitted, userTag } from '@/utils/service.js'

// 窗口显示
export const showTaskParamDialog = ref(false)
export const showWorkerDialog = ref(false)
export const showApiDialog = ref(false)
export const showWorkerExtraDialog = ref(false)
export const showApiExtraDialog = ref(false)

// 表单引用
export const workerRef = ref(null)
export const workerExtraRef = ref(null)
export const taskRef = ref(null)
export const apiRef = ref(null)


export const handleWorkerChange = (val) => {
  // 初始化配置
  if (val) {
    if (Object.keys(worker.config).length === 0) {
        if (worker.use_custom_worker) {
            worker.config = structuredClone(customWorkerSchemaDefaults)
        }
        else{
            worker.config = structuredClone(workerSchemaDefaults)
        }
    }
  } else {
    if (Object.keys(worker.remote).length === 0) {
      worker.remote = structuredClone({ host: '', port: 8099 })
    }
  }
  showWorkerDialog.value = true
}

export const handleApiChange = (val) => {
  if (val) {
    if (Object.keys(api.config).length === 0) {
      api.config = structuredClone(apiSchemaDefaults)
    }
  } else {
    if (Object.keys(api.remote).length === 0) {
      api.remote = structuredClone({ host: '', port: 8099 })
    }
  }
  showApiDialog.value = true
}

export const handleWorkerExtraConfig = () => {
  // 初始化配置
  if (Object.keys(worker.extra_config).length === 0) {
    worker.extra_config = structuredClone(workerExtraSchemaDefaults)
  }
  showWorkerExtraDialog.value = true
}

export const handleApiExtraConfig = () => {
    // 初始化配置
    if (Object.keys(api.extra_config).length === 0) {
      api.extra_config = structuredClone(apiExtraSchemaDefaults)
    }
    showApiExtraDialog.value = true
}


export const handleTaskChange = () => {
  if (form.taskType === 'offline_evaluation') {
    if (Object.keys(taskParams.config).length === 0) {
      taskParams.config = structuredClone(taskSchemaDefaults)
    }
  } else if (form.taskType === 'offline_benchmark') {
    if (Object.keys(taskParams.benchmark_config).length === 0) {
      taskParams.benchmark_config = structuredClone(benchmarkSchemaDefaults)
    }
    // 只有当worker.config['model-path']不为空，且model和tokenizer都不为空才赋值
    if (worker.config['model-path']!== '' && taskParams.benchmark_config.model === '' && taskParams.benchmark_config.tokenizer === '') {
      taskParams.benchmark_config.model = worker.config['model-path']
      taskParams.benchmark_config.tokenizer = worker.config['model-path']
    }
  } else if (form.taskType === 'offline_multi_turn_benchmark') {
    if (Object.keys(taskParams.multi_benchmark_config).length === 0) {
      taskParams.multi_benchmark_config = structuredClone(multiBenchmarkSchemaDefaults)
    }
    // 只有当worker.config['model-path']不为空，且model都不为空才赋值
    if (worker.config['model-path']!== '' && taskParams.multi_benchmark_config.model === '') {
      taskParams.multi_benchmark_config.model = worker.config['model-path']
    }
  }
  // 初始化配置
  showTaskParamDialog.value = true
}


export const handleWorkerSubmit = async (formData) => {
  try {
    console.log(workerRef)
    await workerRef.value.validate()
    if (worker.enable) {
      Object.assign(worker.config, formData)
    } else {
      Object.assign(worker.remote, formData)
    }
    console.log(worker)
    showWorkerDialog.value = false
    ElMessage.success('配置成功')
  } catch (error) {
    ElMessage.error('请检查必填项')
  }
}

export const handleApiSubmit = async (formData) => {
  try {
    console.log(apiRef)
    await apiRef.value.validate()
    if (api.enable) {
      Object.assign(api.config, formData)
    } else {
      Object.assign(api.remote, formData)
    }
    console.log(api)
    showApiDialog.value = false
    ElMessage.success('配置成功')
  } catch (error) {
    ElMessage.error('请检查必填项')
  }
}

export const handleWorkerExtraSubmit = async (formData) => {
  try {
    await workerExtraRef.value.validate()
    Object.assign(worker.extra_config, formData)
    console.log(worker.extra_config)
    showWorkerExtraDialog.value = false
    ElMessage.success('配置成功')
  } catch (error) {
    ElMessage.error('请检查必填项')
  }
}

export const handleApiExtraSubmit = async (formData) => {
  Object.assign(api.extra_config, formData)
  console.log(api.extra_config)
  showApiExtraDialog.value = false
}

export const handleTaskSubmit = async (formData) => {

  try {
    await taskRef.value.validate()
    Object.assign(taskParams.config, formData)
    console.log(taskParams)
    showTaskParamDialog.value = false
    ElMessage.success('配置成功')
  } catch (error) {
    ElMessage.error('请检查必填项')
  }
}



export const resetForm = () => {
  worker.enable = null
  api.enable = null
  api.config = {}
  api.remote = {}
  worker.config = {}
  worker.remote = {}
  worker.extra_config = {}
  api.extra_config = {}

  taskParams.config = {}
  taskParams.benchmark_config = {}
  taskParams.multi_benchmark_config = {}

  form.businessParty = ''
  form.quantizationType = ''
  form.deviceCount = 2
  form.modelPath = ''
  form.vllmVersion = 'vllm-065'
  form.modelSource = 'local' // 新增字段，默认本地地址
  form.pushToGit = 'false' // 新增字段，默认不推送到git
  form.localModelPath = ''    // 原modelPath改为localModelPath
  form.gitRepoUrl = ''
  form.gitBranch = 'main'
  form.gitPushModelRepoUrl = ''
  form.gitPushModelBranch = 'main'
  form.targetPath = ''
  form.isSendNotify = 'notify'
  form.notifyType = 'dingding_webhook'
  form.robotName = 'defalut'
  form.phoneNumber = ''
}

const suggestions = ref([
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zrole_infer_worker',
    tags: ['zrole', 'infer']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zlm_infer_worker',
    tags: ['zlm', 'base']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zlmchat_infer_worker',
    tags: ['zlm', 'chat']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zlm_guard_infer',
    tags: ['zlm', 'guard']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/aizuowen_strategy_infer_worker',
    tags: ['zlm', 'aizuowen']
  }
])

const suggestionsPushModel = ref([
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zrole_model',
    tags: ['zrole', 'base']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zlm_model',
    tags: ['zlm', 'base']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zlm_chat_model',
    tags: ['zlm', 'chat']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/zlm_guard_model',
    tags: ['zlm', 'guard']
  },
  {
    value: 'git@git.zuoyebang.cc:znzt_llm/aizuowen_strategy_model',
    tags: ['zlm', 'aizuowen']
  }
])

// 防抖处理
let timeout = null

export const querySearchAsync = (queryString, cb) => {
  clearTimeout(timeout)
  
  timeout = setTimeout(() => {
    const results = queryString
      ? suggestions.value.filter(createFilter(queryString))
      : suggestions.value

    // 调用回调函数返回建议列表
    cb(results)
  }, 300)
}

export const querySearchAsyncPushModel = (queryString, cb) => {
  clearTimeout(timeout)
  
  timeout = setTimeout(() => {
    const results = queryString
      ? suggestionsPushModel.value.filter(createFilter(queryString))
      : suggestionsPushModel.value

    // 调用回调函数返回建议列表
    cb(results)
  }, 300)
}

export const createFilter = (queryString) => {
  // 拆分为多个关键词（支持空格分隔）
  const keywords = queryString.toLowerCase().split(/\s+/).filter(Boolean)
  
  return (item) => {
    // 匹配逻辑：包含任一关键词 或 标签匹配
    const content = `${item.value} ${item.tags.join(' ')}`.toLowerCase()
    return keywords.every(keyword => 
      content.includes(keyword) || 
      item.tags.some(tag => tag.includes(keyword))
    )
  }
}

export const handleSelect = (item) => {
  form.gitRepoUrl = item.value
}

export const handleSelectPushModel = (item) => {
  form.gitPushModelRepoUrl = item.value
}

// 提交用户tag
export const handleSubmit = async () => {
    sessionStorage.setItem('serviceUserTag', userTag.value)
    submitted.value = true
}
