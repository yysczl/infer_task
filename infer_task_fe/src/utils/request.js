import axios from 'axios'
import { ElMessage as Message } from 'element-plus' // 按需引入UI框架提示组件

// 创建axios实例
const service = axios.create({
  baseURL: '', // 读取环境变量
  timeout: 3600 * 60 * 1000
})

// 请求拦截器
service.interceptors.request.use(
  config => {
    // 可在此统一添加token等操作
    // config.headers['Authorization'] = getToken()
    return config
  },
  error => {
    return Promise.reject(error)
  }
)

// 响应拦截器
service.interceptors.response.use(
  response => {
    const res = response
    // 根据业务状态码自定义处理逻辑
    if (res.status !== 200) {
      Message.error(res.message || 'Error')
      return Promise.reject(new Error(res.message || 'Error'))
    } else {
      return res
    }
  },
  error => {
    // 统一错误处理
    Message.error(error.message || 'Request Error')
    return Promise.reject(error)
  }
)

export default service