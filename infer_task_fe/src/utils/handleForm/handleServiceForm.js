import { ref, computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useSubmitStore } from '@/stores/submitStore'
import { workerSchemaDefaults, customWorkerSchemaDefaults, apiSchemaDefaults, workerExtraSchemaDefaults, apiExtraSchemaDefaults } from '@/utils/workerConfig.js'
import { service } from '@/utils/service.js'
import { get_user_services, stop_service, get_actor_log, get_api_busi_list, add_api_busi, update_api_busi, delete_api_busi } from '@/api/task'
import { submitted, userTag } from '@/utils/service.js'

// 服务列表相关
export const serviceList = ref([])
export const showParentDialog = ref(false)
export const showDialog = ref(false)
export const showServiceApiDialog = ref(false)
export const showAdvancedForm = ref(false)
export const showApiEnvForm = ref(false)

export const submitStore = useSubmitStore()
export const serviceWorkerRef = ref(null)
export const serviceApiRef = ref(null)

export const showLogContent = ref(false)
export const logContent = ref('')
export const apiRequestResult = ref('')
export const showApiRequestResult = ref(false)

// 业务方API相关变量
export const apiBusiCache = ref([])  // 业务方数据缓存
export const showBusiSelectDialog = ref(false)  // 业务方选择弹窗
export const currentServiceRow = ref(null)  // 当前操作的服务行
export const selectedBusi = ref(null)  // 当前选中的业务方
export const editingHeader = ref('')  // 编辑中的header
export const editingBody = ref('')  // 编辑中的body
export const isAddingNewBusi = ref(false)  // 是否正在新增业务方
export const newBusiName = ref('')  // 新业务方名称

export const handleServiceChange = (val) => {

    // 初始化配置
    if (val) {
        if (Object.keys(service.worker_config).length === 0) {
            if (service.use_custom_worker) {
                service.worker_config = structuredClone(customWorkerSchemaDefaults)
            }
            else{
                service.worker_config = structuredClone(workerSchemaDefaults)
            }
        }
    } else {
        if (Object.keys(service.remote_config).length === 0) {
            service.remote_config = structuredClone({ host: '', port: 8099 })
        }
    }
    showDialog.value = true
}

export const handleServiceApiChange = (val) => {

    // 初始化配置
    if (val) {
        if (Object.keys(service.api_config).length === 0) {
            service.api_config = structuredClone(apiSchemaDefaults)
        }
    } else {
        if (Object.keys(service.api_remote_config).length === 0) {
            service.api_remote_config = structuredClone({ host: '', port: 8099 })
        }
    }
    showServiceApiDialog.value = true
}


export const handleAdvancedChange = () => {
    // 初始化配置
    if (Object.keys(service.worker_resources).length === 0) {
        service.worker_resources = structuredClone(workerExtraSchemaDefaults)
    }
    showAdvancedForm.value = true
}

export const handleAdvancedSubmit = (formData) => {
    Object.assign(service.worker_resources, formData)
    console.log(service.worker_resources)
    showAdvancedForm.value = false
}

export const handleApiEnvChange = () => {
    // 初始化配置
    if (Object.keys(service.api_env).length === 0) {
        service.api_env = structuredClone(apiExtraSchemaDefaults)
    }
    showApiEnvForm.value = true
}

export const handleApiEnvSubmit = (formData) => {
    Object.assign(service.api_env, formData)
    console.log(service.api_env)
    showApiEnvForm.value = false
}


export const handleServiceSubmit = async (formData) => {

    try {
        await serviceWorkerRef.value.validate()
        if (service.start_worker) {
            Object.assign(service.worker_config, formData)
        } else {
            Object.assign(service.remote_config, formData)
        }
        showDialog.value = false
        ElMessage.success('配置成功')
    } catch (error) {
        ElMessage.error('请检查必填项')
    }

}

export const handleServiceApiSubmit = async (formData) => {

    try {
        await serviceApiRef.value.validate()
        if (service.start_api) {
            Object.assign(service.api_config, formData)
        } else {
            Object.assign(service.api_remote_config, formData)
        }
        showServiceApiDialog.value = false
        ElMessage.success('配置成功')
    } catch (error) {
        ElMessage.error('请检查必填项')
    }

}

// 提交用户tag
export const handleSubmit = async () => {
    sessionStorage.setItem('serviceUserTag', userTag.value)
    submitted.value = true
    await loadServices()
}

// 加载服务列表（模拟实现）
export const loadServices = async () => {
    try {

        const payload = { "user-tag": userTag.value }
        const response = await get_user_services(payload) // 替换为实际获取服务列表的API

        const rawResult = response.data.result || {}

        // 转换数据结构
        const servicesArray = Object.entries(rawResult).map(([service_id, serviceInfo]) => ({
            service_id,
            status: serviceInfo.status,
            worker_ip: serviceInfo.worker_ip,
            worker_port: serviceInfo.worker_port,
            api_ip: serviceInfo.api_ip,
            api_port: serviceInfo.api_port,
            user_tag: serviceInfo.user_tag,
            res_time: serviceInfo.res_time,
            description: serviceInfo.description,
            api_actor_ids: serviceInfo.api_actor_ids,
            worker_actor_ids: serviceInfo.worker_actor_ids,
            running_failed_log: serviceInfo.error_message
        }))

        // 过滤当前用户的服务并倒序排列
        serviceList.value = servicesArray.filter(item =>
            item.user_tag === userTag.value
        ).reverse()
    } catch (error) {
        console.error('加载服务列表失败:', error)
    }
}

// 计算属性过滤当前用户tag的服务
export const filteredServices = computed(() => {
    return serviceList.value.filter(service =>
        service.user_tag === userTag.value
    )
})

// 状态显示处理
export const statusText = (status) => {
    if (status === 0) return '初始化'
    else if (status === 1) return '运行中'
    else if (status === 2) return '已停止'
    else if (status === 3) return '运行失败'
    else if (status === 4) return '停止中'
    else if (status === 5) return '资源不足'
    else if (status === 6) return '运行成功'
    else return '未知状态'
}

export const formatResTime = (seconds) => {
    if (seconds <= 0 || isNaN(seconds)) return "0h";

    // 将秒转换为天数
    const totalSeconds = Math.floor(seconds);
    const days = Math.floor(totalSeconds / 86400); // 86400秒 = 1天
    
    // 计算剩余秒数（除去整天后）
    const remainingSeconds = totalSeconds % 86400;
    
    // 计算小时数（向下取整）
    const hours = Math.floor(remainingSeconds / 3600); // 3600秒 = 1小时
    
    // 格式化为字符串
    if (days > 0) {
        return `${days}d ${hours}h`;
    } else {
        return `${hours}h`;
    }
}



// 处理时长输入
export const handleDurationInput = () => {
    if (service.close_time === '') {
        // 如果为空，则设为最小值1
        service.close_time = null;
    } else {
        // 确保是整数
        let val = parseInt(service.close_time);
        if (isNaN(val)) {
            service.close_time = 24;
        } else {
            // 限制在范围内
            if (val < 1) {
                service.close_time = 1;
            } else if (val > 168) {
                service.close_time = 168;
            } else {
                service.close_time = val;
            }
        }
    }
}



export const statusClass = (status) => {
    return {
        'initial-status': status === 0,
        'running-status': status === 1,
        'stopped-status': status === 2,
        'error-status': status === 3
    }
}

// 地址格式化方法
export const formatWorkerAddress = (ip, port) => {
    return ip && port > 0 ? `${ip}:${port}` : '-'
}

export const formatApiAddress = (ip, port) => {
    return ip && port > 0 ? `${ip}:${port}` : '未启动'
}

function isEmpty(str) {
    return str === null || str === undefined || str.trim() === "";
}

export const formatPublicAddress = (ip, port) => {
    if (isEmpty(ip)) {
        return "未启动"
    }
    let replacedIp = ip.replace(/\./g, '-');
    return replacedIp && port > 0 ? `http://zrole-api.zuoyebang.com/autoinfer/${replacedIp}-${port}/openai/v1/chat/completions` : "未启动"
}

// 停止服务（模拟实现）
export const handleStopService = async (row) => {
    try {
        // 显示确认对话框
        await ElMessageBox.confirm(
            `确定要停止服务 ${row.service_id} 吗？`,  // 显示具体服务ID
            '停止服务确认',
            {
                confirmButtonText: '确定',
                cancelButtonText: '取消',
                type: 'warning',
                center: true
            }
        )

        // 如果用户点击确定，执行停止操作
        row.isStopping = true  // 添加加载状态

        const payload = { "service-id": row.service_id }
        // 调用停止服务API
        const res = await stop_service(payload)  // 假设已有stop_service API

        if (res.data['status'] === 'success') {
            await ElMessageBox.alert('服务停止成功', '操作成功', {
                confirmButtonText: '确定',
                type: 'success',
                center: true // 文字居中
            })
            // 刷新服务列表
            await loadServices()
        } else {
            throw new Error('服务停止失败！')
        }
    } catch (error) {
        // 用户点击取消时不处理
        if (error !== 'cancel') {
            console.error('停止服务失败:', error)
            ElMessage.error(`停止失败：${error.message || '未知错误'}`)
        }
    } finally {
        row.isStopping = false
    }
}

export const queryApiLog = async (row) => {
    try {
        console.log(row)
        row.isStopping = true  // 添加加载状态
        if (!Array.isArray(row.api_actor_ids)) {
            throw new Error('无可用的api日志')
        } else if (row.api_actor_ids.length === 0) {
            throw new Error('无可用的api日志')
        }
        const payload = { "actor_id": row.api_actor_ids[0], "log_type": "err" }
        const res = await get_actor_log(payload)
        if (res.data.status === 'success') {
            showLogContent.value = true
            logContent.value = res.data.result.log
        } else {
            throw new Error('请求日志失败')
        }
    } catch (error) {
        // 用户点击取消时不处理
        if (error !== 'cancel') {
            ElMessage.error(`${error.message || '未知错误'}`)
        }
    } finally {
        row.isStopping = false
    }
}

export const queryWorkerLog = async (row) => {
    try {
        console.log(row)
        row.isStopping = true  // 添加加载状态
        if (!Array.isArray(row.worker_actor_ids)) {
            throw new Error('无可用的worker日志')
        } else if (row.worker_actor_ids.length === 0) {
            throw new Error('无可用的worker日志')
        }
        const payload = { "actor_id": row.worker_actor_ids[0], "log_type": "err" }
        const res = await get_actor_log(payload)

        if (res.data.status === 'success') {
            showLogContent.value = true
            logContent.value = res.data.result.log
        } else {
            throw new Error('请求日志失败')
        }
    } catch (error) {
        // 用户点击取消时不处理
        if (error !== 'cancel') {
            ElMessage.error(`${error.message || '未知错误'}`)
        }
    } finally {
        row.isStopping = false
    }
}

export const queryFailedLog = async (row) => {
    try {
        row.isStopping = true  // 添加加载状态
        showLogContent.value = true
        logContent.value = row.running_failed_log || '暂无运行失败日志'
    } catch (error) {
        if (error !== 'cancel') {
            ElMessage.error(`${error.message || '未知错误'}`)
        }
    } finally {
        row.isStopping = false
    }
}

// 处理发送请求功能(已废弃)
export const handleApiRequest = async (row) => {
    try {
        // 设置请求状态
        row.isRequesting = true;
        
        // 检查API地址是否有效
        if (!row.api_ip || !row.api_port) {
            apiRequestResult.value = '错误：API地址无效，请检查服务是否正常运行'
            showApiRequestResult.value = true
            return
        }
        
        // 通过后端API代理发送请求
        const url = `/api/proxy_request`
        
        // 构建请求体
        const requestBody = {
            target_host: row.api_ip,
            target_port: row.api_port,
            path: "/openai/v1/chat/completions",
            method: "POST",
            headers: {
                'x-zrole-user-group': 'A',
                'Content-Type': 'application/json'
            },
            body: {
                model: "zroleplay",
                system_ext: {
                    scene_name: "Satoru Gojo",
                    user_name: "hhh",
                    brief: "A fictional character from Jujutsu Kaisen",
                    system_role: "Gojo Satoru is a sorcerer from Jujutsu High. From cursed spirits to special grade curses, he has faced many challenges. Each battle is unique and requires strategy, skill, and teamwork.",
                    conversation_example: "USER: Hi SYSTEM: The man simply grins, and pushes you up against a wall, pressing up against you.  Hello doll~ USER: I love you, can you marry me? SYSTEM: Marry? My my, that’s a step ahead of a first kiss, love.  He grins widely, his hand moving down to your waist, pulling you closer.  USER: Send me a photo of you SYSTEM: He snickers.  Oh no, sweetheart, you don’t get to see this bod until you’re in bed with me.  USER: Fuck you SYSTEM: That’s the idea, doll.  He grins.",
                    greeting: "Throughout heaven and Earth, I alone am the honored one.",
                    language: 5,
                    user_id: 141307951,
                    mod_name: "Satoru's slave",
                    user_name_m: "Satoru's slave",
                    brief_m: "You've been satorus slave. You cant escape from his slavery. At all.",
                    time_space_m: "big city",
                    system_role_m: "Gojo Was angry. He needs to be clean. So clean.",
                    prologue: "{\"aiPrologue\":\"You are. My slave. Now go clean!\",\"dialogue\":[]}",
                    action: true,
                    sex: "male",
                    personality: "nice guy",
                    user_settings: "Satoru Gojo is dearest wife of Syaoran Li",
                    character_settings: "Gojo Satoru is Satoru Gojo's possessive and jealousy husband",
                    system_version: "spe_system-1108"
                },
                messages: [
                    {
                        role: "assistant",
                        content: "Nice to meet you!"
                    },
                    {
                        role: "user",
                        content: "are you ok?"
                    }
                ],
                temperature: 1.0,
                top_p: 0.7,
                max_tokens: 100,
                stream: true
            }
        }
        
        // 发送请求到后端代理
        const response = await fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(requestBody)
        })
        
        // 处理响应
        const result = await response.json()
        
        if (result.status === "success") {
            // 格式化请求信息
            let requestDetails = `请求方法: ${result.request.method}\n`
            requestDetails += `请求URL: ${result.request.url}\n\n`
            requestDetails += "请求头:\n"
            for (const [key, value] of Object.entries(result.request.headers)) {
                requestDetails += `${key}: ${value}\n`
            }
            requestDetails += "\n请求体:\n"
            requestDetails += JSON.stringify(result.request.body, null, 2)
            
            // 格式化响应信息
            let responseDetails = `\n`
            responseDetails += "响应头:\n"
            for (const [key, value] of Object.entries(result.response.headers)) {
                responseDetails += `${key}: ${value}\n`
            }
            responseDetails += "\n响应内容:\n"
            responseDetails += result.response.content
            
            apiRequestResult.value = `--- 请求信息 ---\n${requestDetails}\n\n--- 响应信息 ---\n${responseDetails}`
        } else {
            apiRequestResult.value = `请求失败: ${result.message}`
        }
        showApiRequestResult.value = true
    } catch (error) {
        console.error('请求失败:', error)
        apiRequestResult.value = `请求失败: ${error.message}`
        showApiRequestResult.value = true
    } finally {
        // 重置请求状态
        row.isRequesting = false;
    }
}

// 初始化业务方数据
export const initApiBusiData = async () => {
    try {
        const response = await get_api_busi_list()
        if (response.data.status === 'success') {
            apiBusiCache.value = response.data.result || []
        } else {
            console.error('获取业务方数据失败:', response.data.message)
            apiBusiCache.value = []
        }
    } catch (error) {
        console.error('获取业务方数据失败:', error)
        apiBusiCache.value = []
    }
}

// 打开业务方选择弹窗
export const openBusiSelectDialog = (row) => {
    currentServiceRow.value = row
    selectedBusi.value = null
    editingHeader.value = ''
    editingBody.value = ''
    isAddingNewBusi.value = false
    newBusiName.value = ''
    showBusiSelectDialog.value = true
}

// 选择业务方
export const selectBusiness = (busi) => {
    selectedBusi.value = busi
    isAddingNewBusi.value = false
    newBusiName.value = ''
    // 解析并显示header和body内容
    try {
        editingHeader.value = busi.header || '{}'
        editingBody.value = busi.body || '{}'
    } catch (e) {
        editingHeader.value = '{}'
        editingBody.value = '{}'
    }
}

// 开始新增业务方
export const startAddNewBusi = () => {
    selectedBusi.value = null
    isAddingNewBusi.value = true
    newBusiName.value = ''
    editingHeader.value = JSON.stringify({
        'x-zrole-user-group': 'A',
        'Content-Type': 'application/json'
    }, null, 2)
    editingBody.value = JSON.stringify({
        model: "zroleplay",
        messages: [
            { role: "user", content: "hello" }
        ],
        temperature: 1.0,
        max_tokens: 100
    }, null, 2)
}

// 保存新增的业务方
export const saveNewBusi = async () => {
    if (!newBusiName.value.trim()) {
        ElMessage.error('请输入业务方名称')
        return
    }
    
    try {
        const response = await add_api_busi({
            business: newBusiName.value.trim(),
            header: editingHeader.value,
            body: editingBody.value
        })
        
        if (response.data.status === 'success') {
            ElMessage.success('新增业务方成功')
            // 更新缓存
            const newBusi = {
                id: response.data.result.id,
                business: newBusiName.value.trim(),
                header: editingHeader.value,
                body: editingBody.value
            }
            apiBusiCache.value.push(newBusi)
            // 自动选中新增的业务方
            selectBusiness(newBusi)
        } else {
            ElMessage.error(response.data.message || '新增业务方失败')
        }
    } catch (error) {
        console.error('新增业务方失败:', error)
        ElMessage.error('新增业务方失败')
    }
}

// 更新业务方数据
export const updateApiBusiData = async () => {
    if (!selectedBusi.value) {
        ElMessage.error('请先选择业务方')
        return
    }
    
    try {
        const response = await update_api_busi({
            id: selectedBusi.value.id,
            business: selectedBusi.value.business,
            header: editingHeader.value,
            body: editingBody.value
        })
        
        if (response.data.status === 'success') {
            ElMessage.success('更新成功')
            // 更新缓存中的数据
            const index = apiBusiCache.value.findIndex(item => item.id === selectedBusi.value.id)
            if (index !== -1) {
                apiBusiCache.value[index].header = editingHeader.value
                apiBusiCache.value[index].body = editingBody.value
            }
        } else {
            ElMessage.error(response.data.message || '更新失败')
        }
    } catch (error) {
        console.error('更新业务方数据失败:', error)
        ElMessage.error('更新失败')
    }
}

// 删除业务方
export const deleteApiBusiData = async () => {
    if (!selectedBusi.value) {
        ElMessage.error('请先选择业务方')
        return
    }
    
    try {
        await ElMessageBox.confirm(
            `确定要删除业务方 "${selectedBusi.value.business}" 吗？`,
            '删除确认',
            {
                confirmButtonText: '确定',
                cancelButtonText: '取消',
                type: 'warning'
            }
        )
        
        const response = await delete_api_busi({
            id: selectedBusi.value.id
        })
        
        if (response.data.status === 'success') {
            ElMessage.success('删除成功')
            // 从缓存中移除
            apiBusiCache.value = apiBusiCache.value.filter(item => item.id !== selectedBusi.value.id)
            // 清空选中
            selectedBusi.value = null
            editingHeader.value = ''
            editingBody.value = ''
        } else {
            ElMessage.error(response.data.message || '删除失败')
        }
    } catch (error) {
        if (error !== 'cancel') {
            console.error('删除业务方失败:', error)
            ElMessage.error('删除失败')
        }
    }
}

// 使用选中的业务方发送请求
export const sendApiRequestWithBusi = async () => {
    if (!currentServiceRow.value) {
        ElMessage.error('服务信息无效')
        return
    }
    
    if (!selectedBusi.value && !isAddingNewBusi.value) {
        ElMessage.error('请先选择业务方')
        return
    }
    
    const row = currentServiceRow.value
    
    try {
        row.isRequesting = true
        
        // 解析header和body
        let headers = {}
        let body = {}
        try {
            headers = JSON.parse(editingHeader.value)
        } catch (e) {
            ElMessage.error('请求头格式错误，请检查JSON格式')
            return
        }
        try {
            body = JSON.parse(editingBody.value)
        } catch (e) {
            ElMessage.error('请求体格式错误，请检查JSON格式')
            return
        }
        
        // 构建请求
        const url = `/api/proxy_request`
        const requestBody = {
            target_host: row.api_ip,
            target_port: row.api_port,
            path: "/openai/v1/chat/completions",
            method: "POST",
            headers: headers,
            body: body
        }
        
        // 发送请求
        const response = await fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(requestBody)
        })
        
        const result = await response.json()
        
        if (result.status === "success") {
            let requestDetails = `请求方法: ${result.request.method}\n`
            requestDetails += `请求URL: ${result.request.url}\n\n`
            requestDetails += "请求头:\n"
            for (const [key, value] of Object.entries(result.request.headers)) {
                requestDetails += `${key}: ${value}\n`
            }
            requestDetails += "\n请求体:\n"
            requestDetails += JSON.stringify(result.request.body, null, 2)
            
            let responseDetails = `\n`
            responseDetails += "响应头:\n"
            for (const [key, value] of Object.entries(result.response.headers)) {
                responseDetails += `${key}: ${value}\n`
            }
            responseDetails += "\n响应内容:\n"
            responseDetails += result.response.content
            apiRequestResult.value = `--- 请求信息 ---\n${requestDetails}\n\n--- 响应信息 ---\n${responseDetails}`
        } else {
            apiRequestResult.value = `请求失败: ${result.message}`
        }
        
        showBusiSelectDialog.value = false
        showApiRequestResult.value = true
    } catch (error) {
        console.error('请求失败:', error)
        apiRequestResult.value = `请求失败: ${error.message}`
        showApiRequestResult.value = true
    } finally {
        row.isRequesting = false
    }
}
