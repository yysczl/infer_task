<template>
  <el-container class="app-container">
    <Sidebar />
    <el-container>
      <!-- <TopBar /> -->
      <router-view />
    </el-container>
    <DemoModeBanner />
    <GlobalSubmitLoader />
  </el-container>
</template>

<script setup>
import Sidebar from '@/components/Sidebar.vue'
import GlobalSubmitLoader from '@/components/GlobalSubmitLoader.vue'
import DemoModeBanner from '@/components/DemoModeBanner.vue'
</script>

<style scoped>
.app-container {
  min-height: 100vh;
  background: #f0f9ff;
}
</style>
