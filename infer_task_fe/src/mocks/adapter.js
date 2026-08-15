import { createDemoComparisonResult, createInitialMockState } from './data'
import { demoUserTag, mockDelay } from '@/config/runtime'

const STORAGE_KEY = 'infer-task-demo-state-v1'

const clone = (value) => JSON.parse(JSON.stringify(value))

const loadState = () => {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    if (saved) {
      const parsed = JSON.parse(saved)
      if (parsed?.version === 1 && parsed.demoUserTag === demoUserTag) return parsed
    }
  } catch (error) {
    console.warn('无法读取 Mock 数据，将使用初始数据：', error)
  }
  const initialState = createInitialMockState(demoUserTag)
  saveState(initialState)
  return initialState
}

const saveState = (state) => {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch (error) {
    console.warn('无法保存 Mock 数据：', error)
  }
}

export const resetMockState = () => {
  window.localStorage.removeItem(STORAGE_KEY)
}

const parseData = (data) => {
  if (!data) return {}
  if (typeof data === 'string') {
    try {
      return JSON.parse(data)
    } catch {
      return {}
    }
  }
  return data
}

const createResponse = (config, data, status = 200) => ({
  data,
  status,
  statusText: status === 200 ? 'OK' : 'Not Found',
  headers: { 'content-type': 'application/json' },
  config,
  request: { mocked: true }
})

const success = (result = null, message = '操作成功') => ({
  status: 'success',
  result,
  message
})

const formatDate = (date) => {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return Number(`${year}${month}${day}`)
}

const createStats = (payload) => {
  const selectedAppIds = payload.app_ids?.length ? payload.app_ids : ['zrole-chat-prod']
  const appFactor = Math.max(1, selectedAppIds.length)
  const workers = ['vllm-worker-a100-01', 'vllm-worker-a100-02', 'vllm-worker-4090-01']
  const stats = []

  for (let dayOffset = 13; dayOffset >= 0; dayOffset -= 1) {
    const date = new Date()
    date.setHours(0, 0, 0, 0)
    date.setDate(date.getDate() - dayOffset)
    const dt = formatDate(date)
    if (payload.start_dt && dt < Number(payload.start_dt)) continue
    if (payload.end_dt && dt > Number(payload.end_dt)) continue

    workers.forEach((worker, index) => {
      stats.push({
        dt,
        serv_worker: worker,
        prompt_tokens_len: Math.round(640 + index * 115 + (13 - dayOffset) * 9 + Math.sin(dayOffset + index) * 28),
        output_tokens_len: Math.round(118 + index * 21 + (13 - dayOffset) * 2 + Math.cos(dayOffset + index) * 8),
        total_requests: Math.round((12800 + index * 3100 + (13 - dayOffset) * 420) * appFactor)
      })
    })
  }
  return stats
}

const updateDynamicItems = (state) => {
  const now = Date.now()
  Object.values(state.services).forEach((service) => {
    if (service.demo_created_at && service.status === 0 && now - service.demo_created_at > 3000) {
      service.status = 1
      service.api_ip = service.api_ip || '10.24.18.99'
      service.worker_ip = service.worker_ip || '10.24.18.99'
    }
  })

  state.jobs.forEach((job) => {
    if (!job.demo_created_at || ![1, 5].includes(job.status)) return
    const elapsed = now - job.demo_created_at
    if (elapsed > 8000) {
      job.status = 3
      job.elapsed_time = '00:00:08'
      job.service_process = 100
      job.cmd_process = 100
      job.results = createDemoComparisonResult()
    } else if (elapsed > 3000) {
      job.status = 1
      job.elapsed_time = '00:00:03'
      job.service_process = 70
      job.cmd_process = 35
    }
  })
}

const routeRequest = (config) => {
  const url = new URL(config.url, 'https://demo.infer-task.local')
  const path = url.pathname
  const payload = parseData(config.data)
  const state = loadState()
  updateDynamicItems(state)

  if (path === '/api/ray_resources') {
    return success({
      '10.24.18.21': { 'num-gpus': 8, 'vllm-0141': 2, quantization_autofp8: 1, quantization_llmcompressor: 0, 'polyflow-evaluate': 1, cluster: 1, 'total-gpus': 8 },
      '10.24.18.34': { 'num-gpus': 4, 'vllm-0141': 1, quantization_autofp8: 0, quantization_llmcompressor: 1, 'polyflow-evaluate': 0, cluster: 1, 'total-gpus': 4 },
      '10.24.18.50': { 'num-gpus': 8, 'vllm-0141': 3, quantization_autofp8: 1, quantization_llmcompressor: 1, 'polyflow-evaluate': 2, cluster: 1, 'total-gpus': 8 }
    })
  }

  if (path === '/api/get_all_services') return success(clone(state.services))

  if (path === '/api/get_user_services') {
    const userTag = payload['user-tag']
    const services = Object.fromEntries(
      Object.entries(state.services).filter(([, service]) => !userTag || service.user_tag === userTag)
    )
    saveState(state)
    return success(clone(services))
  }

  if (path === '/api/start_service') {
    const suffix = String(Date.now()).slice(-6)
    const serviceId = `svc-demo-${suffix}`
    state.services[serviceId] = {
      status: 0,
      worker_ip: '',
      worker_port: payload['vllm-worker']?.port || payload['worker-port'] || 8100,
      api_ip: '',
      api_port: payload['vllm-api']?.port || payload['api-port'] || 8000,
      user_tag: payload['user-tag'] || demoUserTag,
      res_time: (payload.close_time || 24) * 3600,
      description: payload.description || '新建的演示服务',
      api_actor_ids: [`actor-api-${suffix}`],
      worker_actor_ids: [`actor-worker-${suffix}`],
      error_message: '',
      demo_created_at: Date.now()
    }
    saveState(state)
    return success({ service_id: serviceId }, '服务已进入启动队列')
  }

  if (path === '/api/stop_service') {
    const service = state.services[payload['service-id']]
    if (service) service.status = 2
    saveState(state)
    return success({ service_id: payload['service-id'] }, '服务已停止')
  }

  if (path === '/api/actor_logs') {
    return success({
      log: `[demo] actor=${payload.actor_id || 'unknown'}\nINFO  Mock actor started successfully\nINFO  Model weights loaded\nINFO  Server is ready to accept requests`
    })
  }

  if (path === '/api/get_user_jobs') {
    const userTag = payload['user-tag']
    const jobs = state.jobs.filter((job) => !userTag || job.user_tag === userTag)
    saveState(state)
    return success(clone(jobs))
  }

  if (path === '/api/submit_job' || path === '/api/run_task') {
    const suffix = String(Date.now()).slice(-6)
    const job = {
      job_id: `job-demo-${suffix}`,
      job_type: payload['job-type'] || payload['task-type'] || 'custom_task',
      status: 5,
      elapsed_time: '00:00:00',
      service_process: 0,
      cmd_process: 0,
      user_tag: payload['user-tag'] || demoUserTag,
      error_actors: [],
      results: null,
      demo_created_at: Date.now()
    }
    state.jobs.push(job)
    saveState(state)
    return success({ job_id: job.job_id }, '任务已提交到演示队列')
  }

  if (path === '/api/remove_jobs_by_id') {
    state.jobs = state.jobs.filter((job) => job.job_id !== payload['job-id'])
    saveState(state)
    return success(null, '任务记录已移除')
  }

  if (path === '/api/cancel_job') {
    const jobIndex = state.jobs.findIndex((job) => job.job_id === payload['job-id'])
    if (jobIndex >= 0) {
      if (state.jobs[jobIndex].status === 4) state.jobs.splice(jobIndex, 1)
      else state.jobs[jobIndex].status = 2
    }
    saveState(state)
    return success(null, '任务已取消')
  }

  if (path === '/api/job_error_logs') {
    return success({
      api: '[demo api] ERROR Request pipeline stopped because the worker became unavailable.',
      worker: '[demo worker] CUDA out of memory while allocating KV cache blocks.\nSuggestion: lower gpu-memory-utilization.',
      cmd: '[demo cmd] Worker exited with status code 1.'
    })
  }

  if (path === '/api/job_queue_status') {
    return success({
      waiting_jobs_count: state.jobs.filter((job) => job.status === 5).length,
      running_jobs_count: state.jobs.filter((job) => job.status === 1).length
    })
  }

  if (path === '/api/add_entry') {
    state.savedPerformances.push({ ...payload, saved_at: new Date().toISOString() })
    saveState(state)
    return success({ id: state.savedPerformances.length }, '性能结果已保存')
  }

  if (path === '/api/stats/app_ids') {
    const appIds = payload.source === 'zlm'
      ? ['zlm-chat-prod', 'zlm-reasoning-canary', 'zlm-api-demo']
      : ['zrole-chat-prod', 'zrole-story-prod', 'zrole-api-demo']
    return success(appIds)
  }

  if (path === '/api/stats/workers') {
    return success(['vllm-worker-a100-01', 'vllm-worker-a100-02', 'vllm-worker-4090-01'])
  }

  if (path === '/api/stats/visualization') return success(createStats(payload))

  if (path === '/api/trigger_daily_stats') {
    return success({ status: 'success', msg: `${payload.date_str} 的演示统计数据已生成` })
  }

  if (path === '/api/api_busi/list') return success(clone(state.apiBusinesses))

  if (path === '/api/api_busi/add') {
    const nextId = Math.max(0, ...state.apiBusinesses.map((item) => Number(item.id))) + 1
    const item = { id: nextId, ...payload }
    state.apiBusinesses.push(item)
    saveState(state)
    return success({ id: nextId })
  }

  if (path === '/api/api_busi/update') {
    const index = state.apiBusinesses.findIndex((item) => item.id === payload.id)
    if (index >= 0) state.apiBusinesses[index] = { ...state.apiBusinesses[index], ...payload }
    saveState(state)
    return success(null, '业务配置已更新')
  }

  if (path === '/api/api_busi/delete') {
    state.apiBusinesses = state.apiBusinesses.filter((item) => item.id !== payload.id)
    saveState(state)
    return success(null, '业务配置已删除')
  }

  if (path === '/api/proxy_request') {
    const responseBody = {
      id: `chatcmpl-demo-${String(Date.now()).slice(-6)}`,
      object: 'chat.completion',
      model: payload.body?.model || 'demo-model',
      choices: [{
        index: 0,
        message: {
          role: 'assistant',
          content: '这是一个完全由前端 Mock 返回的演示响应。你可以继续编辑请求头和请求体来展示交互流程。'
        },
        finish_reason: 'stop'
      }]
    }
    return {
      status: 'success',
      request: {
        method: payload.method || 'POST',
        url: `http://${payload.target_host}:${payload.target_port}${payload.path}`,
        headers: payload.headers || {},
        body: payload.body || {}
      },
      response: {
        headers: { 'content-type': 'application/json', 'x-infer-task-demo': 'true' },
        content: JSON.stringify(responseBody, null, 2)
      }
    }
  }

  return {
    status: 'failed',
    result: null,
    message: `演示模式尚未实现接口：${path}`
  }
}

export const mockAdapter = async (config) => {
  const data = routeRequest(config)
  if (mockDelay > 0) {
    await new Promise((resolve) => window.setTimeout(resolve, mockDelay))
  }
  return createResponse(config, data)
}
