<template>
  <div class="page-container">
    <!-- 修改后的用户tag输入界面 -->
    <div v-if="!submitted" class="input-container">
      <h1 class="main-title">📋 任务状态</h1> <!-- 改为h1提升标题层级 -->
      <div class="tag-form">
        <h2 class="input-title">输入用户tag</h2> <!-- 添加独立标题 -->
        <el-input v-model="userTag" placeholder="请输入用户tag" class="large-input" @keyup.enter="handleSubmit" />
        <el-button type="primary" :disabled="!userTag" class="submit-btn" @click="handleSubmit">
          提交
        </el-button>
      </div>
    </div>

    <!-- 主界面 -->
    <div v-else class="main-interface">
      <h3>⚡ Job 状态面板
        <el-button type="primary" :loading="refreshing" @click="handleRefresh" icon="Refresh" size="small" style="margin-left: 15px;">
          刷新
        </el-button>
        <el-button type="info" :loading="queueStatusLoading" @click="showQueueStatus" size="small" style="margin-left: 10px;">
          查看等待队列
        </el-button>
      </h3>
      
      <!-- Job表格 -->
      <div class="table-section">
        <el-table :data="filteredJobs" border stripe>
          <el-table-column prop="job_id" label="Job ID" />
          <el-table-column prop="job_type" label="任务类型" />
          <el-table-column prop="status" label="状态" :width="100">
            <template #default="{ row }">
              <span :class="statusClass(row.status)">{{ statusText(row.status) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="elapsed_time" label="已运行时间" align="center" />
          <el-table-column label="执行进度" align="center">
            <template #default="{ row }">
              <div>
                <div>服务进度: {{ row.service_process }}%</div>
                <div>命令进度: {{ row.cmd_process }}%</div>
                <el-progress 
                  :percentage="row.service_process" 
                  :show-text="false" 
                  style="width: 100%; margin-top: 5px;"
                />
                <el-progress 
                  :percentage="row.cmd_process" 
                  :show-text="false" 
                  style="width: 100%; margin-top: 5px;"
                />
              </div>
            </template>
          </el-table-column>
          <el-table-column label="日志" width="100" align="center">
            <template #default="{ row }">
              <el-button type="primary" size="small" @click="showLogs(row)" :loading="row.isLogLoading" :disabled="row.status !== 4">查看日志</el-button>
            </template>
          </el-table-column>
          <el-table-column label="任务操作" width="120" align="center">
            <template #default="{ row }">
                <el-button 
                  :disabled="(row.status === 3)" 
                  type="danger" 
                  size="small" 
                  @click="cancelJob(row)"
                  style="margin-right: 10px;"
                  :loading="row.isStopping"
                >
                {{ row.status === 3 || row.status === 4 ? '删除任务' : '取消任务' }}
                </el-button>
            </template>
          </el-table-column>
          <el-table-column label="查看结果" width="120" align="center">
            <template #default="{ row }">
              <el-button type="primary" size="small" @click="viewResult(row)">
                查看结果
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>
    
        <!-- 队列状态弹窗 -->
    <el-dialog v-model="queueStatusDialogVisible" title="队列状态" width="500px" top="20vh">
      <div class="queue-status-container">
        <div class="queue-info-card">
          <div class="info-item">
            <div class="info-label">等待中Job数量</div>
            <div class="info-value waiting-count">{{ waitingJobsCount }}</div>
          </div>
          <div class="info-item">
            <div class="info-label">运行中Job数量</div>
            <div class="info-value running-count">{{ runningJobsCount }}</div>
          </div>
        </div>
      </div>
      <template #footer>
        <span class="dialog-footer">
          <el-button type="primary" @click="showQueueStatus" :loading="queueStatusLoading">刷新</el-button>
          <el-button @click="queueStatusDialogVisible = false">关闭</el-button>
        </span>
      </template>
    </el-dialog>

    <!-- 日志弹窗 -->
    <el-dialog v-model="logDialogVisible" title="Job日志" width="90%" top="5vh" :before-close="handleLogDialogClose">
      <div class="log-container" ref="logContainer">
        <div class="log-column" ref="apiLogColumn">
          <h4>API日志</h4>
          <pre class="log-content">{{ apiLog }}</pre>
          <div class="log-resizer" @mousedown="initResize($event, 'api')"></div>
        </div>
        <div class="log-column" ref="workerLogColumn">
          <h4>Worker日志</h4>
          <pre class="log-content">{{ workerLog }}</pre>
          <div class="log-resizer" @mousedown="initResize($event, 'worker')"></div>
        </div>
        <div class="log-column" ref="cmdLogColumn">
          <h4>Cmd日志</h4>
          <pre class="log-content">{{ cmdLog }}</pre>
        </div>
      </div>
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="logDialogVisible = false">关闭</el-button>
        </span>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessageBox, ElMessage } from 'element-plus'
import { get_user_jobs, remove_jobs_by_id, cancel_job, job_error_logs, get_job_queue_status } from '@/api/task'
import { userTag, submitted } from '@/utils/service.js'
import { useComparisonStore } from '@/stores/comparison'
import { useRouter } from 'vue-router'

const jobs = ref([])
const filteredJobs = ref([])
const refreshing = ref(false)
const comparisonStore = useComparisonStore()
const router = useRouter()

// 队列状态相关变量
const queueStatusDialogVisible = ref(false)
const queueStatusLoading = ref(false)
const waitingJobsCount = ref(0)
const runningJobsCount = ref(0)

// 日志弹窗相关变量
const logDialogVisible = ref(false)
const apiLog = ref('')
const workerLog = ref('')
const cmdLog = ref('')
const currentJobId = ref('')

// 添加在其他ref声明之后
const logContainer = ref(null)
const apiLogColumn = ref(null)
const workerLogColumn = ref(null)
const cmdLogColumn = ref(null)

// 添加拖拽功能相关变量
let isResizing = false
let currentResizer = null
let startX = 0
let startWidths = []

// 拖拽调整列宽功能
const initResize = (e, columnType) => {
  isResizing = true
  currentResizer = columnType
  startX = e.clientX
  
  // 获取当前各列的宽度
  startWidths = [
    apiLogColumn.value.offsetWidth,
    workerLogColumn.value.offsetWidth,
    cmdLogColumn.value.offsetWidth
  ]
  
  document.addEventListener('mousemove', resize)
  document.addEventListener('mouseup', stopResize)
}

const resize = (e) => {
  if (!isResizing) return
  
  const containerWidth = logContainer.value.offsetWidth
  const dx = e.clientX - startX
  
  // 计算各列当前宽度
  const currentApiWidth = apiLogColumn.value.offsetWidth
  const currentWorkerWidth = workerLogColumn.value.offsetWidth
  const currentCmdWidth = cmdLogColumn.value.offsetWidth
  
  // 最小宽度限制
  const minWidth = 100
  
  if (currentResizer === 'api') {
    // 调整API列宽度
    let newApiWidth = startWidths[0] + dx
    
    // 限制范围：最小100px，最大为容器宽度减去其他两列的最小宽度
    newApiWidth = Math.max(minWidth, Math.min(newApiWidth, containerWidth - 2 * minWidth))
    
    // 设置API列宽度
    apiLogColumn.value.style.flex = `0 0 ${newApiWidth}px`
    
    // 重新计算其他列的宽度
    const remainingWidth = containerWidth - newApiWidth
    const workerWidthPercent = (currentWorkerWidth / (currentWorkerWidth + currentCmdWidth)) * 100
    const cmdWidthPercent = (currentCmdWidth / (currentWorkerWidth + currentCmdWidth)) * 100
    
    workerLogColumn.value.style.flex = `${workerWidthPercent} ${workerWidthPercent} 0%`
    cmdLogColumn.value.style.flex = `${cmdWidthPercent} ${cmdWidthPercent} 0%`
    
  } else if (currentResizer === 'worker') {
    // 调整Worker列宽度
    let newWorkerWidth = startWidths[1] + dx
    
    // 限制范围：最小100px，最大为容器宽度减去其他两列的最小宽度
    newWorkerWidth = Math.max(minWidth, Math.min(newWorkerWidth, containerWidth - 2 * minWidth))
    
    // 设置Worker列宽度
    workerLogColumn.value.style.flex = `0 0 ${newWorkerWidth}px`
    
    // 重新计算其他列的宽度
    const remainingWidth = containerWidth - newWorkerWidth
    const apiWidthPercent = (currentApiWidth / (currentApiWidth + currentCmdWidth)) * 100
    const cmdWidthPercent = (currentCmdWidth / (currentApiWidth + currentCmdWidth)) * 100
    
    apiLogColumn.value.style.flex = `${apiWidthPercent} ${apiWidthPercent} 0%`
    cmdLogColumn.value.style.flex = `${cmdWidthPercent} ${cmdWidthPercent} 0%`
  }
}

const stopResize = () => {
  isResizing = false
  currentResizer = null
  document.removeEventListener('mousemove', resize)
  document.removeEventListener('mouseup', stopResize)
}


// 页面加载时恢复缓存
onMounted(() => {
  const savedTag = sessionStorage.getItem('serviceUserTag')
  if (savedTag) {
    userTag.value = savedTag
    submitted.value = true
    loadJobs()
  }
})

const handleSubmit = () => {
  if (userTag.value) {
    sessionStorage.setItem('serviceUserTag', userTag.value)
    submitted.value = true
    loadJobs()
  }
}

const handleRefresh = () => {
  loadJobs()
}

const loadJobs = async () => {
  try {
    refreshing.value = true
    const res = await get_user_jobs({ "user-tag": userTag.value })
    if (res.data.status === 'success') {
      jobs.value = res.data.result.reverse()
      filteredJobs.value = jobs.value
    } else {
      throw new Error(res.data.result || '获取Job信息失败')
    }
  } catch (error) {
    ElMessageBox.alert(
      `<div style="line-height: 1.6;">${error.message}</div>`,
      '获取失败',
      {
        confirmButtonText: '确定',
        type: 'error',
        dangerouslyUseHTMLString: true
      }
    )
  } finally {
    refreshing.value = false
  }
}

const statusText = (status) => {
  const statusMap = {
    0: '初始化',
    1: '运行中',
    2: '取消',
    3: '已完成',
    4: '失败',
    5: '排队中'
  }
  return statusMap[status] || status
}

const statusClass = (status) => {
  const classMap = {
    1: 'status-running',
    2: 'status-canceled',
    3: 'status-finished',
    4: 'status-failed',
    5: 'status-pending',
  }
  return classMap[status] || ''
}

const viewResult = async (row) => {
  // 检查row的status是否为finished且results有数据
  if (row.status === 3 && row.results) {
    // 有结果数据时，先调用remove_jobs_by_id接口，然后跳转到比较页面
    try {
      await remove_jobs_by_id({ "job-id": row.job_id })
    } catch (error) {
      ElMessageBox.alert(
        `<div style="line-height: 1.6;">调用接口失败: ${error.message}</div>`,
        '错误',
        {
          confirmButtonText: '确定',
          type: 'error',
          dangerouslyUseHTMLString: true
        }
      )
    }
    comparisonStore.setJobResult(row.results)
    router.push({ name: 'Comparison' })
  } else {
    // 没有结果数据时显示详细信息
    let message = `Job ID: ${row.job_id}<br>Job状态: ${statusText(row.status)}`
    if (row.status === 4) {
      message += '<br>请查看日志后，点击“取消任务按钮”删除任务记录'
    }
    ElMessageBox.alert(
      message,
      'Job详情',
      {
        confirmButtonText: '确定',
        dangerouslyUseHTMLString: true
      }
    )
  }
}

const cancelJob = async (row) => {
  try {
    // 显示确认对话框
    await ElMessageBox.confirm(
      `确定要取消任务 ${row.job_id} 吗？`,
      '取消任务确认',
      {
        confirmButtonText: '是',
        cancelButtonText: '否',
        type: 'warning',
        center: true
      }
    )

    // 如果用户点击确定，执行取消操作
    row.isStopping = true  // 添加加载状态

    const payload = { "job-id": row.job_id }
    // 调用取消任务API
    const res = await cancel_job(payload)

    if (res.data.status === 'success') {
      await ElMessageBox.alert('任务取消成功', '操作成功', {
        confirmButtonText: '确定',
        type: 'success',
        center: true // 文字居中
      })
      // 刷新任务列表
      await loadJobs()
    } else {
      throw new Error(res.data.result || '取消任务失败')
    }
  } catch (error) {
    // 用户点击取消时不处理
    if (error !== 'cancel') {
      console.error('取消任务失败:', error)
      ElMessage.error(`取消失败：${error.message || '未知错误'}`)
    }
  } finally {
    row.isStopping = false
  }
}

// UTF-8解码函数，使用TextDecoder处理多语言字符
const decodeUTF8Text = (text) => {
  if (!text) return text;
  try {
    // 如果TextDecoder可用，使用它来解码UTF-8文本
    if (typeof TextDecoder !== 'undefined') {
      const encoder = new TextEncoder();
      const data = encoder.encode(text);
      const decoder = new TextDecoder('utf-8');
      return decoder.decode(data);
    }
    // 如果TextDecoder不可用，返回原始文本
    return text;
  } catch (e) {
    // 如果解码失败，返回原始文本
    console.warn('UTF-8解码失败，使用原始文本:', e);
    return text;
  }
};

// 显示日志弹窗
const showLogs = async (row) => {
  currentJobId.value = row.job_id
  apiLog.value = '加载中...'
  workerLog.value = '加载中...'
  cmdLog.value = '加载中...'
  logDialogVisible.value = true
  
  try {
    row.isLogLoading = true // 添加加载状态
    const res = await job_error_logs({ "job-id": row.job_id, "error_actors": row.error_actors})
    if (res.data.status === 'success') {
      // 使用UTF-8解码处理日志内容 
      apiLog.value = res.data.result.api ? decodeUTF8Text(res.data.result.api) : '暂无日志'
      workerLog.value = res.data.result.worker ? decodeUTF8Text(res.data.result.worker) : '暂无日志'
      cmdLog.value = res.data.result.cmd ? decodeUTF8Text(res.data.result.cmd) : '暂无日志'
    } else {
      const errorMsg = res.data.result
      apiLog.value = errorMsg
      workerLog.value = errorMsg
      cmdLog.value = errorMsg
    }
  } catch (error) {
    console.error('获取日志失败:', error)
    const errorMsg = '获取日志失败: ' + (error.message || '未知错误')
    apiLog.value = errorMsg
    workerLog.value = errorMsg
    cmdLog.value = errorMsg
  } finally {
    row.isLogLoading = false // 清除加载状态
  }
}

// 关闭日志弹窗
const handleLogDialogClose = (done) => {
  currentJobId.value = ''
  apiLog.value = ''
  workerLog.value = ''
  cmdLog.value = ''
  done()
}

// 查看队列状态
const showQueueStatus = async () => {
  try {
    queueStatusLoading.value = true
    queueStatusDialogVisible.value = true
    const res = await get_job_queue_status()
    if (res.data.status === 'success') {
      const result = res.data.result
      // 直接获取后端返回的两个字段
      waitingJobsCount.value = result.waiting_jobs_count || 0
      runningJobsCount.value = result.running_jobs_count || 0
    } else {
      throw new Error(res.data.message || '获取队列状态失败')
    }
  } catch (error) {
    ElMessage.error(`获取队列状态失败：${error.message || '未知错误'}`)
  } finally {
    queueStatusLoading.value = false
  }
}

</script>

<style lang="scss" scoped>
@import "@/styles/StartService.scss";

.status-running {
  color: #409eff;
  font-weight: bold;
}

.status-finished {
  color: #67c23a;
  font-weight: bold;
}

.status-failed {
  color: #f56c6c;
  font-weight: bold;
}

.status-canceled {
  color: #e6a23c;
  font-weight: bold;
}

.status-pending {
  color:rgb(247, 231, 0);
  font-weight: bold;
}

.queue-status-container {
  padding: 20px 0;
}

.queue-info-card {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.info-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 20px;
  background-color: #f5f7fa;
  border-radius: 8px;
  border-left: 4px solid #409eff;
}

.info-label {
  font-size: 16px;
  color: #606266;
  font-weight: 500;
}

.info-value {
  font-size: 32px;
  font-weight: bold;
}

.waiting-count {
  color: #e6a23c;
}

.running-count {
  color: #409eff;
}

.log-container {
  display: flex;
  height: 60vh;
  gap: 20px;
}

.log-column {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 100px;
  position: relative;
}

.log-column h4 {
  margin: 0 0 10px 0;
  text-align: center;
}

.log-resizer {
  width: 5px;
  height: 100%;
  background: #ccc;
  cursor: col-resize;
  position: absolute;
  right: -2.5px;
  top: 0;
  z-index: 10;
  opacity: 0;
  transition: opacity 0.2s;
}

.log-resizer:hover {
  opacity: 1;
}

.log-column:hover .log-resizer {
  opacity: 1;
}

.log-content {
  flex: 1;
  background-color: #f5f5f5;
  padding: 10px;
  border-radius: 4px;
  overflow: auto;
  white-space: pre-wrap;
  word-wrap: break-word;
  word-break: break-all;
  font-family: monospace;
  font-size: 12px;
  line-height: 1.4;
}
</style>