<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import MarkdownIt from 'markdown-it'
import http, { errorMessage, fileUrl } from '../api/http'
import { kindMap, statusMap, structuredToMarkdown } from '../utils'

const route = useRoute()
const runId = Number(route.params.id)
const run = ref<any>(null)
const loading = ref(true)
const cancelling = ref(false)
const md = new MarkdownIt({ linkify: true, breaks: true })
let timer: number | undefined

const agentLabels: Record<string, string> = {
  data_reviewer: '数据审查',
  data_cleaner: '数据清洗',
  visualizer: '可视化',
  data_analyst: '分析叙事',
  forecaster: '预测',
  conversational: '对话查询',
}

const isActive = computed(() => ['pending', 'running'].includes(run.value?.status))

const stageRows = computed(() => {
  const record = run.value
  if (!record) return []
  const expected: string[] =
    record.kind === 'pipeline'
      ? record.payload?.stages || []
      : [record.payload?.stage_name || 'conversational']
  const records: any[] = record.stages || []
  let nextMarked = false
  return expected.map((name) => {
    const hit = records.find((item) => item.name === name)
    let stepStatus: 'success' | 'error' | 'process' | 'wait' = 'wait'
    if (hit) {
      stepStatus = hit.ok ? 'success' : 'error'
    } else if (record.status === 'running' && !nextMarked) {
      stepStatus = 'process'
      nextMarked = true
    }
    const desc = hit
      ? hit.ok
        ? `完成 · ${hit.elapsed}s`
        : `失败 · ${(hit.error || '').slice(0, 80)}`
      : stepStatus === 'process'
        ? '执行中…'
        : '等待中'
    return { name, label: hit?.label || agentLabels[name] || name, stepStatus, desc }
  })
})

const activeIndex = computed(() => {
  const record = run.value
  if (!record) return 0
  if (record.status === 'done') return stageRows.value.length
  return (record.stages || []).length
})

const answerHtml = computed(() => {
  const text = run.value?.answer || ''
  return md.render(structuredToMarkdown(text))
})

const images = computed(() => {
  const artifacts: string[] = run.value?.result?.artifacts || []
  return artifacts.filter((rel) => rel.startsWith('charts/') && /\.(png|jpe?g)$/i.test(rel))
})

const files = computed(() => {
  const artifacts: string[] = run.value?.result?.artifacts || []
  return artifacts.filter((rel) => !(rel.startsWith('charts/') && /\.(png|jpe?g)$/i.test(rel)))
})

function fileName(rel: string) {
  return rel.split('/').pop() || rel
}

async function load() {
  try {
    const { data } = await http.get(`/runs/${runId}`)
    run.value = data.run
    if (!isActive.value) stopPolling()
  } catch (error) {
    ElMessage.error(errorMessage(error, '加载运行详情失败'))
    stopPolling()
  } finally {
    loading.value = false
  }
}

function startPolling() {
  stopPolling()
  timer = window.setInterval(load, 2000)
}

function stopPolling() {
  if (timer) {
    window.clearInterval(timer)
    timer = undefined
  }
}

async function cancelRun() {
  cancelling.value = true
  try {
    await http.post(`/runs/${runId}/cancel`)
    ElMessage.success('已提交取消请求')
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error, '取消失败'))
  } finally {
    cancelling.value = false
  }
}

onMounted(async () => {
  await load()
  if (isActive.value) startPolling()
})
onUnmounted(stopPolling)
</script>

<template>
  <div v-loading="loading">
    <div class="toolbar">
      <el-button link @click="$router.back()">← 返回</el-button>
      <h3 class="page-title" style="margin: 0">
        运行 #{{ runId }}
        <el-tag v-if="run" :type="statusMap[run.status]?.type || 'info'" style="margin-left: 8px">
          {{ statusMap[run.status]?.label || run.status }}
        </el-tag>
        <el-tag v-if="run" type="info" effect="plain" style="margin-left: 8px">
          {{ kindMap[run.kind] || run.kind }}
        </el-tag>
      </h3>
      <div class="grow" />
      <el-button v-if="isActive" type="warning" plain :loading="cancelling" @click="cancelRun">取消任务</el-button>
    </div>

    <template v-if="run">
      <el-alert v-if="run.status === 'failed'" type="error" :title="`执行失败:${(run.error || '').slice(0, 300)}`" :closable="false" style="margin-bottom: 16px" />

      <el-row :gutter="16">
        <el-col :span="10">
          <el-card shadow="never">
            <template #header><strong>执行进度</strong></template>
            <el-progress
              :percentage="run.progress?.percent || 0"
              :status="run.status === 'failed' ? 'exception' : run.status === 'done' ? 'success' : undefined"
              style="margin-bottom: 20px"
            />
            <el-steps direction="vertical" :active="activeIndex">
              <el-step v-for="step in stageRows" :key="step.name" :title="step.label" :description="step.desc" :status="step.stepStatus" />
            </el-steps>
          </el-card>

          <el-card shadow="never" style="margin-top: 16px">
            <template #header><strong>运行信息</strong></template>
            <div class="info-row"><span>数据集</span><span>{{ run.dataset?.name || run.dataset_id || '—' }}</span></div>
            <div class="info-row"><span>模型</span><span>{{ run.model }}</span></div>
            <div class="info-row"><span>流水线 ID</span><span class="mono">{{ run.group_id }}</span></div>
            <div class="info-row"><span>创建</span><span>{{ run.created_at }}</span></div>
            <div class="info-row"><span>结束</span><span>{{ run.finished_at || '—' }}</span></div>
            <div class="info-row"><span>总耗时</span><span>{{ run.total_elapsed ?? '—' }} s</span></div>
          </el-card>
        </el-col>

        <el-col :span="14">
          <el-card shadow="never">
            <template #header><strong>分析结果</strong></template>
            <div v-if="run.answer" class="markdown-body" v-html="answerHtml" />
            <el-empty v-else :description="isActive ? '任务执行中,结果生成后自动刷新' : '暂无输出'" />
          </el-card>

          <el-card shadow="never" style="margin-top: 16px">
            <template #header><strong>图表</strong></template>
            <div v-if="images.length" class="gallery">
              <el-image
                v-for="rel in images"
                :key="rel"
                :src="fileUrl(rel)"
                :preview-src-list="images.map((item) => fileUrl(item))"
                :initial-index="images.indexOf(rel)"
                fit="contain"
                class="thumb"
                preview-teleported
              />
            </div>
            <el-empty v-else description="暂无图表" :image-size="60" />
          </el-card>

          <el-card shadow="never" style="margin-top: 16px">
            <template #header><strong>产物文件</strong></template>
            <div v-if="files.length" class="file-list">
              <a v-for="rel in files" :key="rel" :href="fileUrl(rel)" target="_blank" class="file-link">
                {{ fileName(rel) }}
              </a>
            </div>
            <el-empty v-else description="暂无文件" :image-size="60" />
          </el-card>
        </el-col>
      </el-row>
    </template>
  </div>
</template>

<style scoped>
.info-row {
  display: flex;
  justify-content: space-between;
  padding: 6px 0;
  font-size: 13px;
  color: #606266;
  border-bottom: 1px dashed #f0f0f0;
}
.info-row:last-child {
  border-bottom: none;
}
.mono {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}
.gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px;
}
.thumb {
  width: 100%;
  height: 140px;
  border: 1px solid #eee;
  border-radius: 6px;
  cursor: zoom-in;
}
.file-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.file-link {
  color: #409eff;
  text-decoration: none;
  font-size: 13px;
}
.file-link:hover {
  text-decoration: underline;
}
.markdown-body {
  font-size: 14px;
  line-height: 1.75;
  color: #303133;
  max-height: 640px;
  overflow-y: auto;
}
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3) {
  margin: 14px 0 8px;
}
.markdown-body :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 8px 0;
}
.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: 1px solid #e5e7eb;
  padding: 6px 10px;
  font-size: 13px;
  text-align: left;
}
.markdown-body :deep(th) {
  background: #f8fafc;
}
</style>
