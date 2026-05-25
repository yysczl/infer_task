<template>
  <div class="stats-container">
    <div class="header">
      <h2>daily stats</h2>
    </div>

    <!-- 筛选条件 -->
    <el-card class="filter-card">
      <template #header>
        <div class="card-header">
          <span>筛选条件</span>
        </div>
      </template>
      
      <el-form :inline="true" class="filter-form">
        <el-form-item label="数据源">
          <el-select
            v-model="selectedSource"
            placeholder="请选择数据源"
            style="width: 150px"
            @change="handleSourceChange"
          >
            <el-option label="zrole" value="zrole" />
            <el-option label="zlm" value="zlm" />
          </el-select>
        </el-form-item>
        
        <el-form-item label="App ID">
          <div class="app-id-selector">
            <el-select
              v-model="selectedAppIds"
              multiple
              collapse-tags
              collapse-tags-tooltip
              placeholder="请选择 App ID"
              style="width: 400px"
              @change="handleAppIdChange"
            >
              <el-option
                v-for="appId in appIdList"
                :key="appId"
                :label="appId"
                :value="appId"
              />
            </el-select>
            <div class="app-id-actions">
              <el-button type="primary" link @click="selectAllAppIds">全选</el-button>
              <el-divider direction="vertical" />
              <el-button type="primary" link @click="clearAllAppIds">取消全选</el-button>
            </div>
          </div>
        </el-form-item>
        
        <el-form-item label="日期范围">
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYYMMDD"
            style="width: 280px"
            @change="handleDateRangeChange"
          />
        </el-form-item>
        
        <el-form-item label="快捷选择">
          <el-radio-group v-model="dateRangeType" @change="handleDateRangeTypeChange">
            <el-radio-button label="recent3">近3天</el-radio-button>
            <el-radio-button label="recent7">近7天</el-radio-button>
            <el-radio-button label="recent30">近一个月</el-radio-button>
            <el-radio-button label="recent90">近三个月</el-radio-button>
            <el-radio-button label="custom">自定义</el-radio-button>
          </el-radio-group>
        </el-form-item>
        
        <el-form-item>
          <el-button type="primary" @click="fetchVisualizationData" :loading="loading">
            查询
          </el-button>
          <el-button @click="resetFilters">重置</el-button>
        </el-form-item>
      </el-form>
      
      <div class="selection-tips" v-if="selectedAppIds.length > 1">
        <el-alert
          title="多选模式提示"
          type="info"
          :closable="false"
          description="选择多个 App ID 时，相同 Worker 的数据将会自动聚合计算（加权平均）"
          show-icon
        />
      </div>

            <!-- 新增：手动触发每日统计数据处理 -->
      <el-divider />
      <el-form :inline="true" class="trigger-form">
        <el-form-item label="手动获取数据">
          <el-date-picker
            v-model="triggerDate"
            type="date"
            placeholder="选择日期"
            value-format="YYYY-MM-DD"
            style="width: 150px"
          />
        </el-form-item>
        <el-form-item>
          <el-button 
            type="warning" 
            @click="handleTriggerDailyStats" 
            :loading="triggerLoading"
            :disabled="!triggerDate"
          >
            发送请求
          </el-button>
          <el-button @click="resetTrigger">清空</el-button>
        </el-form-item>
        <el-form-item>
          <el-popover
            placement="top"
            title="功能说明"
            :width="300"
            trigger="hover"
          >
            <template #reference>
              <el-icon style="cursor: help; color: #909399; margin-left: 8px;">
                <InfoFilled />
              </el-icon>
            </template>
            <div>
              <p>• 选择日期后点击按钮，将手动触发该日期的每日统计数据处理任务</p>
              <p>• 处理完成后可以刷新当前页面查看最新数据</p>
              <p>• 建议在数据延迟或缺失时使用此功能</p>
            </div>
          </el-popover>
        </el-form-item>
      </el-form>

    </el-card>

    <!-- Worker 选择器 -->
    <el-card class="worker-filter-card" v-if="workerList.length > 0">
      <template #header>
        <div class="card-header">
          <span>Worker 筛选</span>
          <div class="worker-actions">
            <el-button type="primary" link @click="selectAllWorkers">全选</el-button>
            <el-divider direction="vertical" />
            <el-button type="primary" link @click="clearAllWorkers">取消全选</el-button>
            <el-divider direction="vertical" />
            <el-tag type="success" size="small">已选择 {{ selectedWorkers.length }}/{{ workerList.length }}</el-tag>
          </div>
        </div>
      </template>
      <div class="worker-checkbox-group">
        <el-checkbox-group v-model="selectedWorkers" @change="handleWorkerSelectionChange">
          <el-checkbox
            v-for="(worker, index) in workerList"
            :key="worker"
            :label="worker"
            :style="{ '--worker-color': getWorkerColor(index) }"
            class="worker-checkbox"
          >
            <span class="worker-color-dot" :style="{ backgroundColor: getWorkerColor(index) }"></span>
            {{ worker }}
          </el-checkbox>
        </el-checkbox-group>
      </div>
    </el-card>

    <!-- 图表展示区域 -->
    <div class="charts-container" v-loading="loading">
      <!-- 输入长度折线图 -->
      <el-card class="chart-card">
        <template #header>
          <div class="card-header">
            <span>输入长度（Prompt Tokens）</span>
            <el-tag v-if="selectedWorkers.length > 0" type="info" size="small">
              显示 {{ selectedWorkers.length }} 个 Worker
            </el-tag>
          </div>
        </template>
        <div ref="inputChartRef" class="chart-area"></div>
        <div v-if="!hasData" class="empty-chart">
          <el-empty description="暂无数据，请选择 App ID 进行查询" />
        </div>
      </el-card>

      <!-- 输出长度折线图 -->
      <el-card class="chart-card">
        <template #header>
          <div class="card-header">
            <span>输出长度（Output Tokens）</span>
            <el-tag v-if="selectedWorkers.length > 0" type="info" size="small">
              显示 {{ selectedWorkers.length }} 个 Worker
            </el-tag>
          </div>
        </template>
        <div ref="outputChartRef" class="chart-area"></div>
        <div v-if="!hasData" class="empty-chart">
          <el-empty description="暂无数据，请选择 App ID 进行查询" />
        </div>
      </el-card>
    </div>

    <!-- 数据统计摘要 -->
    <el-card class="summary-card" v-if="hasData">
      <template #header>
        <div class="card-header">
          <span>数据统计摘要</span>
        </div>
      </template>
      <el-table :data="summaryData" border stripe>
        <el-table-column prop="worker" label="Worker" min-width="200" />
        <el-table-column prop="dataPoints" label="数据点数" width="100" />
        <el-table-column prop="avgInputLen" label="平均输入长度" width="140">
          <template #default="{ row }">
            {{ row.avgInputLen.toFixed(2) }}
          </template>
        </el-table-column>
        <el-table-column prop="avgOutputLen" label="平均输出长度" width="140">
          <template #default="{ row }">
            {{ row.avgOutputLen.toFixed(2) }}
          </template>
        </el-table-column>
        <el-table-column prop="totalRequests" label="总请求数" width="120">
          <template #default="{ row }">
            {{ formatNumber(row.totalRequests) }}
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { InfoFilled } from '@element-plus/icons-vue'
import { get_stats_app_ids, get_stats_visualization, trigger_daily_stats } from '@/api/task'

// 数据状态
const selectedSource = ref('zrole')  // 默认选择 zrole
const appIdList = ref([])
const selectedAppIds = ref([])
const workerList = ref([])
const selectedWorkers = ref([])  // 新增：选中的 Worker 列表
const dateRange = ref(null)
const dateRangeType = ref('recent30')  // 日期范围类型：recent3, recent7, recent30, recent90, custom
const statsData = ref([])
const loading = ref(false)

// 图表实例
const inputChartRef = ref(null)
const outputChartRef = ref(null)
let inputChart = null
let outputChart = null

// 跟踪当前悬停的系列名称（用于 tooltip 中加粗显示）
let inputChartHoverSeries = null
let outputChartHoverSeries = null

// 计算属性
const hasData = computed(() => statsData.value.length > 0)

// 统计摘要数据
const summaryData = computed(() => {
  if (!statsData.value.length) return []
  
  const workerMap = new Map()
  statsData.value.forEach(item => {
    if (!workerMap.has(item.serv_worker)) {
      workerMap.set(item.serv_worker, {
        worker: item.serv_worker,
        dataPoints: 0,
        totalInputLen: 0,
        totalOutputLen: 0,
        totalRequests: 0
      })
    }
    const stat = workerMap.get(item.serv_worker)
    stat.dataPoints++
    stat.totalInputLen += item.prompt_tokens_len * item.total_requests
    stat.totalOutputLen += item.output_tokens_len * item.total_requests
    stat.totalRequests += item.total_requests
  })
  
  return Array.from(workerMap.values()).map(stat => ({
    worker: stat.worker,
    dataPoints: stat.dataPoints,
    avgInputLen: stat.totalRequests > 0 ? stat.totalInputLen / stat.totalRequests : 0,
    avgOutputLen: stat.totalRequests > 0 ? stat.totalOutputLen / stat.totalRequests : 0,
    totalRequests: stat.totalRequests
  }))
})

// 去除字符串两端的双引号
const removeQuotes = (str) => {
  if (typeof str === 'string' && str.startsWith('"') && str.endsWith('"') && str.length >= 2) {
    return str.substring(1, str.length - 1)
  }
  return str
}

// 格式化数字
const formatNumber = (num) => {
  if (num >= 1000000) {
    return (num / 1000000).toFixed(2) + 'M'
  } else if (num >= 1000) {
    return (num / 1000).toFixed(2) + 'K'
  }
  return num.toString()
}

// 格式化日期
const formatDate = (dt) => {
  const str = dt.toString()
  return `${str.slice(0, 4)}-${str.slice(4, 6)}-${str.slice(6, 8)}`
}

// 获取指定天数前的日期字符串（YYYYMMDD格式）
const getDateBeforeDays = (days) => {
  const date = new Date()
  date.setDate(date.getDate() - days)
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}${month}${day}`
}

// 获取今天的日期字符串（YYYYMMDD格式）
const getTodayDate = () => {
  const date = new Date()
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}${month}${day}`
}

// 处理日期范围类型变化
const handleDateRangeTypeChange = (type) => {
  switch (type) {
    case 'recent3':
      dateRange.value = [getDateBeforeDays(3), getDateBeforeDays(1)]
      break
    case 'recent7':
      dateRange.value = [getDateBeforeDays(7), getDateBeforeDays(1)]
      break
    case 'recent30':
      dateRange.value = [getDateBeforeDays(30), getDateBeforeDays(1)]
      break
    case 'recent90':
      dateRange.value = [getDateBeforeDays(90), getDateBeforeDays(1)]
      break
    case 'custom':
      // 保持当前的 dateRange 值不变，允许用户自定义
      break
  }
}

// 处理日期选择器手动变化
const handleDateRangeChange = () => {
  // 当用户手动修改日期选择器时，自动切换到自定义模式
  if (dateRange.value) {
    dateRangeType.value = 'custom'
  } else {
    dateRangeType.value = 'all'
  }
}

// 获取 App ID 列表
const fetchAppIds = async () => {
  try {
    const response = await get_stats_app_ids({ source: selectedSource.value })
    if (response.data.status === 'success') {
      appIdList.value = response.data.result
    } else {
      ElMessage.error('获取 App ID 列表失败: ' + response.data.message)
    }
  } catch (error) {
    ElMessage.error('获取 App ID 列表失败: ' + error.message)
  }
}

// 处理数据源切换
const handleSourceChange = () => {
  // 清空当前选择和数据
  selectedAppIds.value = []
  appIdList.value = []
  statsData.value = []
  workerList.value = []
  selectedWorkers.value = []
  clearCharts()
  // 重新获取 App ID 列表
  fetchAppIds()
}

// 处理 App ID 选择变化
const handleAppIdChange = () => {
  // 可以在这里添加自动查询或其他逻辑
}

// 全选 App IDs
const selectAllAppIds = () => {
  selectedAppIds.value = [...appIdList.value]
}

// 取消全选 App IDs
const clearAllAppIds = () => {
  selectedAppIds.value = []
}

// 获取可视化数据
const fetchVisualizationData = async () => {
  if (selectedAppIds.value.length === 0) {
    ElMessage.warning('请至少选择一个 App ID')
    return
  }
  
  try {
    loading.value = true
    
    const params = {
      app_ids: selectedAppIds.value,
      source: selectedSource.value
    }
    
    if (dateRange.value && dateRange.value.length === 2) {
      params.start_dt = dateRange.value[0]
      params.end_dt = dateRange.value[1]
    }
    
    const response = await get_stats_visualization(params)
    if (response.data.status === 'success') {
      statsData.value = response.data.result
      
      // 提取 worker 列表
      const workers = new Set()
      statsData.value.forEach(item => workers.add(item.serv_worker))
      workerList.value = Array.from(workers)
      // 默认全选所有 Worker
      selectedWorkers.value = [...workerList.value]
      
      // 更新图表
      await nextTick()
      updateCharts()
      
      ElMessage.success(`获取到 ${statsData.value.length} 条数据`)
    } else {
      ElMessage.error('获取数据失败: ' + response.data.message)
    }
  } catch (error) {
    ElMessage.error('获取数据失败: ' + error.message)
  } finally {
    loading.value = false
  }
}

// 重置筛选条件
const resetFilters = () => {
  selectedAppIds.value = []
  dateRange.value = null
  dateRangeType.value = 'recent30'
  statsData.value = []
  workerList.value = []
  selectedWorkers.value = []
  clearCharts()
  // 重新获取当前数据源的 App ID 列表
  fetchAppIds()
}

// 颜色数组
const colorPalette = [
  '#5470c6', '#91cc75', '#fac858', '#ee6666', '#73c0de',
  '#3ba272', '#fc8452', '#9a60b4', '#ea7ccc', '#48b8d0',
  '#4992ff', '#7cffb2', '#fddd60', '#ff6e76', '#58d9f9',
  '#9e87eb', '#67cddc', '#d48565', '#c96180', '#60ac8a',
  '#856ce3', '#d897d7', '#6ba3df', '#da7e32', '#9697db'
];

// 获取 Worker 对应的颜色
const getWorkerColor = (index) => {
  return colorPalette[index % colorPalette.length]
}

// 生成颜色数组
const generateColors = (count) => {
  const result = []
  for (let i = 0; i < count; i++) {
    result.push(colorPalette[i % colorPalette.length])
  }
  return result
}

// 全选 Worker
const selectAllWorkers = () => {
  selectedWorkers.value = [...workerList.value]
  updateCharts()
}

// 取消全选 Worker
const clearAllWorkers = () => {
  selectedWorkers.value = []
  updateCharts()
}

// 处理 Worker 选择变化
const handleWorkerSelectionChange = () => {
  updateCharts()
}

// 更新图表
const updateCharts = () => {
  if (!statsData.value.length) return
  
  // 按 worker 分组数据
  const workerDataMap = new Map()
  statsData.value.forEach(item => {
    if (!workerDataMap.has(item.serv_worker)) {
      workerDataMap.set(item.serv_worker, [])
    }
    workerDataMap.get(item.serv_worker).push(item)
  })
  
  // 获取所有日期并排序
  const allDates = [...new Set(statsData.value.map(item => formatDate(item.dt)))].sort()
  
  // 筛选出选中的 Workers（保持原始顺序以对应颜色）
  const displayWorkers = workerList.value.filter(worker => selectedWorkers.value.includes(worker))
  
  // 输入长度折线图数据
  const inputSeries = displayWorkers.map((worker) => {
    const workerIndex = workerList.value.indexOf(worker)
    const workerData = workerDataMap.get(worker) || []
    // 构建日期到数据的映射
    const dateDataMap = new Map()
    workerData.forEach(item => {
      dateDataMap.set(formatDate(item.dt), item)
    })
    // 按所有日期生成数据，缺失的用 null
    const lineData = allDates.map(date => {
      const item = dateDataMap.get(date)
      return item ? {
        value: item.prompt_tokens_len,
        requests: item.total_requests
      } : null
    })
    return {
      name: worker,
      type: 'line',
      smooth: true,
      symbol: 'circle',
      symbolSize: 6,
      lineStyle: { width: 2 },
      itemStyle: { color: getWorkerColor(workerIndex) },
      connectNulls: false,
      data: lineData
    }
  })
  
  // 输出长度折线图数据
  const outputSeries = displayWorkers.map((worker) => {
    const workerIndex = workerList.value.indexOf(worker)
    const workerData = workerDataMap.get(worker) || []
    // 构建日期到数据的映射
    const dateDataMap = new Map()
    workerData.forEach(item => {
      dateDataMap.set(formatDate(item.dt), item)
    })
    // 按所有日期生成数据，缺失的用 null
    const lineData = allDates.map(date => {
      const item = dateDataMap.get(date)
      return item ? {
        value: item.output_tokens_len,
        requests: item.total_requests
      } : null
    })
    return {
      name: worker,
      type: 'line',
      smooth: true,
      symbol: 'circle',
      symbolSize: 6,
      lineStyle: { width: 2 },
      itemStyle: { color: getWorkerColor(workerIndex) },
      connectNulls: false,
      data: lineData
    }
  })
  
  // 创建 tooltip formatter 函数的工厂方法，支持根据悬停状态加粗显示
  const createTooltipFormatter = (getHoverSeries) => {
    return (params) => {
      if (!params || params.length === 0) return ''
      const hoverSeries = getHoverSeries()
      let result = `<strong>${params[0].axisValue}</strong><br/>`
      params.forEach(param => {
        if (param.data && param.data.value !== null && param.data.value !== undefined) {
          const color = param.color
          const isHovered = hoverSeries && param.seriesName === hoverSeries
          const colorDot = `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${color};margin-right:5px;"></span>`
          let content = `${param.seriesName}: ${param.data.value.toFixed(2)}`
          if (param.data.requests !== undefined) {
            content += ` (请求数: ${formatNumber(param.data.requests)})`
          }
          // 如果是当前悬停的 worker，加粗显示
          if (isHovered) {
            result += `${colorDot}<strong style="color:${color}">${content}</strong><br/>`
          } else {
            result += `${colorDot}${content}<br/>`
          }
        }
      })
      return result
    }
  }

  // 通用配置
  const commonOption = {
    tooltip: {
      trigger: 'axis',
      confine: true,  // 不允许 tooltip 超出图表容器边界
      appendToBody: true,  // 将 tooltip 附加到 body，确保显示在最上层
      extraCssText: 'z-index: 9999; box-shadow: 0 2px 12px rgba(0,0,0,0.15);',  // 设置高 z-index
      axisPointer: {
        type: 'cross',
        label: { backgroundColor: '#6a7985' }
      }
      // formatter 将在各自图表配置中单独设置
    },
    legend: {
      type: 'scroll',
      top: 10,
      left: 'center',
      width: '80%',
      selected: displayWorkers.reduce((acc, worker) => {
        acc[worker] = true
        return acc
      }, {})
    },
    grid: {
      left: '3%',
      right: '4%',
      bottom: '10%',
      top: '15%',
      containLabel: true
    },
    xAxis: {
      type: 'category',
      name: '日期',
      nameLocation: 'middle',
      nameGap: 30,
      boundaryGap: false,
      data: allDates,
      axisLabel: {
        rotate: 45
      }
    },
    yAxis: {
      type: 'value',
      name: 'Token 长度',
      nameLocation: 'middle',
      nameGap: 50
    },
    dataZoom: [
      {
        type: 'inside',
        xAxisIndex: 0,
        start: 0,
        end: 100
      },
      {
        type: 'slider',
        xAxisIndex: 0,
        start: 0,
        end: 100,
        bottom: 0
      }
    ]
  }
  
  // 更新输入长度图表
  if (inputChart) {
    const inputOption = {
      ...commonOption,
      tooltip: {
        ...commonOption.tooltip,
        formatter: createTooltipFormatter(() => inputChartHoverSeries)
      },
      series: inputSeries
    }
    inputChart.setOption(inputOption, true)  // true 表示不合并，完全替换
  }
  
  // 更新输出长度图表
  if (outputChart) {
    const outputOption = {
      ...commonOption,
      tooltip: {
        ...commonOption.tooltip,
        formatter: createTooltipFormatter(() => outputChartHoverSeries)
      },
      series: outputSeries
    }
    outputChart.setOption(outputOption, true)
  }
}

// 清空图表
const clearCharts = () => {
  if (inputChart) {
    inputChart.setOption({ series: [] })
  }
  if (outputChart) {
    outputChart.setOption({ series: [] })
  }
}

// 初始化图表
const initCharts = () => {
  if (inputChartRef.value) {
    inputChart = echarts.init(inputChartRef.value)
    inputChart.setOption({
      tooltip: { trigger: 'item', confine: false, appendToBody: true },
      legend: { top: 10 },
      grid: { left: '3%', right: '4%', bottom: '10%', top: '15%', containLabel: true },
      xAxis: { type: 'category', name: '日期' },
      yAxis: { type: 'value', name: 'Token 长度' },
      series: []
    })
    // 监听鼠标悬停事件，跟踪当前悬停的系列
    inputChart.on('mouseover', 'series', (params) => {
      inputChartHoverSeries = params.seriesName
    })
    inputChart.on('mouseout', 'series', () => {
      inputChartHoverSeries = null
    })
  }
  
  if (outputChartRef.value) {
    outputChart = echarts.init(outputChartRef.value)
    outputChart.setOption({
      tooltip: { trigger: 'item', confine: false, appendToBody: true },
      legend: { top: 10 },
      grid: { left: '3%', right: '4%', bottom: '10%', top: '15%', containLabel: true },
      xAxis: { type: 'category', name: '日期' },
      yAxis: { type: 'value', name: 'Token 长度' },
      series: []
    })
    // 监听鼠标悬停事件，跟踪当前悬停的系列
    outputChart.on('mouseover', 'series', (params) => {
      outputChartHoverSeries = params.seriesName
    })
    outputChart.on('mouseout', 'series', () => {
      outputChartHoverSeries = null
    })
  }
}

// 响应窗口大小变化
const handleResize = () => {
  inputChart?.resize()
  outputChart?.resize()
}

// 新增：手动触发每日统计数据处理
const triggerDate = ref('')
const triggerLoading = ref(false)

// 触发每日统计数据处理
const handleTriggerDailyStats = async () => {
  if (!triggerDate.value) {
    ElMessage.warning('请选择日期')
    return
  }
  
  try {
    await ElMessageBox.confirm(
      `确定要手动获取 ${triggerDate.value} 的统计数据吗？`,
      '确认触发',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )
    
    triggerLoading.value = true
    
    // 将日期转换为 YYYYMMDD 格式
    const dateStr = triggerDate.value.replace(/-/g, '')
    
    const response = await trigger_daily_stats({ date_str: dateStr })
    
    if (response.data.status === 'success') {
      // 处理成功情况
      const result = response.data.result
      if (result && typeof result === 'object') {
        if (result.status === 'success') {
          // 数据处理成功的详细信息
          ElMessageBox.alert(result.msg, '任务成功', {
            type: 'success',
            dangerouslyUseHTMLString: false
          })
        } else if (result.status === 'failed') {
          // 数据处理失败的详细信息
          ElMessageBox.alert(result.msg, '任务失败', {
            type: 'error',
            dangerouslyUseHTMLString: false
          })
        } else {
          // 其他未知状态
          ElMessage.success(response.data.message || '每日stats数据处理已触发')
        }
      } else {
        // result不是对象的情况
        ElMessage.success(response.data.message || '每日stats数据处理已触发')
      }
      
      // 可选：触发成功后自动刷新数据
      if (selectedAppIds.value.length > 0) {
        await fetchVisualizationData()
      }
    } else {
      // HTTP请求失败
      ElMessage.error('触发失败: ' + (response.data.message || '未知错误'))
    }
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('触发失败: ' + (error.message || '网络请求失败'))
    }
  } finally {
    triggerLoading.value = false
  }
}

// 重置触发器
const resetTrigger = () => {
  triggerDate.value = ''
}

// 生命周期钩子
onMounted(() => {
  fetchAppIds()
  initCharts()
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  inputChart?.dispose()
  outputChart?.dispose()
})
</script>

<style scoped>
.stats-container {
  padding: 20px;
  width: 100%;
}

.header {
  margin-bottom: 20px;
}

.header h2 {
  margin: 0;
}

.filter-card {
  margin-bottom: 20px;
}

.filter-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
}

.trigger-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  background-color: #f5f7fa;
  padding: 15px;
  border-radius: 4px;
  margin-top: 15px;
}

.trigger-form .el-form-item {
  margin-bottom: 0;
  margin-right: 15px;
}

.app-id-selector {
  display: flex;
  align-items: center;
  gap: 8px;
}

.app-id-actions {
  display: flex;
  align-items: center;
  border-left: 1px solid #dcdfe6;
  padding-left: 12px;
}

.selection-tips {
  margin-top: 15px;
}

.charts-container {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 20px;
  margin-bottom: 20px;
}

.chart-card {
  position: relative;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.chart-area {
  height: 400px;
  width: 100%;
}

.empty-chart {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}

.summary-card {
  margin-bottom: 20px;
}

/* Worker 筛选卡片样式 */
.worker-filter-card {
  margin-bottom: 20px;
}

.worker-filter-card .card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.worker-actions {
  display: flex;
  align-items: center;
}

.worker-checkbox-group {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.worker-checkbox {
  margin-right: 0 !important;
  padding: 8px 12px;
  border: 1px solid #e4e7ed;
  border-radius: 4px;
  transition: all 0.3s;
}

.worker-checkbox:hover {
  border-color: #409eff;
  background-color: #f5f7fa;
}

.worker-checkbox.is-checked {
  border-color: var(--worker-color, #409eff);
  background-color: rgba(64, 158, 255, 0.1);
}

.worker-color-dot {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-right: 6px;
  vertical-align: middle;
}

@media (max-width: 1200px) {
  .charts-container {
    grid-template-columns: 1fr;
  }
  
  .worker-filter-card .card-header {
    flex-direction: column;
    align-items: flex-start;
  }
  
  .app-id-selector {
    flex-direction: column;
    align-items: stretch;
  }
  
  .app-id-actions {
    border-left: none;
    border-top: 1px solid #dcdfe6;
    padding-left: 0;
    padding-top: 12px;
    justify-content: space-around;
  }
}
</style>
