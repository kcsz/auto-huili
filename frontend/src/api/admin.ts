import type {
  Account,
  ApiItemResponse,
  ApiListResponse,
  Device,
  DeviceAssignIndexResponse,
  DeviceCheckResponse,
  DeviceConvertResponse,
  DeviceInitResponse,
  LauncherStatus,
  PreflightSummary,
  SetupEnvSummary,
  TaskDetailResponse,
  TaskBatch,
  TaskItem,
  TaskSummary,
  TaskTemplate,
} from "../types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const normalizedUrl = /^https?:\/\//i.test(url) || url.startsWith("/") ? url : `/${url}`;
  const response = await fetch(normalizedUrl, {
    headers: {
      "Content-Type": "application/json",
    },
    ...init,
  });

  const contentType = response.headers.get("content-type") || "";
  const rawText = await response.text();

  let data: (T & { success?: boolean; error?: string }) | null = null;
  if (rawText) {
    try {
      data = JSON.parse(rawText) as T & { success?: boolean; error?: string };
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    if (data?.error) {
      throw new Error(`${normalizedUrl} -> ${data.error}`);
    }
    if (!contentType.includes("application/json")) {
      const shortText = rawText.replace(/\s+/g, " ").trim().slice(0, 160);
      throw new Error(`${normalizedUrl} -> 接口返回了非 JSON 内容，状态 ${response.status}${shortText ? `：${shortText}` : ""}`);
    }
    throw new Error(`${normalizedUrl} -> 请求失败：${response.status}`);
  }

  if (!data) {
    throw new Error(`${normalizedUrl} -> 接口返回内容无法解析，请刷新页面后重试`);
  }
  if (data.success === false) {
    throw new Error(`${normalizedUrl} -> ${data.error || "接口返回失败"}`);
  }
  return data;
}

export const adminApi = {
  getPreflight: () => request<PreflightSummary>("/api/admin/preflight"),
  getSummary: () => request<TaskSummary>("/api/admin/tasks-summary"),
  getAccounts: () => request<ApiListResponse<Account>>("/api/admin/accounts"),
  createAccount: (payload: Record<string, unknown>) =>
    request<ApiItemResponse<Account>>("/api/admin/accounts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAccount: (id: number, payload: Record<string, unknown>) =>
    request<ApiItemResponse<Account>>(`/api/admin/accounts/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteAccount: (id: number) =>
    request<{ success: boolean }>(`/api/admin/accounts/${id}`, { method: "DELETE" }),

  getDevices: () => request<ApiListResponse<Device>>("/api/admin/devices"),
  createDevice: (payload: Record<string, unknown>) =>
    request<ApiItemResponse<Device>>("/api/admin/devices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDevice: (id: number, payload: Record<string, unknown>) =>
    request<ApiItemResponse<Device>>(`/api/admin/devices/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteDevice: (id: number) =>
    request<{ success: boolean }>(`/api/admin/devices/${id}`, { method: "DELETE" }),
  checkDevice: (id: number) =>
    request<DeviceCheckResponse>(`/api/admin/devices/${id}/check`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  initDevice: (id: number) =>
    request<DeviceInitResponse>(`/api/admin/devices/${id}/init`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  convertDeviceToMumu: (id: number) =>
    request<DeviceConvertResponse>(`/api/admin/devices/${id}/convert-mumu`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  assignEmulatorIndex: (id: number) =>
    request<DeviceAssignIndexResponse>(`/api/admin/devices/${id}/assign-emulator-index`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  getTemplates: () => request<ApiListResponse<TaskTemplate>>("/api/admin/task-templates"),
  createTemplate: (payload: Record<string, unknown>) =>
    request<ApiItemResponse<TaskTemplate>>("/api/admin/task-templates", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTemplate: (id: number, payload: Record<string, unknown>) =>
    request<ApiItemResponse<TaskTemplate>>(`/api/admin/task-templates/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteTemplate: (id: number) =>
    request<{ success: boolean }>(`/api/admin/task-templates/${id}`, { method: "DELETE" }),

  getTaskBatches: () => request<ApiListResponse<TaskBatch>>("/api/admin/task-batches"),
  getTaskBatch: (id: number) =>
    request<{
      success: boolean;
      item: TaskBatch;
      tasks: TaskItem[];
    }>(`/api/admin/task-batches/${id}`),
  createTaskBatch: (payload: Record<string, unknown>) =>
    request<{
      success: boolean;
      item: TaskBatch;
      tasks: TaskItem[];
      skipped_account_ids?: number[];
    }>("/api/admin/task-batches", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createTaskBatchAndStart: (payload: Record<string, unknown>) =>
    request<{
      success: boolean;
      item: TaskBatch;
      tasks: TaskItem[];
      skipped_account_ids?: number[];
      worker: LauncherStatus["worker"];
      status: LauncherStatus;
    }>("/api/admin/task-batches/create-and-start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTasks: () => request<ApiListResponse<TaskItem>>("/api/admin/tasks"),
  getTaskDetail: (id: number) => request<TaskDetailResponse>(`/api/admin/tasks/${id}`),
  createTask: (payload: Record<string, unknown>) =>
    request<ApiItemResponse<TaskItem>>("/api/admin/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createTaskAndStart: (payload: Record<string, unknown>) =>
    request<ApiItemResponse<TaskItem> & { worker: LauncherStatus["worker"]; status: LauncherStatus }>(
      "/api/admin/tasks/create-and-start",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),
  taskCommand: (
    id: number,
    command: "start" | "saving_result" | "finish_success" | "finish_failed",
    payload?: { result?: Record<string, unknown>; error_message?: string },
  ) =>
    request<ApiItemResponse<TaskItem>>(`/api/admin/tasks/${id}/command`, {
      method: "POST",
      body: JSON.stringify({ command, ...(payload || {}) }),
    }),
  retryTask: (id: number) =>
    request<ApiItemResponse<TaskItem>>(`/api/admin/tasks/${id}/retry`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  cancelTask: (id: number) =>
    request<ApiItemResponse<TaskItem>>(`/api/admin/tasks/${id}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  batchTaskAction: (
    action: "retry" | "cancel" | "assign" | "start" | "saving_result" | "finish_success" | "finish_failed",
    task_ids: number[],
    device_id?: number | null,
    error_message?: string,
  ) =>
    request<{
      success: boolean;
      action: string;
      succeeded: TaskItem[];
      failed: Array<{ task_id: number; error: string }>;
    }>("/api/admin/tasks/batch-action", {
      method: "POST",
      body: JSON.stringify({ action, task_ids, device_id, error_message }),
    }),
  assignTask: (id: number, device_id: number | null) =>
    request<ApiItemResponse<TaskItem>>(`/api/admin/tasks/${id}/assign`, {
      method: "POST",
      body: JSON.stringify({ device_id }),
    }),
  releaseDevice: (id: number, auto_requeue = true) =>
    request<
      ApiItemResponse<Device> & {
        result?: { ok: boolean; message: string; previous_task_id?: number | null; auto_requeued?: boolean; requeued_task_id?: number | null };
      }
    >(`/api/admin/devices/${id}/release`, {
      method: "POST",
      body: JSON.stringify({ auto_requeue }),
    }),
  resetDeviceIdle: (id: number, auto_requeue = true) =>
    request<
      ApiItemResponse<Device> & {
        result?: { ok: boolean; message: string; previous_task_id?: number | null; auto_requeued?: boolean; requeued_task_id?: number | null };
      }
    >(`/api/admin/devices/${id}/reset-idle`, {
      method: "POST",
      body: JSON.stringify({ auto_requeue }),
    }),
  getLauncherStatus: () => request<ApiItemResponse<LauncherStatus>>("/api/admin/launcher/status"),
  startWorker: () =>
    request<ApiItemResponse<LauncherStatus["worker"]>>("/api/admin/launcher/start-worker", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  stopWorker: () =>
    request<ApiItemResponse<{ running: boolean; stopped: boolean; pid?: number }>>("/api/admin/launcher/stop-worker", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  restartWorker: () =>
    request<ApiItemResponse<LauncherStatus["worker"]>>("/api/admin/launcher/restart-worker", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  startStack: () =>
    request<ApiItemResponse<{ worker: LauncherStatus["worker"]; status: LauncherStatus }>>(
      "/api/admin/launcher/start-stack",
      {
        method: "POST",
        body: JSON.stringify({}),
      },
    ),
  getSetupEnv: () => request<ApiItemResponse<SetupEnvSummary>>("/api/admin/setup/env"),
  saveSetupEnv: (items: Record<string, string>) =>
    request<ApiItemResponse<SetupEnvSummary>>("/api/admin/setup/env", {
      method: "POST",
      body: JSON.stringify({ items }),
    }),
  importExcelToDb: () =>
    request<
      ApiItemResponse<{
        imported_accounts: number;
        imported_devices: number;
        imported_templates: number;
        message: string;
      }>
    >("/api/admin/setup/import-excel", {
      method: "POST",
      body: JSON.stringify({}),
    }),
};
