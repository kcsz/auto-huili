<script setup lang="ts">
import type { TaskTemplate } from "../types";

defineProps<{
  templates: TaskTemplate[];
  getReadiness: (template: TaskTemplate) => {
    ready: boolean;
    label: string;
    type: "success" | "warning" | "danger";
    detail: string;
  };
}>();

defineEmits<{
  edit: [template: TaskTemplate];
  remove: [id: number];
  refresh: [];
}>();
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>模板列表</h2>
      <el-button text @click="$emit('refresh')">刷新</el-button>
    </div>
    <div class="section-body">
      <el-table :data="templates" stripe class="admin-list-table">
        <el-table-column prop="id" label="ID" width="72" />
        <el-table-column prop="name" label="模板名称" min-width="180" />
        <el-table-column label="账号" min-width="160">
          <template #default="{ row }">{{ row.username || "-" }}</template>
        </el-table-column>
        <el-table-column label="动作配置" min-width="260">
          <template #default="{ row }">
            <span class="meta-line">
              优惠券={{ row.fetch_coupon }} / 持仓={{ row.get_position }} / IPO 查询={{ row.fetch_ipo }} / IPO 认购={{ row.subscribe_ipo }}
            </span>
          </template>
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
