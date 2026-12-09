<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import MarkdownIt from 'markdown-it'
import http, { errorMessage } from '../api/http'
import { structuredToMarkdown } from '../utils'

interface Dataset {
  id: number
  name: string
  rows: number
}

const datasets = ref<Dataset[]>([])
const datasetId = ref<number>()
const messages = ref<{ role: 'user' | 'assistant'; html: string }[]>([])
const question = ref('')
const sending = ref(false)
const history = ref<any[]>([])
const scrollBox = ref<HTMLElement>()
const md = new MarkdownIt({ linkify: true, breaks: true })

async function loadDatasets() {
  try {
    datasets.value = (await http.get('/datasets')).data.items
    if (datasets.value.length) datasetId.value = datasets.value[0].id
  } catch (error) {
    ElMessage.error(errorMessage(error, '加载数据集失败'))
  }
}

async function scrollToBottom() {
  await nextTick()
  scrollBox.value?.scrollTo({ top: scrollBox.value.scrollHeight, behavior: 'smooth' })
}

async function poll(runId: number) {
  for (let index = 0; index < 300; index += 1) {
    const { data } = await http.get(`/runs/${runId}`)
    const run = data.run
    if (!['pending', 'running'].includes(run.status)) {
      return run
    }
    await new Promise((resolve) => setTimeout(resolve, 2000))
  }
  throw new Error('等待超时')
}

async function send() {
  const text = question.value.trim()
  if (!text || sending.value) return
  if (!datasetId.value) {
    ElMessage.warning('请先上传并选择数据集')
    return
  }
  messages.value.push({ role: 'user', html: md.render(text) })
  question.value = ''
  sending.value = true
  await scrollToBottom()
  try {
    const { data } = await http.post('/runs', {
      kind: 'query',
      dataset_id: datasetId.value,
      question: text,
      history: history.value,
    })
    const run = await poll(data.run.id)
    if (run.status === 'done') {
      history.value = run.result?.history || history.value
      messages.value.push({ role: 'assistant', html: md.render(structuredToMarkdown(run.answer || '')) })
    } else if (run.status === 'cancelled') {
      messages.value.push({ role: 'assistant', html: md.render('本次查询已取消。') })
    } else {
      messages.value.push({
        role: 'assistant',
        html: md.render(`执行失败:${(run.error || '未知错误').slice(0, 300)}`),
      })
    }
  } catch (error) {
    messages.value.push({ role: 'assistant', html: md.render(`请求失败:${errorMessage(error)}`) })
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

function resetConversation() {
  messages.value = []
  history.value = []
}

onMounted(loadDatasets)
</script>

<template>
  <div>
    <h3 class="page-title">对话查询</h3>

    <div class="toolbar">
      <el-select v-model="datasetId" placeholder="选择数据集" style="width: 280px">
        <el-option v-for="ds in datasets" :key="ds.id" :label="`${ds.name}(${ds.rows} 行)`" :value="ds.id" />
      </el-select>
      <el-button @click="resetConversation">清空对话</el-button>
      <span class="muted">问答由百炼模型实时调用 7 个分析工具完成,每次回答都可能耗时 10-60s。</span>
    </div>

    <el-card shadow="never" class="chat-card">
      <div ref="scrollBox" class="chat-box">
        <el-empty v-if="!messages.length" description="试试问:最近三个月的营收趋势如何?哪个区域表现最好?" />
        <div v-for="(message, index) in messages" :key="index" :class="['bubble-row', message.role]">
          <div :class="['bubble', message.role]">
            <div class="markdown-body" v-html="message.html" />
          </div>
        </div>
        <div v-if="sending" class="bubble-row assistant">
          <div class="bubble assistant thinking">分析中,正在调用工具…</div>
        </div>
      </div>

      <div class="composer">
        <el-input
          v-model="question"
          type="textarea"
          :rows="2"
          resize="none"
          placeholder="输入你的问题,Enter 发送,Shift+Enter 换行"
          @keydown.enter.exact.prevent="send"
        />
        <el-button type="primary" :loading="sending" style="height: 100%" @click="send">发送</el-button>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.chat-card {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 220px);
}
.chat-card :deep(.el-card__body) {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 0;
}
.chat-box {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.bubble-row {
  display: flex;
}
.bubble-row.user {
  justify-content: flex-end;
}
.bubble {
  max-width: 76%;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 14px;
  line-height: 1.7;
}
.bubble.user {
  background: #409eff;
  color: #fff;
}
.bubble.assistant {
  background: #f4f4f5;
  color: #303133;
}
.bubble.thinking {
  color: #909399;
}
.composer {
  display: flex;
  gap: 12px;
  padding: 12px 16px;
  border-top: 1px solid #ebeef5;
}
.markdown-body :deep(table) {
  border-collapse: collapse;
  margin: 6px 0;
}
.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: 1px solid #dcdfe6;
  padding: 4px 8px;
  font-size: 13px;
}
</style>
