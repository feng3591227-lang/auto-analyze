<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http, { errorMessage } from '../api/http'
import { kindMap, statusMap } from '../utils'

interface Run {
  id: number
  kind: string
  status: string
  created_at: string
  model: string
  progress: { percent: number }
}
interface Dataset {
  id: number
  name: string
  rows: number
}
interface AgentMeta {
  name: string
  label: string
  desc: string
}

const router = useRouter()
const datasets = ref<Dataset[]>([])
const runs = ref<Run[]>([])
const totalRuns = ref(0)
const agents = ref<AgentMeta[]>([])
const pipelineOrder = ref<string[]>([])
const models = ref<string[]>([])
const dialogVisible = ref(false)
const creating = ref(false)
const form = reactive({ dataset_id: undefined as number | undefined, model: '', stages: [] as string[] })

function labelOf(name: string) {
  return agents.value.find((agent) => agent.name === name)?.label || name
}

async function load() {
  const [ds, rn, meta, md] = await Promise.all([
    http.get('/datasets'),
    http.get('/runs', { params: { page_size: 5 } }),
    http.get('/meta/agents'),
    http.get('/meta/models'),
  ])
  datasets.value = ds.data.items
  runs.value = rn.data.items
  totalRuns.value = rn.data.total
  agents.value = meta.data.agents
  pipelineOrder.value = meta.data.pipeline_order
  models.value = md.data.models
  form.model = md.data.default_model
  form.stages = [...meta.data.pipeline_order]
}

async function createRun() {
  if (!form.dataset_id) {
    ElMessage.warning('请选择数据集')
    return
  }
  if (!form.stages.length) {
    ElMessage.warning('至少选择一个环节')
    return
  }
  creating.value = true
  try {
    const { data } = await http.post('/runs', {
      kind: 'pipeline',
      dataset_id: form.dataset_id,
      model: form.model,
      stages: form.stages,
    })
    dialogVisible.value = false
    router.push(`/runs/${data.run.id}`)
  } catch (error) {
    ElMessage.error(errorMessage(error, '创建任务失败'))
  } finally {
    creating.value = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <h3 class="page-title">仪表盘</h3>
    <el-row :gutter="16" style="margin-bottom: 16px">
      <el-col :span="8">
        <el-card shadow="never"><div class="stat">{{ datasets.length }}<span>数据集</span></div></el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never"><div class="stat">{{ totalRuns }}<span>累计运行</span></div></el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never"><div class="stat">{{ pipelineOrder.length }}<span>流水线环节</span></div></el-card>
      </el-col>
    </el-row>

    <el-card shadow="never">
      <div class="toolbar">
        <strong class="grow">最近运行</strong>
        <el-button type="primary" @click="dialogVisible = true">新建流水线分析</el-button>
      </div>
      <el-table :data="runs" @row-click="(row: Run) => router.push(`/runs/${row.id}`)" style="cursor: pointer">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="类型" width="120">
          <template #default="{ row }">{{ kindMap[row.kind] || row.kind }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusMap[row.status]?.type || 'info'">{{ statusMap[row.status]?.label || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="model" label="模型" width="140" />
        <el-table-column prop="created_at" label="创建时间" width="180" />
        <el-table-column label="进度">
          <template #default="{ row }">
            <el-progress :percentage="row.progress?.percent || 0" :stroke-width="8" />
          </template>
        </el-table-column>
      </el-table>
      <div style="text-align: right; margin-top: 8px">
        <el-button link type="primary" @click="router.push('/runs')">查看全部 →</el-button>
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" title="新建流水线分析" width="520px">
      <el-form label-width="90px">
        <el-form-item label="数据集">
          <el-select v-model="form.dataset_id" placeholder="选择数据集" style="width: 100%">
            <el-option v-for="ds in datasets" :key="ds.id" :label="`${ds.name}(${ds.rows} 行)`" :value="ds.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="模型">
          <el-select v-model="form.model" style="width: 100%">
            <el-option v-for="m in models" :key="m" :label="m" :value="m" />
          </el-select>
        </el-form-item>
        <el-form-item label="环节">
          <el-checkbox-group v-model="form.stages">
            <el-checkbox v-for="name in pipelineOrder" :key="name" :value="name">{{ labelOf(name) }}</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="createRun">开始分析</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.stat {
  font-size: 28px;
  font-weight: 700;
  color: #303133;
}
.stat span {
  font-size: 13px;
  font-weight: 400;
  color: #909399;
  margin-left: 8px;
}
</style>
