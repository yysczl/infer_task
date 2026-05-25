<template>
    <div class="model-source-container">
        <!-- 模型地址选择 -->
        <el-form-item label="模型地址" prop="modelSource">
            <el-radio-group v-model="modelValue.modelSource" @change="handleSourceChange">
                <el-radio label="local">本地地址</el-radio>
                <el-radio label="git">远端Git地址</el-radio>
                <el-radio label="oss">OSS地址</el-radio>
            </el-radio-group>
        </el-form-item>

        <!-- 本地地址 -->
        <el-form-item v-if="modelValue.modelSource === 'local'" label="本地地址" prop="localModelPath">
            <el-input v-model="modelValue.localModelPath" placeholder="请输入本地模型路径" clearable />
        </el-form-item>

        <!-- 远端Git地址 -->
        <template v-if="modelValue.modelSource === 'git'">
            <el-form-item label="Git仓库地址" prop="gitRepoUrl">
                <el-autocomplete v-model="modelValue.gitRepoUrl" :fetch-suggestions="querySearch"
                    placeholder="输入Git仓库地址" clearable class="full-width-input" @select="handleRepoSelect">
                    <template #default="{ item }">
                        <div class="suggestion-item">
                            <span class="repo-url">{{ item.value }}</span>
                        </div>
                    </template>
                </el-autocomplete>
            </el-form-item>

            <el-form-item label="分支名称" prop="gitBranch">
                <el-input v-model="modelValue.gitBranch" placeholder="请输入分支名称" clearable />
            </el-form-item>

            <el-form-item label="目标地址" prop="targetPath">
                <el-input v-model="modelValue.targetPath" placeholder="请输入目标存储路径" clearable />
            </el-form-item>
        </template>

        <template v-if="modelValue.modelSource === 'oss'">

            <el-form-item label="oss地址" prop="targetPath">
                <el-input v-model="modelValue.ossSource" placeholder="请输入目标存储路径" clearable />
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
            modelSource: 'local',
            localModelPath: '',
            gitRepoUrl: '',
            gitBranch: '',
            targetPath: ''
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

const handleSourceChange = () => {
    emit('update:modelValue', { ...props.modelValue })
}

const handleRepoSelect = (item) => {
    emit('select-repo', item)
}
</script>

<style scoped>
.full-width-input {
    width: 100%;
}
</style>