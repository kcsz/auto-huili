<script setup lang="ts">
import type { Account, TemplateForm } from "../types";

defineProps<{
  title: string;
  form: TemplateForm;
  accounts: Account[];
}>();

defineEmits<{
  submit: [];
  reset: [];
}>();
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>{{ title }}</h2>
      <span class="muted">Templates</span>
    </div>
    <div class="section-body">
      <el-form label-position="top">
        <el-form-item label="模板名称">
          <el-input v-model="form.name" />
        </el-form-item>

        <el-form-item label="所属账号">
          <el-select v-model="form.account_id" style="width: 100%">
            <el-option
              v-for="account in accounts"
              :key="account.id"
              :label="account.username"
              :value="account.id"
            />
          </el-select>
        </el-form-item>

        <el-space wrap>
          <el-checkbox v-model="form.fetch_coupon">采集优惠券</el-checkbox>
          <el-checkbox v-model="form.get_position">采集持仓</el-checkbox>
          <el-checkbox v-model="form.fetch_ipo">查询 IPO 记录</el-checkbox>
          <el-checkbox v-model="form.subscribe_ipo">执行 IPO 认购</el-checkbox>
        </el-space>

        <el-form-item label="撤单代码" style="margin-top: 16px">
          <el-input v-model="form.cancel_ipo_codes" placeholder="例如：00700,09988" />
        </el-form-item>

        <el-form-item label="完成后等待秒数">
          <el-input-number
            v-model="form.wait_seconds"
            :step="1"
            style="width: 100%"
          />
          <div class="meta-line">
            `0` 表示正常结束后立即清理；正数表示等待后清理；负数表示保留 App/模拟器状态，便于排查。
          </div>
        </el-form-item>

        <el-form-item label="IPO 任务（每行：代码,数量）">
          <el-input v-model="form.ipo_tasks_text" :rows="4" type="textarea" />
        </el-form-item>
      </el-form>

      <div class="form-actions">
        <el-button @click="$emit('reset')">重置</el-button>
        <el-button type="primary" @click="$emit('submit')">保存</el-button>
      </div>
    </div>
  </section>
</template>
