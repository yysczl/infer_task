<template>
  <el-container class="app-container">
    <Sidebar />
    <el-container>
      <!-- <TopBar /> -->
      <router-view />
    </el-container>
    <GlobalSubmitLoader />
  </el-container>
</template>

<script setup>
import Sidebar from '@/components/Sidebar.vue'
import TopBar from '@/components/TopBar.vue'
import GlobalSubmitLoader from '@/components/GlobalSubmitLoader.vue'
</script>

<style scoped>
.app-container {
  min-height: 100vh;
  background: #f0f9ff;
}
</style>