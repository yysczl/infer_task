<template>
  <el-menu :default-active="activeMenu" router class="sidebar-menu" :collapse="false">
    <!-- 修改父菜单index与路由路径一致 -->
    <el-menu-item index="/resource">
      <el-icon>
        <List />
      </el-icon>
      <span>Ray 集群资源监控</span>
    </el-menu-item>
    <el-sub-menu index="/deployment">
      <template #title>
        <el-icon>
          <Operation />
        </el-icon>
        <span>模型任务部署</span>
      </template>
      <el-menu-item index="/deployment/start">
        <el-icon>
          <VideoPlay />
        </el-icon>
        启动服务
      </el-menu-item>
      <el-menu-item index="/deployment/status">
        <el-icon>
          <Monitor />
        </el-icon>
        查看服务状况
      </el-menu-item>
      <el-menu-item index="/deployment/execute">
        <el-icon>
          <Cpu />
        </el-icon>
        执行Job
      </el-menu-item>
      <el-menu-item index="/deployment/jobs">
        <el-icon>
          <Document />
        </el-icon>
        Job状态
      </el-menu-item>
      <el-menu-item index="/deployment/custom_task">
        <el-icon>
          <Edit />
        </el-icon>
        执行任务
      </el-menu-item>
    </el-sub-menu>
    <el-menu-item index="/comparison">
      <el-icon>
        <TrendCharts />
      </el-icon>
      <span>结果对比</span>
    </el-menu-item>
    <el-menu-item index="/stats">
      <el-icon>
        <DataAnalysis />
      </el-icon>
      <span>线上模型数据</span>
    </el-menu-item>
    <el-menu-item index="/about">
      <el-icon>
        <InfoFilled />
      </el-icon>
      <span>Ray相关服务</span>
    </el-menu-item>
  </el-menu>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import {
  Operation,
  VideoPlay,
  Monitor,
  Cpu,
  List,
  TrendCharts,
  InfoFilled,
  Document,
  Edit,
  DataAnalysis
} from '@element-plus/icons-vue'

const route = useRoute()

// 动态计算激活菜单
const activeMenu = computed(() => {
  // 处理带参数的路由（如果有）
  if (route.meta?.activeMenu) {
    return route.meta.activeMenu
  }
  return route.path
})
</script>