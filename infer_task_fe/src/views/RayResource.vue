<template>
  <div class="resource-container">
    <div class="header">
      <h2>Ray 集群资源监控</h2>
      <el-button type="primary" @click="() => fetchResources('manual')" :loading="loading">刷新</el-button>
    </div>

    <!-- 资源展示 -->
    <el-card class="resource-card full-width-card">
      <template #header>
        <div class="card-header">
          <span>集群资源详情</span>
        </div>
      </template>
      
      <div v-if="resourceInfo && Object.keys(resourceInfo).length > 0" class="resources-container">
        <el-table :data="formatResources()" border>
          <el-table-column prop="resourceType" label="资源类型" min-width="150"></el-table-column>
          <el-table-column 
            v-for="ip in Object.keys(resourceInfo)" 
            :key="ip"
            :prop="ip"
            :label="ip"
            min-width="120">
          </el-table-column>
        </el-table>
      </div>
      
      <div v-else class="empty">
        暂无资源信息
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { get_ray_resources } from '@/api/task'
import { ElMessage } from 'element-plus'

const resourceInfo = ref(null)
const loading = ref(false)

// 定义需要显示的资源类型
const resourceTypes = [
  'num-gpus',
  'vllm-0141',
  'quantization_autofp8',
  'quantization_llmcompressor',
  'polyflow-evaluate',
  'cluster',
  'total-gpus'
]

// 格式化资源数据
const formatResources = () => {
  if (!resourceInfo.value) return []
  
  const ips = Object.keys(resourceInfo.value)
  
  return resourceTypes.map(resourceType => {
    const row = { resourceType }
    ips.forEach(ip => {
      row[ip] = resourceInfo.value[ip][resourceType] || 0
    })
    return row
  })
}

// 获取资源信息
const fetchResources = async (source = 'manual') => {
  // 确保source参数是字符串类型
  if (typeof source !== 'string') {
    source = 'manual';
  }
  
  try {
    loading.value = true
    const response = await get_ray_resources({ source })
    if (response.data.status === 'success') {
      resourceInfo.value = response.data.result
    } else {
      ElMessage.error('获取资源信息失败: ' + response.data.message)
    }
  } catch (error) {
    ElMessage.error('获取资源信息失败: ' + error.message)
  } finally {
    loading.value = false
  }
}

// 定时刷新数据
let refreshInterval = null

onMounted(() => {
  fetchResources('manual') // 首次加载使用手动刷新
  // 每300秒自动刷新一次
  refreshInterval = setInterval(() => fetchResources('auto'), 3000000)
})

// 组件卸载时清理定时器
// eslint-disable-next-line no-unused-vars
const beforeUnmount = () => {
  if (refreshInterval) {
    clearInterval(refreshInterval)
  }
}
</script>

<style scoped>
.resource-container {
  padding: 20px;
  width: 100%;
}

.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  width: 80%;
}

.header h2 {
  margin: 0;
}

.resource-card {
  margin-bottom: 20px;
}

.full-width-card {
  width: 80%;
  max-width: 100%;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.resources-container {
  overflow-x: auto;
}

.empty {
  text-align: center;
  padding: 40px 0;
  color: #909399;
}
</style>