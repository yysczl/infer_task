<template>
  <div class="table-container">
    <!-- 批量操作栏 -->
    <div class="batch-toolbar">
      <template v-if="batchMode">
        <el-button type="primary" @click="openBatchForm">确认选择({{ selectedRows.length }})</el-button>
        <el-button @click="cancelBatch">取消</el-button>
      </template>
      <template v-else>
        <el-button type="primary" @click="startBatch" >批量保存</el-button>
        <el-button type="success" @click="copyTableContent">复制表格内容</el-button>
      </template>
    </div>


    <div class="table-wrapper" ref="tableWrapper">
      <el-table :data="processedData" border :span-method="objectSpanMethod" style="width: fit-content"
        height="calc(100vh - 120px)" max-height="680px">


        <!-- Service Type Column -->
        <el-table-column prop="service-type" label="Service Type" width="180" fixed>
          <template #default="{ row }">
            <el-link type="primary" @click="showDetail(row, 'service')">
              {{ row['service-type'] }}
            </el-link>
          </template>
        </el-table-column>

        <!-- Task Column -->
        <el-table-column prop="task" label="Task" width="220">
          <template #default="{ row }">
            <el-link type="primary" @click="showDetail(row, 'task')">
              {{ row.task }}
            </el-link>
          </template>
        </el-table-column>

        <!-- Dynamic Result Columns -->
        <el-table-column v-for="col in resultColumns" :key="col" :prop="'result.' + col" :label="col" :min-width="120" fit
          show-overflow-tooltip class-name="scroll-column">
          <template #default="{ row }">
            <div v-if="Array.isArray(row.result[col])" style="display: flex; flex-direction: column;">
              <template v-for="(item, index) in row.result[col]" :key="index">
                <span :style="{ minHeight: '1.5em', lineHeight: '1.5em', display: 'flex', alignItems: 'center' }">{{ item === '' ? ' ' : item }}</span>
                <div v-if="index < row.result[col].length - 1" style="height: 1px; background-color: #ebeef5; margin: 2px 0;"></div>
              </template>
            </div>
            <div v-else>
              {{ row.result[col] }} <!-- 修改数据访问路径 -->
            </div>
          </template>
        </el-table-column>

        <!-- Operation Column -->
        <el-table-column label="Operation" width="120" fixed="right">
          <template #default="{ row }">
            <template v-if="batchMode">
              <el-checkbox v-model="selectedRows" :label="row.task" @change="handleSelectionChange"
                :disabled="row.saved" />
            </template>
            <el-button v-else :type="row.saved ? 'info' : 'primary'" size="small" :disabled="row.saved"
              @click="handleSave(row)">
              {{ row.saved ? '已保存' : '保存' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="custom-scrollbar" :style="scrollbarStyle" @mousedown="startDrag">
        <div class="scrollbar-thumb" :style="{ width: thumbWidth, left: thumbLeft }"></div>
      </div>

    </div>

    <!-- Detail Dialog -->
    <el-dialog v-model="detailVisible" :title="dialogTitle" width="60%" top="5vh">
      <pre class="json-display">{{ formattedDetail }}</pre>
      <template #footer>
        <el-button @click="detailVisible = false">Close</el-button>
      </template>
    </el-dialog>

    <!-- 保存表单弹窗 -->
    <el-dialog v-model="formVisible" title="保存配置" width="500px">
      <el-form ref="saveForm" :model="formData" :rules="formRules" label-width="120px">
        <el-form-item label="Business" prop="business">
          <el-input v-model="formData.business" />
        </el-form-item>
        <el-form-item label="Base Model" prop="baseModel">
          <el-input v-model="formData.baseModel" />
        </el-form-item>
        <el-form-item label="Model Version" prop="modelVersion">
          <el-input v-model="formData.modelVersion" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" @click="submitForm">提交</el-button>
      </template>
    </el-dialog>


  </div>
</template>

<script setup>
import { computed, ref, reactive, onMounted, onBeforeUnmount } from 'vue'
import { useComparisonStore } from '@/stores/comparison'
import { rawData } from '@/utils/test.js'
import { ElMessage, ElMessageBox } from 'element-plus'
import { add_entry } from '@/api/task.js'

const comparisonStore = useComparisonStore()
const detailVisible = ref(false)
const currentDetail = ref(null)
const dialogTitle = ref('')



// 状态管理
const batchMode = ref(false)
const selectedRows = ref([])
const formVisible = ref(false)
const currentRow = ref(null)
const saveForm = ref(null)


// Process raw data into table format
const { processedData, spanMap } = computed(() => {
  const rawData = comparisonStore.jobResult || {}
  const tempData = []
  const tempSpanMap = {}
  let lastServiceType = null
  let spanIndex = -1

  Object.entries(rawData).forEach(([serviceType, services]) => {
    Object.entries(services).forEach(([taskName, taskData]) => {
      const row = {
        'service-type': serviceType,
        task: taskName,
        result: taskData.result || {}, // 将result字段合并到单独对象
        _serviceParams: taskData['service-params'],
        _taskParams: taskData['task-params'],
        saved: false // 保持saved状态但不再渲染到表格
      }
      tempData.push(row)

      // Build span map
      if (serviceType !== lastServiceType) {
        lastServiceType = serviceType
        spanIndex = tempData.length - 1
        tempSpanMap[spanIndex] = 1
      } else {
        tempSpanMap[spanIndex]++
      }
    })
  })
  // ...原有数据处理逻辑，为每个row添加saved属性
  tempData.forEach(row => {
    row.saved = row.saved || false
  })
  return {
    processedData: tempData,
    spanMap: tempSpanMap
  }
}).value

// Generate result columns dynamically
// 修改后的动态列生成逻辑
const resultColumns = computed(() => {
  const columns = new Set()
  processedData.forEach(row => {
    Object.keys(row.result).forEach(key => { // 只遍历result字段的键
      if (key !== 'saved') { // 排除saved字段
        columns.add(key)
      }
    })
  })
  return Array.from(columns)
})


// Cell merging logic
const objectSpanMethod = ({ rowIndex, columnIndex }) => {
  if (columnIndex === 0) {
    for (const [key, span] of Object.entries(spanMap)) {
      if (rowIndex === parseInt(key)) {
        return { rowspan: span, colspan: 1 }
      }
      if (rowIndex > parseInt(key) && rowIndex < parseInt(key) + span) {
        return { rowspan: 0, colspan: 0 }
      }
    }
  }
}

// Show detail dialog
const showDetail = (row, type) => {
  currentDetail.value = type === 'service' ?
    row._serviceParams : row._taskParams
  dialogTitle.value = `${type.toUpperCase()} Configuration - ${row.task}`
  detailVisible.value = true
}

// Format JSON display
const formattedDetail = computed(() => {
  if (!currentDetail.value) return ''
  return JSON.stringify(currentDetail.value, null, 2)
})

// 表单数据
const formData = reactive({
  business: '',
  baseModel: '',
  modelVersion: ''
})

// 表单验证规则
const formRules = {
  business: [{ required: true, message: '必填字段', trigger: 'blur' }],
  baseModel: [{ required: true, message: '必填字段', trigger: 'blur' }],
  modelVersion: [{ required: true, message: '必填字段', trigger: 'blur' }]
}

// 单个保存操作
const handleSave = (row) => {
  batchMode.value = true
  selectedRows.value = [row.task]  // 将当前行task加入数组
  openBatchForm()
}

// 打开批量表单
const openBatchForm = () => {
  if (selectedRows.value.length === 0) {
    ElMessage.warning('请至少选择一项任务')
    return
  }
  formVisible.value = true
}

// 批量操作
const startBatch = () => {
  batchMode.value = true
  selectedRows.value = []
}

const cancelBatch = () => {
  batchMode.value = false
  selectedRows.value = []
}

// 提交表单（模拟保存请求）
// 修改后的submitForm函数
const submitForm = async () => {
  try {
    await saveForm.value.validate()

    // 安全访问数据源
    const currentProcessedData = processedData || []
    const currentSelectedRows = selectedRows.value || []

    const performances = currentSelectedRows
      .map(taskId => {
        // 安全查找行数据
        const row = currentProcessedData.find(r => r?.task === taskId)
        if (!row) {
          console.warn(`未找到任务ID: ${taskId}`)
          return null
        }

        // 安全访问嵌套属性（添加可选链操作符）
        const serviceParams = row._serviceParams || {}
        const workerResources = serviceParams['worker-resources'] || {}

        // 构建硬件配置（带默认值）
        const hardwareConfig = {
          'gpu-type': '4090',  // 默认GPU型号
          'num-gpus': 1,       // 默认GPU数量
          'llm-framework': 'vllm-084', // 默认框架版本
        }
        // 解析worker-resources
        Object.entries(workerResources).forEach(([key, value]) => {
          // 匹配vllm框架版本（vllm-065 或 vllm-084）
          if (/^vllm-\d{3}$/i.test(key)) {
            hardwareConfig['llm-framework'] = key.toLowerCase()
          }
          // 匹配GPU型号（支持A100、H100、4090等格式）
          else if (/^[a-z]?\d+$/i.test(key)) {
            hardwareConfig['gpu-type'] = key.toUpperCase()
            hardwareConfig['num-gpus'] = Number(value) || 1
          }
        })


        // 安全处理性能数据
        const resultData = row.result || {}

        return {
          'base-model': formData.baseModel,
          'model-version': formData.modelVersion,
          ...hardwareConfig,
          'performance-info': JSON.parse(JSON.stringify(resultData))
        }
      })
      .filter(perf => perf !== null)

    // 构造最终payload
    const payload = {
      business: formData.business,
      'task-type': 'benchmark',
      performances
    }

    console.log('提交Payload:', payload)

    const res = await add_entry(payload)

    // 更新状态（安全写法）
    currentSelectedRows.forEach(taskId => {
      const targetRow = currentProcessedData.find(r => r?.task === taskId)
      if (targetRow) targetRow.saved = true
    })

    ElMessage.success('保存成功')
    resetForm()
    formVisible.value = false// 仅当不是单条保存时取消批量模式
    cancelBatch()

  } catch (error) {
    console.error('完整错误日志:', error)
    ElMessage.error(`保存失败: ${error.message}`)
    resetForm()
    formVisible.value = false// 仅当不是单条保存时取消批量模式
    cancelBatch()
  }
}



// 重置表单
const resetForm = () => {
  formData.business = ''
  formData.baseModel = ''
  formData.modelVersion = ''
  currentRow.value = null
  // selectedRows.value = []  // 清空批量选择
  saveForm.value?.resetFields()
}

// 复制表格内容到剪贴板
const copyTableContent = () => {
  // 创建一个二维数组来存储表格数据
  const tableData = []

  // 遍历原始数据，将每行数据展开为多行记录
  processedData.forEach(row => {
    // 获取所有结果列中的最大数组长度，用于确定展开的行数
    const resultValues = Object.values(row.result)
    const arrayValues = resultValues.filter(val => Array.isArray(val))
    
    // 如果没有数组类型的值，直接添加一行
    if (arrayValues.length === 0) {
      const rowData = [
        row['service-type'],
        row.task,
        ...resultColumns.value.map(col => row.result[col] || '')
      ]
      tableData.push(rowData)
    } else {
      // 计算最大长度，决定需要展开为多少行
      const maxLength = Math.max(...arrayValues.map(arr => arr.length))
      
      // 为每一行展开添加数据
      for (let i = 0; i < maxLength; i++) {
        const rowData = [
          i === 0 ? row['service-type'] : '',  // 只在第一行列出服务类型
          i === 0 ? row.task : '',             // 只在第一行列出任务名称
          ...resultColumns.value.map(col => {
            const cellValue = row.result[col]
            if (Array.isArray(cellValue)) {
              // 如果是数组，取对应索引的值，超出长度则为空
              return cellValue[i] !== undefined ? cellValue[i] : ''
            } else {
              // 如果不是数组，只有在第一行显示值，其余行为空
              return i === 0 ? cellValue : ''
            }
          })
        ]
        tableData.push(rowData)
      }
    }
  })

  // 准备表头
  const headers = ['Service Type', 'Task', ...resultColumns.value]

  // 将表格数据转换为 Markdown 格式
  const markdownTable = [
    // 标题行
    `| ${headers.map(h => h.replace(/\|/g, '\\|')).join(' | ')} |`,
    // 分隔行 - 所有列都使用左对齐
    `| ${headers.map(() => '---').join(' | ')} |`,
    // 数据行
    ...tableData.map(row => `| ${row.map(cell => String(cell).replace(/\|/g, '\\|')).join(' | ')} |`)
  ].join('\n')

  // 复制到剪贴板
  navigator.clipboard.writeText(markdownTable)
    .then(() => {
      ElMessage.success('表格内容已成功复制为 Markdown 格式')
    })
    .catch(err => {
      console.error('复制失败:', err)
      ElMessage.error('复制失败，请重试')
      
      // 如果浏览器不支持 navigator.clipboard，提供备选方案
      fallbackCopyTextToClipboard(markdownTable)
    })
}

// 备用复制方法（兼容旧版浏览器）
const fallbackCopyTextToClipboard = (text) => {
  const textArea = document.createElement('textarea')
  textArea.value = text
  
  // 避免滚动到底部
  textArea.setAttribute('readonly', '')
  textArea.style.position = 'absolute'
  textArea.style.left = '-9999px'
  textArea.style.top = '-9999px'
  
  document.body.appendChild(textArea)
  textArea.focus()
  textArea.select()
  
  try {
    const successful = document.execCommand('copy')
    if (successful) {
      ElMessage.success('表格内容已成功复制为 Markdown 格式')
    } else {
      ElMessage.error('复制操作未能成功执行')
    }
  } catch (err) {
    console.error('备用复制方法失败:', err)
    ElMessage.error('复制失败')
  }
  
  document.body.removeChild(textArea)
}

// 组件挂载时
let cleanupUnloadProtection = null
onMounted(() => {
  cleanupUnloadProtection = comparisonStore.setupUnloadProtection()
})

// 组件卸载时
onBeforeUnmount(() => {
  cleanupUnloadProtection?.()
  // 注意：不要在这里清除jobResult，保留数据状态
})
</script>

<style scoped>
body {
  margin: 0;
  min-height: 100vh;
  /* 确保父容器高度撑满整个视口 */
  display: flex;
  /* 启用 Flex 布局 */
  justify-content: center;
  /* 水平居中 */
  align-items: center;
  /* 垂直居中 */
}

.json-display {
  background: #f5f7fa;
  padding: 12px;
  border-radius: 4px;
  max-height: 60vh;
  overflow: auto;
  line-height: 1.5;
}

:deep(.el-dialog__body) {
  padding-top: 10px;
}

.el-link {
  font-size: 14px;
}

/* 容器约束 */
.table-container {
  max-width: 1400px;
  width: 100%;
  /* 确保宽度有效，避免超过 max-width */
  padding: 30px;
  margin: auto;
  /* 可选：添加外边距 */
  background: #fff;
  box-sizing: border-box;
}

.batch-toolbar {
  margin-bottom: 16px;
  padding: 8px;
  background: #f5f7fa;
  border-radius: 4px;
}

:deep(.el-table .el-button.is-disabled) {
  background-color: #f5f7fa;
  border-color: #dcdfe6;
  color: #c0c4cc;
}

:deep(.el-checkbox) {
  margin-right: 8px;
}
</style>