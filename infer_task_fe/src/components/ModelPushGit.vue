<template>
    <div class="model-push-git-container">
        <!-- 是否推送模型到Git -->
        <el-form-item label="推送模型到Git" prop="pushToGit">
            <el-radio-group v-model="modelValue.pushToGit" @change="handlePushChange">
                <el-radio label="true">是</el-radio>
                <el-radio label="false">否</el-radio>
            </el-radio-group>
        </el-form-item>

        <!-- Git仓库地址和分支名称 -->
        <template v-if="modelValue.pushToGit === 'true'">
            <el-form-item label="Git仓库地址" prop="gitPushModelRepoUrl">
                <el-autocomplete v-model="modelValue.gitPushModelRepoUrl" :fetch-suggestions="querySearch"
                    placeholder="输入Git仓库地址" clearable class="full-width-input" @select="handleRepoSelect">
                    <template #default="{ item }">
                        <div class="suggestion-item">
                            <span class="repo-url">{{ item.value }}</span>
                        </div>
                    </template>
                </el-autocomplete>
            </el-form-item>

            <el-form-item label="分支名称" prop="gitPushModelBranch">
                <el-input v-model="modelValue.gitPushModelBranch" placeholder="请输入分支名称" clearable />
            </el-form-item>
        </template>
    </div>
</template>

<script setup>
import { defineProps, defineEmits } from 'vue'

const props = defineProps({
    modelValue: {
        type: Object,
        required: true,
        default: () => ({
            pushToGit: 'false',
            gitPushModelRepoUrl: '',
            gitPushModelBranch: ''
        })
    },
    querySearch: {
        type: Function,
        default: () => []
    }
})

const emit = defineEmits([
    'update:modelValue',
    'select-repo'
])

const handlePushChange = () => {
    emit('update:modelValue', { ...props.modelValue })
}

const handleRepoSelect = (item) => {
    emit('select-repo', item)
}
</script>

<style scoped>
.model-push-git-container {
    margin-top: 10px;
}
</style>