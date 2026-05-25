
// 转换函数
export function transformWorkerResources(data) {
    if (!data || typeof data !== 'object') return { 'worker-resources': {} };
    
    const workerResources = {};
    
    // 处理 vllm 资源
    const vllmVersion = data['vllm-resource']?.['vllm-version'];
    const vllmNums = data['vllm-resource']?.['vllm-nums'];
    if (vllmVersion?.trim() && vllmNums?.toString().trim()) {
        workerResources[vllmVersion] = vllmNums;
    }
    
    // 处理 gpu 资源
    const gpuType = data['gpu-resource']?.['gpu-type'];
    const gpuNums = data['gpu-resource']?.['gpu-nums'];
    if (gpuType?.trim() && gpuNums?.toString().trim()) {
        workerResources[gpuType] = gpuNums;
    }
    
    return workerResources;
}

export function transformApiEnv(data) {
    if (!data || typeof data !== 'object') return { 'api-env': {} };
    
    const apiEnv = {};
    const path = data['PYTHONPATH']?.['PYTHONPATH'];
    if (path?.toString().trim()) {
        apiEnv['PYTHONPATH'] = path;
    }
    return apiEnv
}

export function transformConfig(data) {
    if (!data || typeof data !== 'object') return data;
    return convertStringBools(data)
}

function convertStringBools(obj) {
    if (Array.isArray(obj)) {
        return obj.map(convertStringBools);
    } else if (obj && typeof obj === "object") {
        const result = {};
        for (let key in obj) {
            if (typeof key === "string" && key === "cache_requests") {
                result[key] = obj[key]
            } else {
                result[key] = convertStringBools(obj[key]);
            }
        }
        return result;
    } else if (typeof obj === "string" && obj !== "cache_requests") {
        if (obj.trim().toLowerCase() === "true") return true;
        if (obj.trim().toLowerCase() === "false") return false;
    }
    return obj;
}