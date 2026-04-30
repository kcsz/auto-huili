<script setup lang="ts">
import type { Device } from "../types";

const props = defineProps<{
  devices: Device[];
  checkingDeviceIds: number[];
  initializingDeviceIds: number[];
  convertingDeviceIds: number[];
  assigningIndexDeviceIds: number[];
  repairingDeviceIds: number[];
}>();

defineEmits<{
  check: [device: Device];
  init: [device: Device];
  convert: [device: Device];
  assignIndex: [device: Device];
  repair: [device: Device];
  release: [device: Device];
  resetIdle: [device: Device];
  edit: [device: Device];
  remove: [id: number];
  refresh: [];
}>();

function parseMetadata(device: Device) {
  try {
    return JSON.parse(device.metadata_json || "{}");
  } catch {
    return {};
  }
}

function getLastCheck(device: Device) {
  return parseMetadata(device).last_check || null;
}

function getLastInit(device: Device) {
  return parseMetadata(device).last_init || null;
}

function getHealthType(device: Device) {
  const lastCheck = getLastCheck(device);
  if (lastCheck?.ok) return "success";
  if (device.status === "offline" || device.status === "error") return "danger";
  return "warning";
}

function getHealthText(device: Device) {
  const lastCheck = getLastCheck(device);
  if (lastCheck?.message) return lastCheck.message;
  return device.status || "未知";
}

function getConnectionText(device: Device) {
  if (device.device_type === "mumu") {
    return device.emulator_index !== null ? `MuMu #${device.emulator_index}` : "缺少 emulator_index";
  }
  return device.serial || "缺少 serial";
}

function canConvertToMumu(device: Device) {
  return device.device_type !== "mumu" || device.mode !== "local";
}

function needsEmulatorIndex(device: Device) {
  return device.device_type === "mumu" && (device.emulator_index === null || device.emulator_index === undefined);
}

function getRepairSuggestions(device: Device) {
  const lastCheck = getLastCheck(device);
  const support = lastCheck?.support || {};
  const suggestions: string[] = [];

  if (canConvertToMumu(device)) {
    suggestions.push("可以直接点“切换 MuMu”，自动改成 mumu / local 配置。");
  }
  if (needsEmulatorIndex(device)) {
    suggestions.push("可以直接点“补序号”，自动分配 emulator_index。");
  }

  if (device.device_type === "mumu") {
    if (!support.mumu_path_exists) {
      suggestions.push("请配置 MUMU_PATH，让后台能找到 MuMu 安装目录。");
    }
    if (needsEmulatorIndex(device)) {
      suggestions.push("MuMu 设备必须配置 emulator_index。");
    }
    if (device.mode !== "local") {
      suggestions.push("MuMu 建议使用 local 模式。");
    }
  } else if (!device.serial) {
    suggestions.push("非 MuMu 设备需要填写 serial，例如 127.0.0.1:7555。");
  }

  if (!support.adb_path) {
    suggestions.push("请安装 adb，或把 adb 所在目录加入 PATH。");
  }
  if (!support.uiautomator2_installed) {
    suggestions.push("请安装 uiautomator2：pip install uiautomator2。");
  }
  if (!suggestions.length) {
    suggestions.push("先点一次检查，再根据返回结果继续处理。");
  }
  return suggestions;
}

function getCheckDetails(device: Device) {
  const lastCheck = getLastCheck(device);
  return Array.isArray(lastCheck?.details) ? lastCheck.details : [];
}
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>设备列表</h2>
      <el-button text @click="$emit('refresh')">刷新</el-button>
    </div>
    <div class="section-body">
      <el-table :data="props.devices" stripe class="device-table admin-list-table">
        <el-table-column prop="id" label="ID" width="72" />
        <el-table-column prop="name" label="设备名" min-width="140" />
        <el-table-column prop="device_type" label="类型" width="100" />
        <el-table-column prop="mode" label="模式" width="100" />
        <el-table-column label="连接信息" min-width="180">
          <template #default="{ row }">
            <div class="device-table-stack">
              <span class="device-table-main">{{ getConnectionText(row) }}</span>
              <span class="device-table-meta">{{ row.last_seen_at || "未检查" }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="健康状态" min-width="240">
          <template #default="{ row }">
            <div class="device-table-stack">
              <el-tag :type="getHealthType(row)">{{ row.status }}</el-tag>
              <span class="device-table-meta">{{ getHealthText(row) }}</span>
              <span v-if="getLastInit(row)?.message" class="device-table-meta">初始化：{{ getLastInit(row).message }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="修复建议" min-width="320">
          <template #default="{ row }">
            <div class="device-table-suggestion-list">
              <div v-for="item in getRepairSuggestions(row)" :key="item" class="device-table-suggestion">{{ item }}</div>
              <div
                v-for="detail in getCheckDetails(row)"
                :key="`${detail.name}-${detail.message}`"
                class="device-table-meta"
              >
                {{ detail.name }}：{{ detail.message }}
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="当前任务" min-width="120">
          <template #default="{ row }">{{ row.current_task_id ? `#${row.current_task_id}` : "空闲" }}</template>
        </el-table-column>
        <el-table-column label="操作" width="460" fixed="right">
          <template #default="{ row }">
            <el-space wrap>
              <el-button
                size="small"
                type="primary"
                plain
                :loading="props.repairingDeviceIds.includes(row.id)"
                @click="$emit('repair', row)"
              >
                一键修复
              </el-button>
              <el-button
                v-if="canConvertToMumu(row)"
                size="small"
                type="success"
                :loading="props.convertingDeviceIds.includes(row.id)"
                @click="$emit('convert', row)"
              >
                切换 MuMu
              </el-button>
              <el-button
                v-if="needsEmulatorIndex(row)"
                size="small"
                :loading="props.assigningIndexDeviceIds.includes(row.id)"
                @click="$emit('assignIndex', row)"
              >
                补序号
              </el-button>
              <el-button
                size="small"
                type="primary"
                :loading="props.checkingDeviceIds.includes(row.id)"
                @click="$emit('check', row)"
              >
                检查
              </el-button>
              <el-button
                size="small"
                :loading="props.initializingDeviceIds.includes(row.id)"
                @click="$emit('init', row)"
              >
                初始化
              </el-button>
              <el-button
                v-if="row.current_task_id"
                size="small"
                type="warning"
                @click="$emit('release', row)"
              >
                释放占用
              </el-button>
              <el-button
                v-if="row.status === 'error' || row.status === 'offline' || row.status === 'busy' || row.current_task_id"
                size="small"
                type="danger"
                plain
                @click="$emit('resetIdle', row)"
              >
                重置为空闲
              </el-button>
              <el-button size="small" @click="$emit('edit', row)">编辑</el-button>
              <el-button size="small" type="danger" @click="$emit('remove', row.id)">删除</el-button>
            </el-space>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </section>
</template>
