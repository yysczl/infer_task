import { useSubmitStore } from '@/stores/submitStore'
import { useComparisonStore } from '@/stores/comparison'
import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

const constantRoutes = [
  // 设置默认页面跳转，用户访问网站根目录时会自动跳转到这个页面。
  {
    path: '/',
    redirect: '/resource'
  },
  {
    path: '/deployment',
    redirect: '/deployment/start',
    children: [
      {
        path: 'start',
        component: () => import('@/views/deployment/StartService.vue'),
        meta: {
          title: '启动服务'
        }
      },
      {
        path: 'status',
        component: () => import('@/views/deployment/ServiceStatus.vue'),
        meta: {
          title: '服务状态'
        }
      },
      {
        path: 'execute',
        component: () => import('@/views/deployment/ExecuteTask.vue'),
        meta: {
          title: '执行Job'
        }
      },
      {
        path: 'jobs',
        component: () => import('@/views/deployment/UserJobStatus.vue'),
        meta: {
          title: 'Job状态'
        }
      },
      {
        path: 'custom_task',
        component: () => import('@/views/deployment/CustomTask.vue'),
        meta: {
          title: '执行任务'
        }
      }
    ]
  },
  {
    name: 'RayResource',
    path: '/resource',
    component: () => import('@/views/RayResource.vue'),
    meta: {
      title: 'Ray资源监控'
    }
  },
  {
    name: 'Comparison',
    path: '/comparison',
    component: () => import('@/views/Comparison.vue'),
    meta: {
      requiresUnsavedCheck: true, // 添加路由元信息
      title: '结果对比'
    }
  },
  {
    path: '/about',
    component: () => import('@/views/About.vue'),
    meta: {
      title: '相关服务'
    }
  },
  {
    name: 'StatsVisualization',
    path: '/stats',
    component: () => import('@/views/StatsVisualization.vue'),
    meta: {
      title: '线上模型数据'
    }
  }
  // 可以添加更多路由...
]

const router = createRouter({
  history: createWebHistory(),
  routes: constantRoutes,
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) {
      return savedPosition
    }
    return { top: 0 }
  },
})

// 全局路由守卫
router.beforeEach(async (to, from, next) => {
  // 设置页面标题
  if (to.meta.title) {
    document.title = to.meta.title
  }

  // 检查任务提交状态
  const submitStore = useSubmitStore()
  if (submitStore.isSubmitting) {
    ElMessage.warning('任务提交中，请稍后再操作')
    return next(false)
  }

  // 检查未保存的对比数据
  const comparisonStore = useComparisonStore()
  if (from.meta.requiresUnsavedCheck && comparisonStore.shouldConfirm) {
    try {
      await ElMessageBox.confirm(
        '当前页面有未保存的对比结果，确定要离开吗？',
        '离开确认',
        {
          confirmButtonText: '确定',
          cancelButtonText: '取消',
          type: 'warning'
        }
      )
      comparisonStore.clearJobResult()
    } catch {
      return next(false)
    }
  }

  next()
})

router.beforeEach((to, from, next) => {
  const submitStore = useSubmitStore()
  if (submitStore.isSubmitting) {
    ElMessage.warning('任务提交中，请稍后再操作')
    next(false)
  } else {
    next()
  }
})

export default router