<template>
  <div class="page-container">
    <!-- 服务表格 -->
    <div class="table-section">
      <el-table :data="serviceList" border stripe>
        <el-table-column prop="service_id" label="服务ID" />
        <el-table-column prop="status" label="状态">
          <template #default="{ row }">
            <span :class="statusClass(row.status)">{{ statusText(row.status) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="Worker地址">
          <template #default="{ row }">
            {{ formatWorkerAddress(row.worker_ip, row.worker_port) }}
          </template>
        </el-table-column>
        <el-table-column label="API地址">
          <template #default="{ row }">
            {{ formatApiAddress(row.api_ip, row.api_port) }}
          </template>
        </el-table-column>
        <el-table-column prop="user_tag" label="用户tag">
          <template #default="{ row }">
            {{ row.user_tag }}
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { get_all_services } from '@/api/task.js'
import { statusText, statusClass, formatWorkerAddress, formatApiAddress } from '@/utils/handleForm/handleServiceForm'

const rawResult = ref([])
const serviceList = ref([])

// 异步获取服务数据
const getDate = async() => {
  try {
    const res = await get_all_services()
    if(res.data.status === 'success'){
      rawResult.value = res.data.result
    }else{
      console.error('API请求成功但状态失败:', res.data);
      // 可选：设置空值或错误提示
      rawResult.value = [];
      serviceList.value = [];
    }
  } catch (error) {
    console.error('请求失败:', error)
    rawResult.value = [];
    serviceList.value = [];
  }
  return true
}
// 页面加载时恢复缓存
onMounted(async () => {

  try {
    let res = await getDate()
     // 转换数据结构
    const servicesArray = Object.entries(rawResult.value).map(([service_id, serviceInfo]) => ({
      service_id,
      status: serviceInfo.status,
      worker_ip: serviceInfo.worker_ip,
      worker_port: serviceInfo.worker_port,
      api_ip: serviceInfo.api_ip,
      api_port: serviceInfo.api_port,
      user_tag: serviceInfo.user_tag
    }))

    serviceList.value = servicesArray.reverse()
  } catch (error) {
    console.error('加载服务列表失败:', error)
  }

})


</script>


<style>
.page-container {
  width: 1100px;
  height: 500px;
  padding: 20px;
}

.table-section {
  flex: 1;
}

.running-status {
  color: #67c23a;
  font-weight: 500;
}

.stopped-status {
  color: #f56c6c;
  font-weight: 500;
}

.initial-status {
  color: #909399;
  font-weight: 500;
}

.error-status {
  color: #e6a23c;
  font-weight: 500;
}

/* 表格单元格内容居中 */
.el-table .cell {
  text-align: center;
}
</style>