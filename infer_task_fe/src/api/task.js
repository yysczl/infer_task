import request from '@/utils/request'

// 提交job接口
export function submit_job(data, isAsync = false) {
  return request({
    url: `/api/submit_job?is_async=${isAsync ? '1' : '0'}`,
    method: 'post',
    data,
    timeout: 10000
  })
}

export function add_entry(data) {
  return request({
    url: '/api/add_entry',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function start_service(data) {
  return request({
    url: '/api/start_service?is_async=1',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function get_user_services(data) {
  return request({
    url: '/api/get_user_services',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function stop_service(data) {
  return request({
    url: '/api/stop_service',
    method: 'post',
    data,
    timeout: 100000
  })
}

export function get_all_services() {
  return request({
    url: '/api/get_all_services',
    method: 'get',
    timeout: 10000
  })
}

export function get_actor_log(data) {
  return request({
    url: '/api/actor_logs',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function get_user_jobs(data) {
  return request({
    url: '/api/get_user_jobs',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function remove_jobs_by_id(data) {
  return request({
    url: '/api/remove_jobs_by_id',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function cancel_job(data) {
  return request({
    url: '/api/cancel_job',
    method: 'post',
    data,
    timeout: 100000
  })
}

export function job_error_logs(data) {
  return request({
    url: '/api/job_error_logs',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function run_task(data) {
  return request({
    url: '/api/run_task',
    method: 'post',
    data
  })
}

// 获取Ray集群资源信息
export function get_ray_resources(params) {
  return request({
    url: '/api/ray_resources',
    method: 'get',
    params,
    timeout: 10000
  })
}

// 获取Job队列状态
export function get_job_queue_status() {
  return request({
    url: '/api/job_queue_status',
    method: 'get',
    timeout: 10000
  })
}

// 获取所有可用的 app_id 列表
export function get_stats_app_ids(data = {}) {
  return request({
    url: '/api/stats/app_ids',
    method: 'post',
    data,
    timeout: 10000
  })
}

// 根据 app_id 列表获取相关的 worker 列表
export function get_stats_workers(data) {
  return request({
    url: '/api/stats/workers',
    method: 'post',
    data,
    timeout: 10000
  })
}

// 获取用于可视化的统计数据
export function get_stats_visualization(data) {
  return request({
    url: '/api/stats/visualization',
    method: 'post',
    data,
    timeout: 10000
  })
}

// 业务方API相关接口
export function get_api_busi_list() {
  return request({
    url: '/api/api_busi/list',
    method: 'get',
    timeout: 10000
  })
}

export function add_api_busi(data) {
  return request({
    url: '/api/api_busi/add',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function update_api_busi(data) {
  return request({
    url: '/api/api_busi/update',
    method: 'post',
    data,
    timeout: 10000
  })
}

export function delete_api_busi(data) {
  return request({
    url: '/api/api_busi/delete',
    method: 'post',
    data,
    timeout: 10000
  })
}

// 手动触发每日统计数据处理
export function trigger_daily_stats(data) {
  return request({
    url: '/api/trigger_daily_stats',
    method: 'post',
    data
  })
}

export function proxy_request(data) {
  return request({
    url: '/api/proxy_request',
    method: 'post',
    data,
    timeout: 10000
  })
}
