<template>
  <div v-if="isDemoMode" class="demo-banner">
    <el-tag type="warning" effect="dark" round>演示模式</el-tag>
    <span>数据仅保存在当前浏览器</span>
    <el-button size="small" link type="primary" @click="handleReset">重置数据</el-button>
  </div>
</template>

<script setup>
import { ElMessageBox } from 'element-plus'
import { isDemoMode } from '@/config/runtime'
import { resetMockState } from '@/mocks/adapter'

const handleReset = async () => {
  try {
    await ElMessageBox.confirm(
      '确定恢复全部初始演示数据吗？当前浏览器中的演示操作会被清空。',
      '重置演示数据',
      {
        confirmButtonText: '重置',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )
    resetMockState()
    window.location.reload()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') console.error(error)
  }
}
</script>

<style scoped>
.demo-banner {
  position: fixed;
  top: 14px;
  right: 18px;
  z-index: 3000;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  color: #5f4b20;
  font-size: 13px;
  background: rgba(255, 251, 230, 0.96);
  border: 1px solid #f3d19e;
  border-radius: 10px;
  box-shadow: 0 6px 20px rgba(96, 72, 24, 0.12);
  backdrop-filter: blur(8px);
}

@media (max-width: 900px) {
  .demo-banner span {
    display: none;
  }
}
</style>
