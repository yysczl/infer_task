<template>
    <transition name="fade">
      <div 
        v-if="isSubmitting"
        class="global-submit-loader"
        :style="{ cursor: 'not-allowed' }"
      >
        <div class="loader-content">
          <el-icon class="loading-icon" :size="40">
            <Loading />
          </el-icon>
          <div class="loading-text">任务提交中，请勿操作页面...</div>
        </div>
      </div>
    </transition>
  </template>
  
  <script setup>
  import { Loading } from '@element-plus/icons-vue'
  import { useSubmitStore } from '@/stores/submitStore'
  
  const { isSubmitting } = useSubmitStore()
  </script>
  
  <style scoped>
  .global-submit-loader {
    position: fixed;
    top: 0;
    left: 0;
    width: 100vw;
    height: 100vh;
    background: rgba(255, 255, 255, 0.9);
    z-index: 9999;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  
  .loader-content {
    text-align: center;
    padding: 20px;
    background: #fff;
    border-radius: 4px;
    box-shadow: 0 2px 12px rgba(0,0,0,0.1);
  }
  
  .loading-icon {
    animation: rotating 2s linear infinite;
  }
  
  @keyframes rotating {
    from { transform: rotate(0deg); }
    to { transform: rotate(360deg); }
  }
  </style>