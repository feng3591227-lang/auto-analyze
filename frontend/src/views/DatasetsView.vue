<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, type UploadRequestOptions } from 'element-plus'
import http, { errorMessage } from '../api/http'

interface Dataset {
  id: number
  name: string
  filename: string
  rows: number
  columns: string[]
  data_version: string
  created_at: string
}

const items = ref<Dataset[]>([])
const loading = ref(false)
const uploading = ref(false)
const previewVisible = ref(false)
const preview = ref<any>(null)

async function load() {
  loading.value = true
  try {
    items.value = (await http.get('/datasets')).data.items
  } catch (error) {
    ElMessage.error(errorMessage(error, '加载数据集失败'))
  } finally {
    loading.value = false
  }
}

async function upload(options: UploadRequestOptions) {
  const form = new FormData()
  form.append('file', options.file)
  uploading.value = true
  try {
    const { data } = await http.post('/datasets', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    ElMessage.success(`上传成功:${data.dataset.rows} 行 × ${data.dataset.columns.length} 列`)
    options.onSuccess(data)
    await load()
  } catch (error) {
    options.onError(error as any)
    ElMessage.error(errorMessage(error, '上传失败'))
  } finally {
    uploading.value = false
  }
}

async function openPreview(row: Dataset) {
  try {
    preview.value = (await http.get(`/datasets/${row.id}/preview`)).data
    previewVisible.value = true
  } catch (error) {
    ElMessage.error(errorMessage(error, '预览失败'))
  }
}

onMounted(load)
</script>

<template>
  <div>
    <h3 class="page-title">数据集</h3>

    <el-card shadow="never" style="margin-bottom: 16px">
      <el-upload
        drag
        :show-file-list="false"
        accept=".csv,.xlsx,.xls"
        :http-request="upload"
        :disabled="uploading"
      >
        <div class="upload-inner">
          <div class="upload-title">{{ uploading ? '上传解析中…' : '拖拽文件到此处,或点击上传' }}</div>
          <div class="muted">支持 CSV / Excel(.xlsx/.xls),最大 50MB。上传后自动转存为 CSV 并计算数据版本。</div>
        </div>
      </el-upload>
    </el-card>

    <el-card shadow="never">
      <el-table :data="items" v-loading="loading">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="名称" min-width="150" />
        <el-table-column prop="rows" label="行数" width="100" />
        <el-table-column label="列数" width="80">
          <template #default="{ row }">{{ row.columns.length }}</template>
        </el-table-column>
        <el-table-column prop="data_version" label="数据版本" width="180" />
        <el-table-column prop="created_at" label="上传时间" width="180" />
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button size="small" @click="openPreview(row)">预览</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="previewVisible" :title="preview?.dataset?.name || '数据预览'" width="90%" top="6vh">
      <template v-if="preview">
        <el-alert
          :title="`共 ${preview.rows} 行 × ${preview.columns_count} 列,展示前 ${preview.preview_limit} 行`"
          type="info"
          :closable="false"
          style="margin-bottom: 12px"
        />
        <div class="section-label">字段画像</div>
        <el-table :data="preview.columns" size="small" max-height="220" style="margin-bottom: 16px">
          <el-table-column prop="name" label="字段" min-width="120" />
          <el-table-column prop="dtype" label="类型" width="110" />
          <el-table-column prop="missing" label="缺失数" width="90" />
          <el-table-column label="缺失率" width="90">
            <template #default="{ row }">{{ (row.missing_rate * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column prop="unique" label="唯一值" width="90" />
        </el-table>
        <div class="section-label">数据样例</div>
        <el-table :data="preview.preview_rows" size="small" max-height="360">
          <el-table-column
            v-for="col in preview.columns"
            :key="col.name"
            :prop="col.name"
            :label="col.name"
            min-width="120"
            show-overflow-tooltip
          />
        </el-table>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.upload-inner {
  padding: 24px 0;
}
.upload-title {
  font-size: 14px;
  color: #303133;
  margin-bottom: 6px;
}
.section-label {
  font-weight: 600;
  margin: 8px 0;
  color: #303133;
}
</style>
