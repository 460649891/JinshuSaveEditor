<script setup>
import { computed, ref, watch } from 'vue'
import { call } from '../api.js'

const props = defineProps({
  open: { type: Boolean, default: false },
})
const emit = defineEmits(['close'])

const loading = ref(false)
const error = ref('')
const catalog = ref(null)
const mode = ref('status')
const pending = ref(null)
const result = ref(null)
const ack = ref(false)
const busy = ref(false)
const search = ref('')
const edits = ref({})
const gateEdits = ref({})
const fixDefensePopup = ref(false)

const PRESETS = [0, 50, 80, 100]

const allTitles = computed(() => (catalog.value && catalog.value.titles) || [])
const popupSites = computed(() => allTitles.value.find((title) => title.id === 6)?.siteList || [])

const titles = computed(() => {
  const list = allTitles.value
  const q = search.value.trim()
  if (!q) return list
  return list.filter(
    (t) => t.name.includes(q) || t.desc.includes(q) || String(t.id) === q,
  )
})

const requested = computed(() => {
  const settings = {}
  let count = 0
  for (const t of allTitles.value) {
    for (const s of t.siteList || []) {
      const raw = edits.value[s.key]
      if (raw === undefined || raw === null || raw === '') continue
      const n = Number(raw)
      if (!Number.isInteger(n) || n < 0 || n > 100) continue
      settings[s.key] = n
      if (n !== s.default) count += 1
    }
    for (const g of t.gates || []) {
      const desired = gateEdits.value[g.key]
      if (desired === undefined) continue
      if (desired !== g.enabled) {
        settings[g.key] = desired ? 1 : 0
        count += 1
      }
    }
  }
  const popup = catalog.value?.defensePopup
  if (fixDefensePopup.value && popup?.available && !catalog.value.patched) {
    settings[popup.key] = 1
    count += 1
  }
  return { settings, count }
})
const changeCount = computed(() => requested.value.count)

function reset() {
  mode.value = 'status'
  pending.value = null
  result.value = null
  ack.value = false
  error.value = ''
  search.value = ''
  edits.value = {}
  gateEdits.value = {}
  fixDefensePopup.value = false
}

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    const res = await call('title_patch_catalog')
    if (!res.ok) {
      error.value = res.error || '读取称号概率失败。'
      catalog.value = null
      return
    }
    catalog.value = res
    const nextGates = {}
    for (const t of res.titles || []) {
      for (const g of t.gates || []) nextGates[g.key] = !!g.enabled
    }
    edits.value = {}
    gateEdits.value = nextGates
    fixDefensePopup.value = false
  } catch (err) {
    error.value = String(err)
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  (open) => {
    if (!open) return
    reset()
    refresh()
  },
)

function setEdit(key, value) {
  edits.value = { ...edits.value, [key]: value }
}

function setGate(key, value) {
  gateEdits.value = { ...gateEdits.value, [key]: !!value }
}

function rowInput(site) {
  return edits.value[site.key] ?? site.default
}

async function prepareApply(action = 'apply') {
  if (busy.value || (action === 'apply' && !changeCount.value)) return
  busy.value = true
  error.value = ''
  try {
    const settings = action === 'apply' ? requested.value.settings : {}
    const res = await call('title_patch_prepare', settings, action)
    if (!res.ok) {
      error.value = res.error || '无法发起修改。'
      return
    }
    pending.value = res
    mode.value = 'confirm'
    ack.value = false
  } catch (err) {
    error.value = String(err)
  } finally {
    busy.value = false
  }
}

async function prepareRestore() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const res = await call('title_patch_prepare', {}, 'restore')
    if (!res.ok) {
      error.value = res.error || '无法发起回滚。'
      return
    }
    pending.value = res
    mode.value = 'confirm'
    ack.value = false
  } catch (err) {
    error.value = String(err)
  } finally {
    busy.value = false
  }
}

async function confirm() {
  if (!ack.value || busy.value || !pending.value) return
  busy.value = true
  error.value = ''
  try {
    const res = pending.value.action === 'apply'
      ? await call('title_patch_apply', pending.value.token)
      : await call('title_patch_restore', pending.value.token)
    if (!res.ok) {
      error.value = res.error || '操作失败。'
      mode.value = 'status'
      return
    }
    result.value = { ...res, action: pending.value.action }
    mode.value = 'result'
    await refresh()
  } catch (err) {
    error.value = String(err)
  } finally {
    busy.value = false
  }
}

function backToStatus() {
  mode.value = 'status'
  pending.value = null
  ack.value = false
  error.value = ''
}
</script>

<template>
  <Transition name="modal">
    <div v-if="open" class="modal-mask" @mousedown.self="$emit('close')">
      <div class="modal patch-modal" role="dialog" aria-modal="true">
        <header class="modal-head">
          <div class="modal-title-wrap">
            <h3>称号特效概率</h3>
            <p>调整称号概率与提示。应用前自动备份游戏程序。</p>
          </div>
          <button class="modal-x" title="关闭" @click="$emit('close')">×</button>
        </header>

        <div class="patch-body">
          <p v-if="loading" class="patch-note">正在读取游戏程序…</p>
          <p v-if="error" class="patch-error">{{ error }}</p>

          <template v-if="mode === 'status' && catalog">
            <div class="patch-root">
              <span class="patch-key">程序文件</span>
              <span class="patch-path">{{ catalog.file }}</span>
            </div>
            <p v-if="catalog.running" class="patch-warn">
              检测到游戏正在运行，应用与回滚都会被拒绝，请先退出游戏。
            </p>

            <p v-if="catalog.patched" class="patch-warn">
              当前程序已应用称号补丁。重新调整概率前请回滚到原始文件。
            </p>

            <div v-if="catalog.patched && catalog.defensePopup" class="title-gate">
              <span class="gate-label">通微显化防御提示</span>
              <span v-for="site in popupSites" :key="site.key" class="gate-note">
                {{ site.label }} {{ site.current }}{{ site.unit }}
              </span>
              <span v-if="catalog.defensePopup.applied" class="gate-note">已修复</span>
              <button
                v-else-if="catalog.defensePopup.available"
                class="btn tiny"
                :disabled="busy || catalog.running"
                @click="prepareApply('fix-popup')"
              >修复防御提示</button>
              <span v-else class="gate-note">当前文件无法验证</span>
            </div>

            <div v-if="catalog.patched" class="patch-bar">
              <button
                class="btn tiny ghost"
                :disabled="busy || catalog.running || !catalog.backupAvailable"
                @click="prepareRestore"
              >
                从备份回滚
              </button>
            </div>

            <template v-else>
              <div class="patch-bar">
                <input
                  v-model="search"
                  class="patch-search"
                  type="search"
                  placeholder="搜索称号名称 / 编号 / 说明"
                />
                <span class="patch-count">共 {{ allTitles.length }} 个称号 · 已改 {{ changeCount }} 处</span>
              </div>

              <div class="patch-scroll">
                <article v-for="t in titles" :key="t.id" class="title-row">
                  <div class="title-head">
                    <div>
                      <h4>{{ t.name }}<span class="title-id">#{{ t.id }}</span></h4>
                      <p class="title-desc">{{ t.desc }}</p>
                      <p v-for="note in t.notes || []" :key="note" class="title-note">{{ note }}</p>
                    </div>
                    <div class="title-prob">
                      <span class="title-sites">{{ t.siteList.length ? t.siteList.length + ' 处判定' : '暂不支持' }}</span>
                    </div>
                  </div>
                  <div
                    v-for="s in t.siteList"
                    :key="s.key"
                    class="title-controls"
                  >
                    <span class="site-label">{{ s.label }}</span>
                    <input
                      class="title-input"
                      type="number"
                      min="0"
                      max="100"
                      step="5"
                      :value="rowInput(s)"
                      @input="setEdit(s.key, $event.target.value)"
                    />
                    <span class="title-pct">{{ s.unit }}</span>
                    <button
                      v-for="p in PRESETS"
                      :key="p"
                      class="btn tiny ghost preset"
                      :class="{ active: Number(rowInput(s)) === p }"
                      @click="setEdit(s.key, p)"
                    >{{ p }}</button>
                    <span v-if="s.sharedWith?.length" class="site-shared" :title="s.sharedWith.join('、')">
                      与 {{ s.sharedWith.length }} 个称号共用
                    </span>
                    <span class="title-default">原值 {{ s.default }}{{ s.unit }}</span>
                  </div>
                  <div v-if="t.id === 6 && catalog.defensePopup.available" class="title-gate">
                    <label class="gate-label">
                      <input v-model="fixDefensePopup" type="checkbox" />
                      <span>修复防御触发时的称号提示</span>
                    </label>
                  </div>
                  <div v-for="g in t.gates || []" :key="g.key" class="title-gate">
                    <label class="gate-label">
                      <input
                        type="checkbox"
                        :checked="!!gateEdits[g.key]"
                        :disabled="catalog.patched || g.conflict"
                        @change="setGate(g.key, $event.target.checked)"
                      />
                      <span class="gate-tag">隐藏条件</span>
                      <span>{{ g.label }}</span>
                    </label>
                    <span v-if="g.note" class="gate-note">{{ g.note }}</span>
                    <span v-if="catalog.patched" class="gate-note">需回滚后重设</span>
                    <span v-else-if="g.conflict" class="gate-note">当前字节与登记不符，暂不可用</span>
                  </div>
                </article>
                <p v-if="!titles.length" class="patch-note">没有匹配的称号。</p>
              </div>

              <div class="patch-bar end">
                <button
                  class="btn tiny"
                  :disabled="busy || catalog.running || !changeCount"
                  @click="prepareApply()"
                >
                  应用修改（{{ changeCount }} 处）
                </button>
              </div>
              <p class="patch-foot">
                修改对全部存档生效。共用判定点会同时影响确认页列出的称号。
              </p>
            </template>
          </template>

          <template v-else-if="mode === 'confirm' && pending">
            <h4 class="patch-confirm-title">
              {{ pending.action === 'apply' ? '确认修改游戏文件' : '确认回滚游戏文件' }}
            </h4>
            <dl class="patch-dl">
              <dt>目标文件</dt>
              <dd>{{ pending.file }}</dd>
              <template v-if="pending.action === 'apply'">
                <dt>修改内容</dt>
                <dd>{{ pending.changeCount }} 处（判定点 {{ pending.siteCount }}）</dd>
              </template>
              <dt>备份位置</dt>
              <dd>{{ pending.backupDir }}</dd>
            </dl>

            <ul v-if="pending.changes && pending.changes.length" class="patch-list">
              <li v-for="c in pending.changes" :key="c.key">
                {{ c.name }}<template v-if="c.label"> · {{ c.label }}</template>：
                <template v-if="c.kind === 'gate' || c.kind === 'fix'">{{ c.fromText }} → {{ c.toText }}</template>
                <template v-else>{{ c.from }}{{ c.unit }} → {{ c.to }}{{ c.unit }}</template>
                <small v-if="c.sharedWith?.length" class="change-shared">
                  同时影响 {{ c.sharedWith.join('、') }}
                </small>
              </li>
            </ul>

            <ul class="patch-warnings">
              <li v-for="line in pending.warnings" :key="line">{{ line }}</li>
            </ul>

            <label class="patch-ack">
              <input v-model="ack" type="checkbox" />
              <span>我已退出游戏，并确认执行上述操作。</span>
            </label>

            <div class="patch-confirm-actions">
              <button class="btn tiny ghost" :disabled="busy" @click="backToStatus">取消</button>
              <button class="btn tiny danger" :disabled="!ack || busy" @click="confirm">
                {{ busy ? '处理中…' : '确认执行' }}
              </button>
            </div>
          </template>

          <template v-else-if="mode === 'result' && result">
            <p class="patch-done">{{ result.message }}</p>
            <dl class="patch-dl">
              <dt>程序文件</dt>
              <dd>{{ result.file }}</dd>
              <dt v-if="result.backup">备份文件</dt>
              <dd v-if="result.backup">{{ result.backup }}</dd>
            </dl>
            <div class="patch-confirm-actions">
              <button class="btn tiny" @click="backToStatus">返回</button>
            </div>
          </template>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.patch-modal {
  width: min(720px, 100%);
}

.patch-body {
  padding: 16px 24px 20px;
  overflow-y: auto;
  max-height: 74vh;
}

.patch-note,
.patch-foot {
  font-size: 11.5px;
  color: var(--ink-faint);
  margin: 0 0 12px;
}

.patch-foot {
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px dashed var(--line);
}

.patch-error {
  margin: 0 0 12px;
  padding: 8px 10px;
  font-size: 12px;
  color: #8e2f24;
  background: rgba(152, 77, 64, 0.08);
  border: 1px solid rgba(152, 77, 64, 0.3);
  border-radius: 3px;
}

.patch-warn {
  margin: 0 0 12px;
  font-size: 11.5px;
  color: #8a5a1f;
}

.patch-root {
  display: flex;
  gap: 10px;
  align-items: baseline;
  font-size: 11.5px;
  margin-bottom: 12px;
}

.patch-key {
  flex: 0 0 auto;
  color: var(--ink-faint);
}

.patch-path {
  color: var(--ink-soft);
  word-break: break-all;
}

.patch-bar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}

.patch-bar.end {
  justify-content: flex-end;
  margin-top: 10px;
}

.patch-search {
  flex: 1 1 auto;
  padding: 6px 10px;
  font-size: 12px;
  color: var(--ink);
  background: rgba(255, 255, 255, 0.5);
  border: 1px solid var(--line-strong);
  border-radius: 3px;
}

.patch-count {
  flex: 0 0 auto;
  font-size: 11px;
  color: var(--ink-faint);
}

.patch-scroll {
  max-height: 42vh;
  overflow-y: auto;
  padding-right: 4px;
}

.title-row {
  padding: 10px 12px;
  margin-bottom: 8px;
  border: 1px solid var(--line);
  border-radius: 3px;
  background: rgba(255, 255, 255, 0.34);
}

.title-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}

.title-head h4 {
  margin: 0;
  font-family: var(--display);
  font-size: 14px;
  letter-spacing: 0.06em;
  color: #2b3f35;
}

.title-id {
  margin-left: 6px;
  font-size: 10.5px;
  color: var(--ink-faint);
}

.title-desc {
  margin: 3px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: var(--ink-soft);
}

.title-prob {
  flex: 0 0 auto;
  text-align: right;
}

.title-sites {
  font-size: 10.5px;
  color: var(--ink-faint);
}

.title-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}

.site-label {
  flex: 0 0 132px;
  font-size: 11px;
  line-height: 1.4;
  color: var(--ink-soft);
}

.title-input {
  width: 72px;
  padding: 4px 8px;
  font-size: 12px;
  text-align: right;
  color: var(--ink);
  background: rgba(255, 255, 255, 0.6);
  border: 1px solid var(--line-strong);
  border-radius: 3px;
}

.title-pct {
  font-size: 12px;
  color: var(--ink-soft);
}

.preset {
  min-width: 34px;
}

.preset.active {
  color: #33584a;
  border-color: rgba(111, 151, 129, 0.6);
  background: rgba(229, 237, 232, 0.8);
}

.title-default {
  margin-left: auto;
  font-size: 10.5px;
  color: var(--ink-faint);
}

.site-shared,
.change-shared {
  color: var(--ink-soft);
  font-size: 11px;
}

.change-shared {
  display: block;
}

.title-note {
  margin: 3px 0 0;
  font-size: 10.5px;
  line-height: 1.5;
  color: #8a5a1f;
}

.title-gate {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--line);
}

.gate-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--ink-soft);
  cursor: pointer;
}

.gate-tag {
  padding: 1px 5px;
  font-size: 9.5px;
  color: #8a5a1f;
  background: rgba(138, 90, 31, 0.06);
  border: 1px solid rgba(138, 90, 31, 0.3);
  border-radius: 2px;
}

.gate-note {
  flex: 1 1 100%;
  font-size: 10.5px;
  line-height: 1.5;
  color: var(--ink-faint);
}

.patch-confirm-title {
  margin: 0 0 12px;
  font-family: var(--display);
  font-size: 17px;
  letter-spacing: 0.1em;
  color: #8e2f24;
}

.patch-dl {
  display: grid;
  grid-template-columns: 74px 1fr;
  gap: 6px 10px;
  margin: 0 0 12px;
  font-size: 11.5px;
}

.patch-dl dt {
  color: var(--ink-faint);
}

.patch-dl dd {
  margin: 0;
  color: var(--ink-soft);
  word-break: break-all;
}

.patch-list,
.patch-warnings {
  margin: 0 0 12px;
  padding-left: 18px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--ink-soft);
}

.patch-warnings {
  color: #7d6535;
}

.patch-ack {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: 11.5px;
  line-height: 1.6;
  background: rgba(152, 77, 64, 0.06);
  border: 1px solid rgba(152, 77, 64, 0.26);
  border-radius: 3px;
  cursor: pointer;
}

.patch-ack input {
  margin-top: 2px;
}

.patch-done {
  margin: 0 0 12px;
  padding: 10px 12px;
  font-size: 12.5px;
  color: #33584a;
  background: rgba(229, 237, 232, 0.7);
  border: 1px solid rgba(111, 151, 129, 0.45);
  border-radius: 3px;
}

.patch-confirm-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
