<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from './stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const isLogin = computed(() => route.name === 'login')

function onCommand(command: string) {
  if (command === 'logout') {
    auth.logout()
    router.push('/login')
  }
}
</script>

<template>
  <router-view v-if="isLogin" />
  <el-container v-else class="layout">
    <el-header class="app-header">
      <div class="brand">auto-analyze0<span>销售分析 Agent</span></div>
      <el-menu mode="horizontal" :default-active="route.path" router :ellipsis="false" class="app-menu">
        <el-menu-item index="/">仪表盘</el-menu-item>
        <el-menu-item index="/datasets">数据集</el-menu-item>
        <el-menu-item index="/runs">运行历史</el-menu-item>
        <el-menu-item index="/chat">对话查询</el-menu-item>
      </el-menu>
      <el-dropdown @command="onCommand">
        <span class="user-name">{{ auth.user?.display_name || auth.user?.username || '用户' }}</span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="logout">退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </el-header>
    <el-main class="app-main">
      <router-view />
    </el-main>
  </el-container>
</template>

<style>
body {
  margin: 0;
  background: #f5f7fa;
  font-family: system-ui, -apple-system, 'Microsoft YaHei', sans-serif;
}
.layout {
  min-height: 100vh;
}
.app-header {
  display: flex;
  align-items: center;
  gap: 24px;
  background: #fff;
  border-bottom: 1px solid #e5e7eb;
}
.brand {
  font-size: 18px;
  font-weight: 700;
  color: #303133;
  white-space: nowrap;
}
.brand span {
  font-size: 12px;
  font-weight: 400;
  color: #909399;
  margin-left: 8px;
}
.app-menu {
  flex: 1;
  border-bottom: none;
}
.user-name {
  cursor: pointer;
  color: #409eff;
}
.app-main {
  max-width: 1240px;
  width: 100%;
  margin: 0 auto;
  box-sizing: border-box;
}
.page-title {
  font-size: 20px;
  font-weight: 600;
  margin: 0 0 16px;
}
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.grow {
  flex: 1;
}
.muted {
  color: #909399;
  font-size: 12px;
}
</style>
