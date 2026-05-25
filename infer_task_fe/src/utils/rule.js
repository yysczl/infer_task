import { reactive, computed } from 'vue'
import { worker, api, workerSchemaDefaults, workerSchema, remotePodSchema, workerExtraSchema, workerExtraSchemaDefaults } from '@/utils/workerConfig.js'
import { taskParams, taskSchemaDefaults, taskParamSchema, benchmarkSchema, benchmarkSchemaDefaults } from '@/utils/evalTask.js'

export const form = reactive({
    taskType: 'preproduct',
    quantizationType: 'full',
    modelMaxLen: 8192,
    deviceCount: 2,
    vllmVersion: 'vllm-0141',
    modelSource: 'local', // 新增字段，默认本地地址
    pushToGit: 'false',
    localModelPath: '',    // 原modelPath改为localModelPath
    gitRepoUrl: '',
    gitBranch: 'main',
    gitPushModelRepoUrl: '',
    gitPushModelBranch: 'main',
    cluster: 'ks',
    targetPath: '',
    ossSource: '',
    passQuant: 'false', // 添加passQuant字段，默认值为"false"
    isSendNotify: 'notify',
    notifyType: 'dingding_webhook',
    robotName: 'default',
    phoneNumber: '',
    quantDynamic: false, // 量化高级选项：dynamic，默认false
    quantFp8kv: true,   // 量化高级选项：fp8kv，默认true
})

export const baseRules = {
    taskType: [{
        required: true,
        message: '请选择任务类型',
        trigger: 'change'
    }],
    isSendNotify: [{
        required: true,
        message: '是否发送通知',
        trigger: 'change'
    }],
    notifyType: [{
        required: true,
        message: '请选择通知方式',
        trigger: 'change'
    }],
    robotName: [{
        required: true,
        message: '请选择通知业务组',
        trigger: 'change'
    }],
    phoneNumber: [{
        required: false,
        message: '请输入手机号码',
        trigger: 'blur'
    }]
}

export const preproductLocalRules = {
    businessParty: [{
        required: true,
        message: '请选择业务方',
        trigger: 'change'
    }],
    quantizationType: [{
        required: true,
        message: '请选择量化类型',
        trigger: 'change'
    }],
    modelMaxLen: [{
        required: true,
        message: '请输入模型最大长度',
        trigger: 'blur'
    }],
    vllmVersion: [{
        required: true,
        message: '请选择用于评估的vllm版本',
        trigger: 'change'
    }],
    modelSource: [{
        required: true,
        message: '请选择地址类型',
        trigger: 'change'
    }],
    localModelPath: [{
        required: true,
        message: '请输入模型地址',
        trigger: 'blur'
    }],
    pushToGit: [{
        required: true,
        message: '请选择是否推送模型到git model仓库',
        trigger: 'change'
    }],
    gitPushModelRepoUrl: [{
        required: true,
        message: '请输入模型仓库地址',
        trigger: 'blur'
    }],
    gitPushModelBranch: [{
        required: true,
        message: '请输入模型分支地址',
        trigger: 'blur'
    }],
    passQuant: [{
        required: true,
        message: '请选择是否跳过量化',
        trigger: 'change'
    }],
    isSendNotify: [{
        required: true,
        message: '是否发送通知',
        trigger: 'change'
    }],
    notifyType: [{
        required: true,
        message: '请选择通知方式',
        trigger: 'change'
    }],
    robotName: [{
        required: true,
        message: '请选择通知业务组',
        trigger: 'change'
    }],
    phoneNumber: [{
        required: false,
        message: '请输入手机号码',
        trigger: 'blur'
    }]
}

export const preproductGitRules = {
    businessParty: [{
        required: true,
        message: '请选择业务方',
        trigger: 'change'
    }],
    quantizationType: [{
        required: true,
        message: '请选择量化类型',
        trigger: 'change'
    }],
    modelMaxLen: [{
        required: true,
        message: '请输入模型最大长度',
        trigger: 'blur'
    }],
    vllmVersion: [{
        required: true,
        message: '请选择用于评估的vllm版本',
        trigger: 'change'
    }],
    modelSource: [{
        required: true,
        message: '请选择地址类型',
        trigger: 'change'
    }],
    gitRepoUrl: [{
        required: true,
        message: '请输入模型地址',
        trigger: 'blur'
    }],
    gitBranch: [{
        required: true,
        message: '请输入模型地址',
        trigger: 'blur'
    }],
    pushToGit: [{
        required: true,
        message: '请选择是否推送模型到git model仓库',
        trigger: 'change'
    }],
    gitPushModelRepoUrl: [{
        required: true,
        message: '请输入模型仓库地址',
        trigger: 'blur'
    }],
    gitPushModelBranch: [{
        required: true,
        message: '请输入模型分支地址',
        trigger: 'blur'
    }],
    targetPath: [{
        required: true,
        message: '请输入模型地址',
        trigger: 'blur'
    }],
    passQuant: [{
        required: true,
        message: '请选择是否跳过量化',
        trigger: 'change'
    }],
    isSendNotify: [{
        required: true,
        message: '是否发送通知',
        trigger: 'change'
    }],
    notifyType: [{
        required: true,
        message: '请选择通知方式',
        trigger: 'change'
    }],
    robotName: [{
        required: true,
        message: '请选择通知业务组',
        trigger: 'change'
    }],
    phoneNumber: [{
        required: false,
        message: '请输入手机号码',
        trigger: 'blur'
    }]
}

export const localRules = {
    modelSource: [{
        required: true,
        message: '请选择地址类型',
        trigger: 'change'
    }],
    localModelPath: [{
        required: true,
        message: '请输入模型地址',
        trigger: 'blur'
    }]
}

export const offlineRules = {
    // Worker和API选择验证
    workerEnable: [{
        required: true,
        validator: (rule, value, callback) => {
            worker.enable !== null
                ? callback()
                : callback(new Error('请选择是否启动Worker'))
        },
        trigger: 'change'
    }],
    apiEnable: [{
        required: true,
        validator: (rule, value, callback) => {
            api.enable !== null
                ? callback()
                : callback(new Error('请选择是否启动API'))
        },
        trigger: 'change'
    }],
    // 任务参数配置验证
    taskParamsConfigured: [{
        required: true,
        validator: (rule, value, callback) => {
            const isConfigured = form.taskType === 'offline_evaluation'
                ? Object.keys(taskParams.config).length > 0
                : (form.taskType === 'offline_benchmark'
                    ? Object.keys(taskParams.benchmark_config).length > 0
                    : Object.keys(taskParams.multi_benchmark_config).length > 0)
            isConfigured
                ? callback()
                : callback(new Error('请配置任务参数'))
        }
    }],
    isSendNotify: [{
        required: true,
        message: '是否发送通知',
        trigger: 'change'
    }],
    notifyType: [{
        required: true,
        message: '请选择通知方式',
        trigger: 'change'
    }],
    robotName: [{
        required: true,
        message: '请选择通知业务组',
        trigger: 'change'
    }],
    phoneNumber: [{
        required: false,
        message: '请输入手机号码',
        trigger: 'blur'
    }]
}

// 动态规则计算
export const dynamicRules = computed(() => {
    const rules = { ...baseRules }

    if (form.taskType === 'preproduct') {
        if (form.modelSource === 'git') {
            Object.assign(rules, preproductGitRules)
        } else {
            Object.assign(rules, preproductLocalRules)
        }
        if (form.pushToGit === 'true') {
            Object.assign(rules, preproductGitPushModelRules)
        }

    } else {
        Object.assign(rules, offlineRules)

        // 添加嵌套表单验证规则
        rules.workerConfigValid = [{
            validator: async (rule, value, callback) => {
                try {
                    if (worker.enable) {
                        await workerRef.value?.validate()
                    }
                    callback()
                } catch (e) {
                    callback(new Error('Worker配置存在错误'))
                }
            }
        }]
    }

    return rules
})