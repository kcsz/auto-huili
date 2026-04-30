<script setup lang="ts">
import type { Account } from "../types";

defineProps<{
  accounts: Account[];
  getReadiness: (account: Account) => {
    ready: boolean;
    label: string;
    type: "success" | "warning" | "danger";
    detail: string;
  };
}>();

defineEmits<{
  edit: [account: Account];
  remove: [id: number];
  refresh: [];
}>();
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>账号列表</h2>
      <el-button text @click="$emit('refresh')">刷新</el-button>
    </div>
    <div class="section-body">
      <el-table :data="accounts" stripe class="admin-list-table">
        <el-table-column prop="id" label="ID" width="72" />
        <el-table-column prop="username" label="账号" min-width="150" />
        <el-table-column prop="real_name" label="姓名" min-width="120" />
        <el-table-column label="设备" min-width="160">
          <template #default="{ row }">{{ row.device_name || "-" }}</template>
        </el-table-column>
        <el-table-column label="密码" width="100">
          <template #default="{ row }">{{ row.has_password ? "已配置" : "缺失" }}</template>
        </el-table-column>
        <el-table-column label="完成度" min-width="190">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-tag :type="getReadiness(row).type">{{ getReadiness(row).label }}</el-tag>
              <span class="meta-line">{{ getReadiness(row).detail }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <el-space>
              <el-button size="small" @click="$emit('edit', row)">编辑</el-button>
              <el-button size="small" type="danger" @click="$emit('remove', row.id)">删除</el-button>
            </el-space>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </section>
</template>
