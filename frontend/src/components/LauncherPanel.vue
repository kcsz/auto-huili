<script setup lang="ts">
import { computed, reactive, watch } from "vue";
import type { Account, Device, LauncherStatus, PreflightSummary, SetupEnvSummary, TaskTemplate } from "../types";

type AdminPanel = "accounts" | "devices" | "templates" | "tasks";

const props = defineProps<{
  status: LauncherStatus | null;
  preflight: PreflightSummary | null;
  setupEnv: SetupEnvSummary | null;
  guidedLaunchState: {
    running: boolean;
    current_step: string;
    message: string;
    error: string;
    steps: Array<{
      key: string;
      label: string;
      status: "pending" | "running" | "success" | "error";
      detail: string;
    }>;
    device_results: Array<{
      device_id: number;
      device_name: string;
      status: "pending" | "running" | "success" | "error";
      stage: "convert" | "assign_index" | "check" | "init" | "done";
      detail: string;
      suggestion: string;
    }>;
  };
  accounts: Account[];
  devices: Device[];
  templates: TaskTemplate[];
  checkingDeviceIds: number[];
  initializingDeviceIds: number[];
  convertingDeviceIds: number[];
  assigningIndexDeviceIds: number[];
  loading: boolean;
}>();

const emit = defineEmits<{
  refresh: [];
  guidedLaunch: [];
  startStack: [];
  startWorker: [];
  stopWorker: [];
  restartWorker: [];
  saveEnv: [items: Record<string, string>];
  prepareDevices: [];
  openPanel: [panel: AdminPanel];
  importExcel: [];
  createDefaultTemplate: [];
  createSampleTask: [];
  checkDevice: [device: Device];
  initDevice: [device: Device];
  convertDevice: [device: Device];
  assignIndex: [device: Device];
}>();

const envForm = reactive<Record<string, string>>({});

watch(
  () => props.setupEnv,
  (value) => {
    for (const item of value?.items || []) {
      envForm[item.key] = item.value || "";
    }
  },
  { immediate: true },
);

const envProgress = computed(() => {
  const items = props.setupEnv?.items || [];
  return {
    valid: items.filter((item) => item.valid).length,
    total: items.length,
  };
});

const launcherSteps = computed(() => {
  const preflight = props.preflight;
  const status = props.status;
  return [
    {
      key: "env",
      label: "环境配置",
      state: preflight?.env.adb_ready && preflight?.env.mumu_path_exists ? "success" : "warning",
      detail: `已校验 ${envProgress.value.valid} / ${envProgress.value.total} 项`,
    },
    {
      key: "device",
      label: "设备准备",
      state: (preflight?.counts.devices_idle || 0) > 0 ? "success" : "warning",
      detail: `空闲设备 ${preflight?.counts.devices_idle || 0} / ${preflight?.counts.devices_total || 0}`,
    },
    {
      key: "worker",
      label: "任务执行器",
      state: status?.worker.running ? "success" : "warning",
      detail: status?.worker.running ? `PID ${status.worker.pid || "-"}` : "尚未启动",
    },
    {
      key: "task",
      label: "任务入口",
      state:
        (preflight?.counts.accounts_ready || 0) > 0 && (preflight?.counts.templates_ready || 0) > 0
          ? "success"
          : "warning",
      detail: `可用账号 ${preflight?.counts.accounts_ready || 0}，可用模板 ${preflight?.counts.templates_ready || 0}`,
    },
  ];
});

const blockers = computed(() => {
  const preflight = props.preflight;
  const items: Array<{ label: string; detail: string; action: AdminPanel | null }> = [];
  if (!preflight) return items;

  if (!preflight.env.mumu_path_exists) {
    items.push({ label: "MuMu 路径不可用", detail: "请先检查 .env 中的 MUMU_PATH。", action: null });
  }
  if (!preflight.env.adb_ready) {
    items.push({ label: "ADB 未就绪", detail: "当前还无法连通安卓设备执行链路。", action: null });
  }
  if (!preflight.env.uiautomator2_ready) {
    items.push({ label: "uiautomator2 未就绪", detail: "设备初始化可能失败，建议优先处理运行环境。", action: null });
  }
  if ((preflight.counts.accounts_total || 0) === 0) {
    items.push({ label: "还没有账号", detail: "先在账号管理里录入至少一个账号。", action: "accounts" });
  } else if ((preflight.counts.accounts_ready || 0) === 0) {
    items.push({ label: "账号未就绪", detail: "账号缺少密码或默认设备绑定。", action: "accounts" });
  }
  if ((preflight.counts.devices_total || 0) === 0) {
    items.push({ label: "还没有设备", detail: "先在设备管理里录入 MuMu 设备。", action: "devices" });
  } else if ((preflight.counts.devices_idle || 0) === 0) {
    items.push({ label: "没有空闲设备", detail: "请先检查设备连通性并完成初始化。", action: "devices" });
  }
  if ((preflight.counts.templates_total || 0) === 0) {
    items.push({ label: "还没有模板", detail: "先创建默认模板，或手动配置任务模板。", action: "templates" });
  } else if ((preflight.counts.templates_ready || 0) === 0) {
    items.push({ label: "模板未就绪", detail: "模板缺少账号设备或执行动作。", action: "templates" });
  }

  return items;
});

const nextAction = computed(() => {
  if (blockers.value.length) {
    return blockers.value[0];
  }
  if (!props.status?.worker.running) {
    return {
      label: "启动 Worker",
      detail: "环境和资源已基本就绪，下一步建议先拉起任务执行器。",
      action: null as AdminPanel | null,
    };
  }
  return {
    label: "去任务中心建任务",
    detail: "当前已经具备执行条件，可以直接创建并观察任务。",
    action: "tasks" as AdminPanel,
  };
});

const guidedLaunchReport = computed(() => {
  const results = props.guidedLaunchState.device_results || [];
  const successCount = results.filter((item) => item.status === "success").length;
  const failedItems = results.filter((item) => item.status === "error");
  const runningCount = results.filter((item) => item.status === "running").length;
  const pendingCount = results.filter((item) => item.status === "pending").length;

  let summary = "尚未执行一键启动。";
  let suggestion = "建议先完成环境配置，然后执行一次一键启动。";

  if (props.guidedLaunchState.running) {
    summary = `正在处理 ${results.length} 台设备，已完成 ${successCount} 台。`;
    suggestion = "可以停留在当前页面观察步骤和设备处理进度。";
  } else if (failedItems.length) {
    summary = `共处理 ${results.length} 台设备，成功 ${successCount} 台，失败 ${failedItems.length} 台。`;
    suggestion = failedItems[0]?.suggestion || "建议先处理失败设备后再重试一键启动。";
  } else if (results.length) {
    summary = `共处理 ${results.length} 台设备，全部完成。`;
    suggestion = props.status?.worker.running ? "可以直接前往任务中心创建任务。" : "建议继续启动 Worker 或服务栈。";
  }

  return {
    total: results.length,
    successCount,
    failedCount: failedItems.length,
    runningCount,
    pendingCount,
    failedNames: failedItems.map((item) => item.device_name),
    summary,
    suggestion,
  };
});

const guidedLaunchButtonText = computed(() => {
  if (props.guidedLaunchState.running) return "启动中...";
  if (props.guidedLaunchState.steps.length || props.guidedLaunchState.message || props.guidedLaunchState.error) {
    return "重新预检并启动";
  }
  return "一键预检并启动";
});

function submitEnv() {
  emit("saveEnv", { ...envForm });
}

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
  if (lastCheck?.message === "device is reachable") return "设备连接正常";
  if (lastCheck?.message) return lastCheck.message;
  return getDeviceStatusText(device.status);
}

function getConnectionText(device: Device) {
  if (device.device_type === "mumu") {
    return device.emulator_index !== null ? `MuMu #${device.emulator_index}` : "缺少 emulator_index";
  }
  return device.serial || "缺少 serial";
}

function getDeviceTypeText(deviceType: string | null | undefined) {
  if (deviceType === "mumu") return "MuMu 模拟器";
  if (deviceType === "android") return "安卓设备";
  if (deviceType === "remote") return "远程设备";
  return deviceType || "未知类型";
}

function getDeviceModeText(mode: string | null | undefined) {
  if (mode === "local") return "本地模式";
  if (mode === "remote") return "远程模式";
  if (mode === "http") return "HTTP 模式";
  return mode || "未知模式";
}

function getDeviceStatusText(status: string | null | undefined) {
  if (status === "idle") return "空闲";
  if (status === "running") return "执行中";
  if (status === "offline") return "离线";
  if (status === "error") return "异常";
  if (status === "ready") return "已就绪";
  return status || "未知";
}

function canConvertToMumu(device: Device) {
  return device.device_type !== "mumu" || device.mode !== "local";
}

function needsEmulatorIndex(device: Device) {
  return device.device_type === "mumu" && (device.emulator_index === null || device.emulator_index === undefined);
}

function getRecommendedAction(device: Device) {
  const lastCheck = getLastCheck(device);
  const lastInit = getLastInit(device);

  if (canConvertToMumu(device)) {
    return {
      key: "convert",
      label: "先切换 MuMu",
      detail: "当前不是 MuMu 本地设备，建议先统一切到 MuMu 本地模式。",
    };
  }
  if (needsEmulatorIndex(device)) {
    return {
      key: "assign",
      label: "先补序号",
      detail: "当前缺少 emulator_index，后续检查和初始化都会受影响。",
    };
  }
  if (!lastCheck?.ok || device.status === "offline" || device.status === "error") {
    return {
      key: "check",
      label: "先做检查",
      detail: "先确认 ADB、模拟器和设备连通性是否正常。",
    };
  }
  if (!lastInit?.ok) {
    return {
      key: "init",
      label: "建议初始化",
      detail: "设备已连通，但还没有完成运行环境初始化。",
    };
  }
  return {
    key: "ready",
    label: "可直接使用",
    detail: "该设备已经通过检查并完成初始化，可以直接执行任务。",
  };
}

function stepTagType(state: string) {
  if (state === "success") return "success";
  if (state === "danger" || state === "error") return "danger";
  if (state === "running") return "warning";
  return "info";
}

function stepStatusText(state: string) {
  if (state === "success") return "完成";
  if (state === "running") return "进行中";
  if (state === "error") return "失败";
  return "待执行";
}

function deviceResultStatusText(state: string) {
  if (state === "success") return "成功";
  if (state === "running") return "处理中";
  if (state === "error") return "失败";
  return "待处理";
}

function stageLabel(stage: string) {
  if (stage === "convert") return "切换 MuMu";
  if (stage === "assign_index") return "分配序号";
  if (stage === "check") return "设备检查";
  if (stage === "init") return "初始化";
  if (stage === "done") return "准备完成";
  return stage;
}
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>启动台</h2>
      <el-space wrap>
        <el-button size="small" :loading="loading" @click="$emit('refresh')">刷新状态</el-button>
        <el-button
          type="primary"
          size="small"
          :loading="loading"
          :disabled="props.guidedLaunchState.running"
          @click="$emit('guidedLaunch')"
        >
          {{ guidedLaunchButtonText }}
        </el-button>
      </el-space>
    </div>

    <div class="section-body">
      <div class="launcher-grid">
        <div class="preflight-item">
          <span class="muted">后台服务</span>
          <strong>{{ status?.admin.running ? "运行中" : "已停止" }}</strong>
          <span class="meta-line">{{ status?.admin.url || "-" }}</span>
        </div>
        <div class="preflight-item">
          <span class="muted">任务 Worker</span>
          <strong>{{ status?.worker.running ? "运行中" : "已停止" }}</strong>
          <span class="meta-line">PID {{ status?.worker.pid || "-" }}</span>
        </div>
        <div class="preflight-item">
          <span class="muted">Python 环境</span>
          <strong>{{ status?.environment.python || "-" }}</strong>
          <span class="meta-line">当前运行时</span>
        </div>
        <div class="preflight-item">
          <span class="muted">系统就绪</span>
          <strong>{{ preflight?.ready ? "已就绪" : "待完善" }}</strong>
          <span class="meta-line">预检摘要</span>
        </div>
      </div>

      <div class="preflight-tags">
        <el-tag :type="status?.environment.frontend_ready ? 'success' : 'danger'">前端产物</el-tag>
        <el-tag :type="status?.environment.config_db_exists ? 'success' : 'warning'">配置数据库</el-tag>
        <el-tag :type="status?.environment.adb_ready ? 'success' : 'danger'">ADB</el-tag>
        <el-tag :type="status?.environment.mumu_path_exists ? 'success' : 'warning'">MuMu 路径</el-tag>
      </div>

      <div class="panel launcher-setup-panel launcher-toolbox-panel">
        <div class="section-head">
          <h2>一键启动反馈</h2>
          <span class="meta-line">点击后这里会持续显示过程，不用猜卡在哪一步</span>
        </div>
        <div class="section-body">
          <div class="stage-title-row">
            <strong>{{ guidedLaunchState.message || "尚未开始一键启动" }}</strong>
            <el-tag :type="guidedLaunchState.running ? 'warning' : guidedLaunchState.error ? 'danger' : 'info'">
              {{ guidedLaunchState.running ? "进行中" : guidedLaunchState.error ? "失败" : "待执行" }}
            </el-tag>
          </div>
          <div v-if="guidedLaunchState.error" class="meta-line">{{ guidedLaunchState.error }}</div>

          <div class="issue-card" :data-severity="guidedLaunchReport.failedCount ? 'danger' : 'success'">
            <div class="stage-title-row">
              <strong>执行报告</strong>
              <el-tag :type="guidedLaunchReport.failedCount ? 'danger' : guidedLaunchReport.total ? 'success' : 'info'">
                {{
                  guidedLaunchReport.failedCount
                    ? "存在失败"
                    : guidedLaunchReport.total
                      ? "执行完成"
                      : "尚未执行"
                }}
              </el-tag>
            </div>
            <div class="meta-line">{{ guidedLaunchReport.summary }}</div>
            <div class="meta-line">成功 {{ guidedLaunchReport.successCount }}，失败 {{ guidedLaunchReport.failedCount }}，处理中 {{ guidedLaunchReport.runningCount }}，待处理 {{ guidedLaunchReport.pendingCount }}</div>
            <div v-if="guidedLaunchReport.failedNames.length" class="meta-line">
              失败设备：{{ guidedLaunchReport.failedNames.join("、") }}
            </div>
            <div class="meta-line">建议动作：{{ guidedLaunchReport.suggestion }}</div>
          </div>

          <div v-if="guidedLaunchState.steps.length" class="launcher-shortcut-grid">
            <div v-for="step in guidedLaunchState.steps" :key="step.key" class="launcher-shortcut-card">
              <div class="stage-title-row">
                <strong>{{ step.label }}</strong>
                <el-tag :type="stepTagType(step.status)">
                  {{ stepStatusText(step.status) }}
                </el-tag>
              </div>
              <div class="meta-line">{{ step.detail }}</div>
            </div>
          </div>

          <div v-if="guidedLaunchState.device_results.length" class="launcher-shortcut-grid">
            <div v-for="item in guidedLaunchState.device_results" :key="item.device_id" class="launcher-shortcut-card">
              <div class="stage-title-row">
                <strong>{{ item.device_name }}</strong>
                <el-tag :type="stepTagType(item.status)">
                  {{ deviceResultStatusText(item.status) }}
                </el-tag>
              </div>
              <div class="meta-line">当前阶段：{{ stageLabel(item.stage) }}</div>
              <div class="meta-line">{{ item.detail }}</div>
              <div class="meta-line">{{ item.suggestion }}</div>
            </div>
          </div>
        </div>
      </div>

      <div class="panel launcher-setup-panel launcher-toolbox-panel">
        <div class="section-head">
          <h2>启动步骤</h2>
          <span class="meta-line">现在系统卡在哪，一眼能看清</span>
        </div>
        <div class="section-body">
          <div class="issue-card launcher-compact-issue" :data-severity="blockers.length ? 'danger' : 'success'">
            <div class="stage-title-row">
              <strong>{{ nextAction.label }}</strong>
              <el-tag :type="blockers.length ? 'danger' : 'success'">
                {{ blockers.length ? "存在阻塞" : "可以继续执行" }}
              </el-tag>
            </div>
            <div class="meta-line">{{ nextAction.detail }}</div>
            <el-button v-if="nextAction.action" size="small" type="primary" @click="$emit('openPanel', nextAction.action)">
              打开对应页面
            </el-button>
          </div>

          <div class="launcher-shortcut-grid">
            <div v-for="step in launcherSteps" :key="step.key" class="launcher-shortcut-card">
              <div class="stage-title-row">
                <strong>{{ step.label }}</strong>
                <el-tag :type="stepTagType(step.state)">
                  {{ step.state === "success" ? "已就绪" : "待处理" }}
                </el-tag>
              </div>
              <div class="meta-line">{{ step.detail }}</div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="blockers.length" class="panel launcher-setup-panel">
        <div class="section-head">
          <h2>阻塞清单</h2>
          <span class="meta-line">失败时先看这里，不用自己拼线索</span>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div v-for="item in blockers" :key="`${item.label}-${item.detail}`" class="launcher-shortcut-card">
              <div class="stage-title-row">
                <strong>{{ item.label }}</strong>
                <el-button v-if="item.action" size="small" text @click="$emit('openPanel', item.action)">去处理</el-button>
              </div>
              <div class="meta-line">{{ item.detail }}</div>
            </div>
          </div>
        </div>
      </div>

      <el-space wrap class="launcher-actions launcher-primary-actions">
        <el-button size="small" type="warning" :loading="loading" @click="$emit('prepareDevices')">仅准备设备</el-button>
        <el-button size="small" type="success" :loading="loading" @click="$emit('startWorker')">启动 Worker</el-button>
        <el-button size="small" :loading="loading" @click="$emit('restartWorker')">重启 Worker</el-button>
        <el-button size="small" type="danger" :loading="loading" @click="$emit('stopWorker')">停止 Worker</el-button>
        <el-button size="small" plain :loading="loading" @click="$emit('startStack')">仅启动服务栈</el-button>
        <el-button v-if="status?.admin.url" size="small" plain tag="a" :href="status.admin.url" target="_blank">
          打开后台
        </el-button>
      </el-space>

      <div class="panel launcher-setup-panel">
        <div class="section-head">
          <h2>高级工具</h2>
          <span class="meta-line">默认只保留日常启动动作，补齐配置和逐台处理收在这里</span>
        </div>
        <div class="section-body">
          <el-collapse class="launcher-toolbox">
            <el-collapse-item name="shortcut">
              <template #title>
                <span class="launcher-toolbox-title">快捷补齐</span>
              </template>
              <el-space wrap class="launcher-actions">
                <el-button size="small" :loading="loading" @click="$emit('importExcel')">导入 Excel 到数据库</el-button>
                <el-button
                  size="small"
                  type="primary"
                  :loading="loading"
                  :disabled="!(accounts.length && devices.length)"
                  @click="$emit('createDefaultTemplate')"
                >
                  创建默认模板
                </el-button>
                <el-button
                  size="small"
                  type="success"
                  :loading="loading"
                  :disabled="!(accounts.length && templates.length)"
                  @click="$emit('createSampleTask')"
                >
                  创建示例任务
                </el-button>
              </el-space>

              <div class="launcher-shortcut-grid">
                <div class="launcher-shortcut-card">
                  <div class="stage-title-row">
                    <strong class="shortcut-card-title" style="color: #162638">账号</strong>
                    <el-tag :type="(preflight?.counts.accounts_total || 0) > 0 ? 'success' : 'danger'">
                      {{ preflight?.counts.accounts_total || 0 }}
                    </el-tag>
                  </div>
                  <div class="meta-line" style="color: #425468">
                    已就绪 {{ preflight?.counts.accounts_ready || 0 }} / {{ preflight?.counts.accounts_total || 0 }}
                  </div>
                  <el-button size="small" @click="$emit('openPanel', 'accounts')">打开账号管理</el-button>
                </div>

                <div class="launcher-shortcut-card">
                  <div class="stage-title-row">
                    <strong class="shortcut-card-title" style="color: #162638">设备</strong>
                    <el-tag :type="(preflight?.counts.devices_total || 0) > 0 ? 'success' : 'danger'">
                      {{ preflight?.counts.devices_total || 0 }}
                    </el-tag>
                  </div>
                  <div class="meta-line" style="color: #425468">
                    空闲 {{ preflight?.counts.devices_idle || 0 }} / {{ preflight?.counts.devices_total || 0 }}
                  </div>
                  <el-button size="small" @click="$emit('openPanel', 'devices')">打开设备管理</el-button>
                </div>

                <div class="launcher-shortcut-card">
                  <div class="stage-title-row">
                    <strong class="shortcut-card-title" style="color: #162638">模板</strong>
                    <el-tag :type="(preflight?.counts.templates_total || 0) > 0 ? 'success' : 'danger'">
                      {{ preflight?.counts.templates_total || 0 }}
                    </el-tag>
                  </div>
                  <div class="meta-line" style="color: #425468">
                    已就绪 {{ preflight?.counts.templates_ready || 0 }} / {{ preflight?.counts.templates_total || 0 }}
                  </div>
                  <el-button size="small" @click="$emit('openPanel', 'templates')">打开模板管理</el-button>
                </div>

                <div class="launcher-shortcut-card">
                  <div class="stage-title-row">
                    <strong class="shortcut-card-title" style="color: #162638">任务</strong>
                    <el-tag :type="(preflight?.counts.queued_tasks || 0) > 0 ? 'warning' : 'info'">
                      {{ preflight?.counts.queued_tasks || 0 }}
                    </el-tag>
                  </div>
                  <div class="meta-line" style="color: #425468">
                    排队 {{ preflight?.counts.queued_tasks || 0 }} / 运行中 {{ preflight?.counts.running_tasks || 0 }}
                  </div>
                  <el-button size="small" @click="$emit('openPanel', 'tasks')">打开任务中心</el-button>
                </div>
              </div>
            </el-collapse-item>

            <el-collapse-item name="env">
              <template #title>
                <span class="launcher-toolbox-title">环境配置向导</span>
              </template>
              <div class="env-guide-path">{{ setupEnv?.env_file || ".env" }}</div>
              <div class="env-guide-summary">已校验 {{ envProgress.valid }} / {{ envProgress.total }} 项</div>
              <div class="launcher-form-grid">
                <div v-for="item in setupEnv?.items || []" :key="item.key" class="launcher-form-item">
                  <div class="stage-title-row">
                    <strong class="env-item-label" style="color: #162638">{{ item.label }}</strong>
                    <el-tag :type="item.valid ? 'success' : item.configured ? 'warning' : 'danger'">
                      {{ item.valid ? "正常" : item.configured ? "待检查" : "缺失" }}
                    </el-tag>
                  </div>
                  <el-switch
                    v-if="item.kind === 'boolean'"
                    :model-value="envForm[item.key] === 'true'"
                    @update:model-value="(value) => (envForm[item.key] = value ? 'true' : 'false')"
                  />
                  <el-input
                    v-else
                    v-model="envForm[item.key]"
                    :type="item.kind === 'number' ? 'number' : 'text'"
                    :placeholder="item.placeholder || item.key"
                  />
                  <div class="env-item-key">{{ item.key }}</div>
                  <div class="env-item-desc" v-if="item.description">{{ item.description }}</div>
                  <div class="env-item-effective">
                    当前生效：{{ item.effective_value || "-" }}
                    <span v-if="!item.configured && item.default_value !== undefined">
                      / 默认值：{{ item.default_value === "" ? "空" : item.default_value }}
                    </span>
                  </div>
                </div>
              </div>
              <div class="form-actions">
                <el-button type="primary" :loading="loading" @click="submitEnv">保存 .env 配置</el-button>
              </div>
            </el-collapse-item>

            <el-collapse-item name="devices">
              <template #title>
                <span class="launcher-toolbox-title">设备准备向导（{{ devices.length }} 台）</span>
              </template>
              <div v-if="devices.length" class="launcher-device-grid">
                <div v-for="device in devices" :key="device.id" class="launcher-device-card">
                  <div class="stage-title-row">
                    <strong class="device-card-title" style="color: #162638">{{ device.name }}</strong>
                    <el-tag :type="getHealthType(device)">{{ getHealthText(device) }}</el-tag>
                  </div>
                  <div class="device-item-kind">{{ getDeviceTypeText(device.device_type) }} / {{ getDeviceModeText(device.mode) }}</div>
                  <div class="device-item-connection">{{ getConnectionText(device) }}</div>
                  <div class="device-item-status">当前状态：{{ getDeviceStatusText(device.status) }}</div>
                  <div class="device-item-action">推荐操作：{{ getRecommendedAction(device).label }}</div>
                  <div class="device-item-detail">{{ getRecommendedAction(device).detail }}</div>
                  <div class="launcher-device-actions">
                    <el-button
                      v-if="getRecommendedAction(device).key === 'convert'"
                      size="small"
                      type="primary"
                      :loading="convertingDeviceIds.includes(device.id)"
                      @click="$emit('convertDevice', device)"
                    >
                      推荐：切换 MuMu
                    </el-button>
                    <el-button
                      v-else-if="getRecommendedAction(device).key === 'assign'"
                      size="small"
                      type="primary"
                      :loading="assigningIndexDeviceIds.includes(device.id)"
                      @click="$emit('assignIndex', device)"
                    >
                      推荐：补序号
                    </el-button>
                    <el-button
                      v-else-if="getRecommendedAction(device).key === 'check'"
                      size="small"
                      type="primary"
                      :loading="checkingDeviceIds.includes(device.id)"
                      @click="$emit('checkDevice', device)"
                    >
                      推荐：先检查
                    </el-button>
                    <el-button
                      v-else-if="getRecommendedAction(device).key === 'init'"
                      size="small"
                      type="primary"
                      :loading="initializingDeviceIds.includes(device.id)"
                      @click="$emit('initDevice', device)"
                    >
                      推荐：初始化
                    </el-button>
                    <el-button
                      v-if="canConvertToMumu(device)"
                      size="small"
                      type="success"
                      :loading="convertingDeviceIds.includes(device.id)"
                      @click="$emit('convertDevice', device)"
                    >
                      切换 MuMu
                    </el-button>
                    <el-button
                      v-if="needsEmulatorIndex(device)"
                      size="small"
                      :loading="assigningIndexDeviceIds.includes(device.id)"
                      @click="$emit('assignIndex', device)"
                    >
                      补序号
                    </el-button>
                    <el-button
                      size="small"
                      type="primary"
                      :loading="checkingDeviceIds.includes(device.id)"
                      @click="$emit('checkDevice', device)"
                    >
                      检查
                    </el-button>
                    <el-button
                      size="small"
                      :loading="initializingDeviceIds.includes(device.id)"
                      @click="$emit('initDevice', device)"
                    >
                      初始化
                    </el-button>
                  </div>
                </div>
              </div>
              <el-empty v-else description="还没有配置设备" />
            </el-collapse-item>
          </el-collapse>
        </div>
      </div>
    </div>
  </section>
</template>
