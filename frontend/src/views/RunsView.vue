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
  model: string
  created_at: string
  finished_at: string
  total_elapsed: number | null
  progress: { percent: number; done: number; total: number }
}

const router = useRouter()
const items = ref<Run[]>([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 20, kind: '', status: '' })

async function load() {
  loading.value = true
  try {
    const { data } = await http.get('/runs', {
      params: {
        page: query.page,
        page_size: query.page_size,
        kind: query.kind || undefined,
        status: query.status || undefined,
      },
    })
    items.value = data.items
    total.value = data.total
  } catch (error) {
    ElMessage.error(errorMessage(error, '加载运行记录失败'))
  } finally {
    loading.value = false
  }
}

function resetAndLoad() {
  query.page = 1
  load()
}

onMounted(load)
</script>

<template>
  <div>
    <h3 class="page-title">运行历史</h3>

    <div class="toolbar">
      <el-select v-model="query.kind" placeholder="全部类型" clearable style="width: 140px" @change="resetAndLoad">
        <el-option label="完整流水线" value="pipeline" />
        <el-option label="单 Agent" value="agent" />
        <el-option label="对话查询" value="query" />
      </el-select>
      <el-select v-model="query.status" placeholder="全部状态" clearable style="width: 140px" @change="resetAndLoad">
        <el-option label="排队中" value="pending" />
        <el-option label="运行中" value="running" />
        <el-option label="已完成" value="done" />
        <el-option label="失败" value="failed" />
        <el-option label="已取消" value="cancelled" />
      </el-select>
      <el-button @click="resetAndLoad">刷新</el-button>
    </div>

    <el-card shadow="never">
      <el-table
        :data="items"
        v-loading="loading"
        @row-click="(row: Run) => router.push(`/runs/${row.id}`)"
        style="cursor: pointer"
      >
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="类型" width="110">
          <template #default="{ row }">{{ kindMap[row.kind] || row.kind }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusMap[row.status]?.type || 'info'">{{ statusMap[row.status]?.label || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="model" label="模型" width="140" />
        <el-table-column prop="created_at" label="创建时间" width="180" />
        <el-table-column label="耗时(s)" width="100">
          <template #default="{ row }">{{ row.total_elapsed ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="进度" min-width="160">
          <template #default="{ row }">
            <el-progress :percentage="row.progress?.percent || 0" :stroke-width="8" />
          </template>
        </el-table-column>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="query.page"
          :page-size="query.page_size"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="load"
        />
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
