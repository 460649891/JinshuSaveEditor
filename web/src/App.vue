<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { apiReady, call } from './api.js'
import RoleRail from './components/RoleRail.vue'
import Picker from './components/Picker.vue'
import SuitPanel from './components/SuitPanel.vue'
import ToastHost from './components/ToastHost.vue'
import PatchDialog from './components/PatchDialog.vue'

const SLOT_NAMES = ['武器', '防具', '坐骑']
const SLOT_ICONS = [
  ['M14.5 3.5 20.5 9.5', 'm17 2 5 5-2.5 2.5-5-5L17 2Z', 'M13 7 4 16l-1 5 5-1 9-9', 'm5 15 4 4'],
  ['M12 3 20 6v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3Z', 'm8.5 12 2.2 2.2 4.8-5'],
  ['M4 17h16', 'M6 17V9l3-4h5l3 5v7', 'M9 5V2', 'm14 5 4-2 2 3-3 4', 'm8 21 1-4', 'm16 21-1-4'],
]
const SECTIONS = [
  { id: 'name', label: '名号' },
  { id: 'talent', label: '天赋' },
  { id: 'arts', label: '功法' },
  { id: 'specialty', label: '专精' },
  { id: 'skills', label: '武学' },
  { id: 'health', label: '生命' },
  { id: 'gear', label: '装备' },
  { id: 'suit', label: '套装' },
]
const ARTS = 30

const loading = ref(true)
const busy = ref(false)
const boot = reactive({ directory: '', gameRoot: '', saves: [], initialPath: '' })

const state = reactive({
  saveName: '',
  savePath: '',
  roles: [],
  counts: { roles: 0, items: 0, skills: 0 },
  selectedId: null,
  detail: null,
  form: null,
  baseline: null,
  suit: null,
})

const drafts = reactive({})
const unlocks = reactive(new Set())
const titles = ref([])
const skills = ref([])
const talents = ref([])
const slots = reactive({
  0: { items: [], loaded: false },
  1: { items: [], loaded: false },
  2: { items: [], loaded: false },
})
const query = ref('')
const toasts = ref([])
const patchOpen = ref(false)
const talentInfo = ref(null)
const sheetWrap = ref(null)
const sectionNav = ref(null)
const activeSection = ref('name')
let sectionFrame = 0
let toastSeq = 0
let suitSeq = 0

const picker = reactive({
  open: false,
  kind: '',
  slot: 0,
  title: '',
  hint: '',
  items: [],
  selected: null,
  allowEmpty: false,
  emptyLabel: '不使用',
  emptyValue: -1,
  placeholder: '输入关键字筛选',
})

const skillMap = computed(() => {
  const map = new Map()
  for (const skill of skills.value) map.set(skill.id, skill.name)
  return map
})

const powerMap = computed(() => {
  const map = new Map()
  for (const skill of skills.value) map.set(skill.id, skill.power || 0)
  return map
})

const specialtyPower = computed(() => {
  const id = state.form ? state.form.specialty : 0
  return id ? powerMap.value.get(id) || 0 : 0
})

const specialtyPowerEffective = computed(() => Math.round(specialtyPower.value * 1.2))

const formDirty = computed(
  () =>
    state.form &&
    state.baseline &&
    JSON.stringify(state.form) !== JSON.stringify(state.baseline),
)

const unsavedRoles = computed(() => {
  const ids = new Set(Object.keys(drafts).map(Number))
  if (formDirty.value && state.selectedId != null) ids.add(state.selectedId)
  return ids.size
})
const anyDirty = computed(() => unsavedRoles.value > 0 || unlocks.size > 0)

const hpPercent = computed(() => {
  if (!state.form) return 0
  const maximum = Number(state.form.maximum) || 0
  if (maximum <= 0) return 0
  return Math.max(0, Math.min(100, ((Number(state.form.hp) || 0) / maximum) * 100))
})

const hpError = computed(() => {
  if (!state.form) return ''
  const hp = Number(state.form.hp)
  const maximum = Number(state.form.maximum)
  if (!Number.isFinite(hp) || !Number.isFinite(maximum)) return '生命须为数字'
  if (hp < 0 || maximum < 0 || hp > 9999 || maximum > 9999) return '生命须在 0–9999 之间'
  if (hp > maximum) return '当前生命不能高于生命上限'
  return ''
})

const canSave = computed(
  () => !!state.roles.length && anyDirty.value && !hpError.value && !busy.value,
)

const currentTitleInfo = computed(() => {
  if (!state.form || !state.detail) return null
  if (state.form.titleEffect === state.detail.titleEffect) return state.detail.titleInfo
  return titles.value.find((item) => item.id === state.form.titleEffect) || null
})

const currentTalentName = computed(() => {
  if (!state.form) return '无'
  const id = Number(state.form.talent)
  if (id <= 0) return '无'
  const info = talentInfo.value
  if (info && Number(info.id) === id) return info.name
  return nameOf(id)
})

const currentTalentDesc = computed(() => {
  const info = talentInfo.value
  if (!info || !state.form || Number(info.id) !== Number(state.form.talent)) return ''
  return info.desc || ''
})

const currentTalentEffects = computed(() => {
  const info = talentInfo.value
  if (!info || !state.form || Number(info.id) !== Number(state.form.talent)) return []
  return info.effects || []
})

const currentTalentDetail = computed(() => {
  const info = talentInfo.value
  if (!info || !state.form || Number(info.id) !== Number(state.form.talent)) return ''
  return info.detail || ''
})

function pushToast(message, kind = 'info') {
  const id = ++toastSeq
  toasts.value.push({ id, message, kind })
  setTimeout(() => {
    toasts.value = toasts.value.filter((toast) => toast.id !== id)
  }, 4600)
}

function clone(value) {
  return JSON.parse(JSON.stringify(value))
}

function nameOf(id) {
  const value = Number(id)
  if (!value) return ''
  return skillMap.value.get(value) || `技能 #${value}`
}

function makeForm(role) {
  return {
    hp: role.hp,
    maximum: role.maximum,
    equipment: [...role.equipment],
    title: role.title,
    titleEffect: role.titleEffect,
    talent: role.talent,
    specialty: role.specialty,
    arts: [...role.arts],
  }
}

function applySnapshot(snapshot) {
  state.saveName = snapshot.name
  state.savePath = snapshot.path
  state.roles = snapshot.roles
  state.counts = snapshot.counts
}

function clearDrafts() {
  for (const key of Object.keys(drafts)) delete drafts[key]
}

function stashDraft() {
  const id = state.selectedId
  if (id == null || !state.form || !state.baseline) return
  if (JSON.stringify(state.form) !== JSON.stringify(state.baseline)) {
    drafts[id] = clone(state.form)
  } else {
    delete drafts[id]
  }
}

async function selectRole(id) {
  if (state.selectedId === id && state.detail) return
  stashDraft()
  state.selectedId = id
  state.detail = null
  state.form = null
  state.baseline = null
  state.suit = null
  try {
    const res = await call('role', id)
    if (!res.ok) {
      pushToast(res.error, 'error')
      return
    }
    applyRole(res.role)
  } catch (error) {
    pushToast(String(error), 'error')
  }
}

function applyRole(role) {
  state.detail = role
  const baseline = makeForm(role)
  state.baseline = baseline
  state.form = drafts[role.id] ? clone(drafts[role.id]) : clone(baseline)
  state.suit = role.suit
  talentInfo.value = role.talentInfo
  ensureSlots()
  fetchSuit()
  activeSection.value = 'name'
  nextTick(() => {
    if (sheetWrap.value) sheetWrap.value.scrollTop = 0
    syncSection()
  })
}

function resetSlots() {
  for (const slot of [0, 1, 2]) {
    slots[slot].items = []
    slots[slot].loaded = false
  }
}

async function loadSlot(slot) {
  if (!state.form) return
  if (slots[slot].loaded) return
  const res = await call('equipment', slot)
  if (res.ok) {
    slots[slot].items = res.items
    slots[slot].loaded = true
  }
}

async function ensureSlots() {
  await Promise.all([0, 1, 2].map((slot) => loadSlot(slot)))
}

async function reloadSlots() {
  resetSlots()
  await Promise.all([0, 1, 2].map(async (slot) => {
    const res = await call('equipment', slot)
    if (res.ok) {
      slots[slot].items = res.items
      slots[slot].loaded = true
    }
  }))
}

async function loadReference() {
  const [titleRes, skillRes, talentRes] = await Promise.all([
    call('titles'),
    call('skills'),
    call('talents'),
  ])
  if (titleRes.ok) titles.value = titleRes.titles
  if (skillRes.ok) skills.value = skillRes.skills
  if (talentRes.ok) talents.value = talentRes.talents
}

async function fetchSuit() {
  if (!state.form) return
  const seq = ++suitSeq
  try {
    const res = await call('suit', [...state.form.equipment])
    if (seq !== suitSeq) return
    if (res.ok) state.suit = res.suit
  } catch (error) {
    /* 套装资料缺失时保持上一条展示 */
  }
}

watch(
  () => (state.form ? state.form.equipment.join(',') : ''),
  (value, previous) => {
    if (value !== previous) fetchSuit()
  },
)

watch(
  () => (state.form ? state.form.talent : null),
  async (id) => {
    if (id == null) return
    if (state.detail && Number(id) === state.detail.talent) {
      talentInfo.value = state.detail.talentInfo
      return
    }
    try {
      const res = await call('talent', Number(id))
      if (res.ok) talentInfo.value = res.talent
    } catch (error) {
      /* 忽略资料查询失败 */
    }
  },
)

async function consumeOpen(res) {
  if (!res || res.cancelled) return false
  if (!res.ok) {
    pushToast(res.error, 'error')
    return false
  }
  clearDrafts()
  unlocks.clear()
  state.selectedId = null
  state.detail = null
  state.form = null
  state.baseline = null
  state.suit = null
  applySnapshot(res.snapshot)
  if (res.warning) pushToast(res.warning, 'warn')
  await loadReference()
  await reloadSlots()
  if (state.roles.length) await selectRole(state.roles[0].id)
  pushToast(`已载入 ${res.snapshot.name}`, 'success')
  return true
}

async function openSave(path) {
  if (anyDirty.value && !window.confirm('当前有未保存的改动，打开其他存档会丢弃它们。继续？')) return
  busy.value = true
  try {
    await consumeOpen(await call('open_save', path))
  } catch (error) {
    pushToast(String(error), 'error')
  } finally {
    busy.value = false
  }
}

async function openDialog() {
  if (anyDirty.value && !window.confirm('当前有未保存的改动，打开其他存档会丢弃它们。继续？')) return
  busy.value = true
  try {
    const res = await call('open_dialog')
    if (res && res.ok) await consumeOpen(res)
    else if (res && !res.cancelled) pushToast(res.error, 'error')
  } catch (error) {
    pushToast(String(error), 'error')
  } finally {
    busy.value = false
  }
}

async function save(overwrite) {
  if (busy.value) return
  stashDraft()
  if (hpError.value) {
    pushToast(hpError.value, 'error')
    return
  }
  const edits = Object.entries(drafts).map(([id, form]) => ({
    role_id: Number(id),
    hp: Number(form.hp),
    maximum: Number(form.maximum),
    equipment: form.equipment.map(Number),
    title: form.title,
    titleEffect: Number(form.titleEffect),
    talent: Number(form.talent),
    specialty: Number(form.specialty),
    arts: form.arts.map(Number),
  }))
  const unlocked = [...unlocks]
  if (!edits.length && !unlocked.length) {
    pushToast('没有需要保存的改动', 'info')
    return
  }
  if (overwrite && !window.confirm(`覆盖 ${state.saveName}？工具会先备份原档，请确认游戏已退出。`)) {
    return
  }
  busy.value = true
  try {
    const res = await call('save', !!overwrite, edits, unlocked)
    if (!res || res.cancelled) return
    if (!res.ok) {
      pushToast(res.error, 'error')
      return
    }
    clearDrafts()
    unlocks.clear()
    const keep = state.selectedId
    applySnapshot(res.snapshot)
    state.selectedId = null
    state.detail = null
    state.form = null
    state.baseline = null
    state.suit = null
    await loadReference()
    await reloadSlots()
    if (keep != null && state.roles.some((role) => role.id === keep)) {
      await selectRole(keep)
    } else if (state.roles.length) {
      await selectRole(state.roles[0].id)
    }
    pushToast(
      res.backup ? `已保存并校验，原档备份：${res.backup}` : '已保存并校验',
      'success',
    )
  } catch (error) {
    pushToast(String(error), 'error')
  } finally {
    busy.value = false
  }
}

function step(field, delta) {
  const value = Number(state.form[field]) || 0
  state.form[field] = Math.min(9999, Math.max(0, Math.round(value + delta)))
}

function normalize(field) {
  const value = Number(state.form[field])
  state.form[field] = Number.isFinite(value)
    ? Math.min(9999, Math.max(0, Math.round(value)))
    : 0
}

function fillHp() {
  state.form.hp = Number(state.form.maximum) || 0
}

function slotInfo(slot) {
  const id = state.form.equipment[slot]
  return slots[slot].items.find((item) => item.id === id) || null
}

function equipName(slot) {
  const id = state.form.equipment[slot]
  if (state.detail && id === state.detail.equipment[slot]) {
    return state.detail.equipmentNames[slot]
  }
  const info = slotInfo(slot)
  if (info) return info.name
  return id === -1 ? '未装备' : `物品 #${id}`
}

function equipRequirements(slot) {
  const info = slotInfo(slot)
  return info && info.id !== -1 ? info.requirements : []
}

function needsUnlock(slot) {
  const info = slotInfo(slot)
  return !!(info && info.id !== -1 && !info.unlocked)
}

function pendingUnlock(slot) {
  const info = slotInfo(slot)
  return !!(info && info.id !== -1 && unlocks.has(info.id))
}

function toggleUnlock(slot) {
  const info = slotInfo(slot)
  if (!info || info.id === -1) return
  if (unlocks.has(info.id)) unlocks.delete(info.id)
  else unlocks.add(info.id)
}

function artName(index) {
  const id = state.form.arts[index]
  if (!id) return ''
  if (state.detail && id === state.detail.arts[index]) {
    return state.detail.artsNames[index] || nameOf(id)
  }
  return nameOf(id)
}

function artPower(index) {
  const id = state.form.arts[index]
  return id ? powerMap.value.get(id) || 0 : 0
}

function skillItems() {
  return skills.value.map((skill) => ({
    id: skill.id,
    name: skill.name,
    meta: skill.power ? `威力 ${skill.power}` : `#${skill.id}`,
  }))
}

function openTitleEffect() {
  picker.kind = 'titleEffect'
  picker.title = '选择称号特效'
  picker.hint = '存档里只替换编号；要改触发概率，请用顶栏「称号概率」。'
  picker.items = titles.value.map((item) => ({
    id: item.id,
    name: item.name,
    desc: item.desc,
    badge: item.hasChance ? '含概率' : '',
    badgeKind: 'warn',
    meta: `#${item.id}`,
  }))
  picker.selected = state.form.titleEffect
  picker.allowEmpty = true
  picker.emptyLabel = '不使用称号特效'
  picker.emptyValue = -1
  picker.placeholder = '搜索称号特效'
  picker.open = true
}

function openTalent() {
  picker.kind = 'talent'
  picker.title = '选择天赋'
  picker.hint = '仅列出游戏资料中登记的天赋，不会混入普通武学。'
  picker.items = talents.value.map((item) => ({
    id: item.id,
    name: item.name,
    desc: item.effects.length
      ? item.effects.join(' · ')
      : item.detail || item.desc || (item.documented ? '暂无结构化说明' : '仅存档使用，资料未收录'),
    badge: item.documented ? '' : '资料未收录',
    badgeKind: 'warn',
    meta: `#${item.id}`,
  }))
  picker.selected = state.form.talent
  picker.allowEmpty = true
  picker.emptyLabel = '清除天赋'
  picker.emptyValue = -1
  picker.placeholder = '搜索天赋'
  picker.open = true
}

function openSpecialty() {
  picker.kind = 'specialty'
  picker.title = '选择专精武学'
  picker.hint = '专精武学影响该人物使用对应武学时的威力。'
  picker.items = skillItems()
  picker.selected = state.form.specialty
  picker.allowEmpty = true
  picker.emptyLabel = '清除专精'
  picker.emptyValue = 0
  picker.placeholder = '搜索武学'
  picker.open = true
}

function openArt(index) {
  picker.kind = 'art'
  picker.slot = index
  picker.title = `第 ${index + 1} 格武学`
  picker.hint = '仅修改此人物已学会的武学栏位。'
  picker.items = skillItems()
  picker.selected = state.form.arts[index]
  picker.allowEmpty = true
  picker.emptyLabel = '清空此格'
  picker.emptyValue = 0
  picker.placeholder = '搜索武学'
  picker.open = true
}

async function openEquipment(slot) {
  await loadSlot(slot)
  picker.kind = 'equipment'
  picker.slot = slot
  picker.title = `选择${SLOT_NAMES[slot]}`
  picker.hint = '解除装备需求是共享修改，同一件装备对所有人生效。'
  picker.items = slots[slot].items.map((item) => ({
    id: item.id,
    name: item.name,
    desc:
      item.id === -1
        ? ''
        : item.requirements.length
          ? item.requirements.join(' · ')
          : '无需求',
    badge:
      item.id === -1
        ? ''
        : item.unlocked
          ? '无限制'
          : unlocks.has(item.id)
            ? '待解限'
            : '需解限',
    badgeKind: item.unlocked || unlocks.has(item.id) ? 'ok' : 'warn',
    meta: item.id === -1 ? '' : `#${item.id}`,
  }))
  picker.selected = state.form.equipment[slot]
  picker.allowEmpty = false
  picker.placeholder = '搜索装备'
  picker.open = true
}

function openCopyTitle() {
  picker.kind = 'copyTitle'
  picker.title = '复制他人称号'
  picker.hint = '选择人物后复制其显示称号与称号特效。'
  picker.items = state.roles.map((role) => ({
    id: role.id,
    name: role.name,
    desc: role.title || '无称号',
    meta: `#${role.id}`,
  }))
  picker.selected = null
  picker.allowEmpty = false
  picker.placeholder = '搜索人物'
  picker.open = true
}

async function copyTitleFrom(roleId) {
  try {
    const res = await call('role', roleId)
    if (!res.ok) {
      pushToast(res.error, 'error')
      return
    }
    state.form.title = res.role.title
    state.form.titleEffect = res.role.titleEffect
    pushToast(`已复制称号：${res.role.title || '无'}`, 'success')
  } catch (error) {
    pushToast(String(error), 'error')
  }
}

async function onPick(value) {
  if (!state.form) {
    picker.open = false
    return
  }
  if (picker.kind === 'titleEffect') state.form.titleEffect = value
  else if (picker.kind === 'talent') state.form.talent = value
  else if (picker.kind === 'specialty') state.form.specialty = value
  else if (picker.kind === 'art') state.form.arts[picker.slot] = value
  else if (picker.kind === 'equipment') state.form.equipment[picker.slot] = value
  else if (picker.kind === 'copyTitle') await copyTitleFrom(value)
  picker.open = false
}

function syncSection() {
  sectionFrame = 0
  const wrap = sheetWrap.value
  if (!wrap) return
  const offset = wrap.getBoundingClientRect().top + (sectionNav.value?.offsetHeight || 42) + 20
  if (wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 4) {
    activeSection.value = SECTIONS[SECTIONS.length - 1].id
    return
  }
  let current = SECTIONS[0].id
  for (const section of wrap.querySelectorAll('[data-section]')) {
    if (section.getBoundingClientRect().top <= offset) current = section.dataset.section
    else break
  }
  activeSection.value = current
}

function onSheetScroll() {
  if (!sectionFrame) sectionFrame = requestAnimationFrame(syncSection)
}

async function goToSection(id) {
  activeSection.value = id
  await nextTick()
  const wrap = sheetWrap.value
  const target = wrap?.querySelector(`[data-section="${id}"]`)
  if (!wrap || !target) return
  const top = target.getBoundingClientRect().top - wrap.getBoundingClientRect().top + wrap.scrollTop
    - (sectionNav.value?.offsetHeight || 42) - 8
  wrap.scrollTo({ top, behavior: 'smooth' })
}

onBeforeUnmount(() => {
  if (sectionFrame) cancelAnimationFrame(sectionFrame)
  window.removeEventListener('resize', onSheetScroll)
})

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatTime(seconds) {
  const date = new Date(seconds * 1000)
  const month = date.getMonth() + 1
  const day = date.getDate()
  const hour = String(date.getHours()).padStart(2, '0')
  const minute = String(date.getMinutes()).padStart(2, '0')
  return `${month}/${day} ${hour}:${minute}`
}

function pad(id) {
  return String(id).padStart(4, '0')
}

onMounted(async () => {
  window.addEventListener('resize', onSheetScroll)
  try {
    await apiReady()
    const res = await call('bootstrap')
    if (!res.ok) {
      pushToast(res.error, 'error')
      return
    }
    boot.directory = res.directory
    boot.gameRoot = res.gameRoot
    boot.saves = res.saves
    boot.initialPath = res.initialPath
    if (res.initialPath) {
      busy.value = true
      try {
        await consumeOpen(await call('open_save', res.initialPath))
      } finally {
        busy.value = false
      }
    }
  } catch (error) {
    pushToast(String(error), 'error')
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <span class="brand-seal">書</span>
        <div class="brand-text">
          <span class="brand-name">金书红颜录</span>
          <span class="brand-sub">存档校订 · V5.60C</span>
        </div>
      </div>

      <div class="topbar-mid">
        <span v-if="state.saveName" class="save-chip" :class="{ dirty: anyDirty }">
          <span class="save-chip-dot" :class="{ live: anyDirty }"></span>
          {{ state.saveName }}
          <em v-if="anyDirty">{{ unsavedRoles ? `${unsavedRoles} 位人物待保存` : '装备改动待保存' }}</em>
          <em v-else>已载入</em>
        </span>
        <span v-else class="save-chip muted">尚未打开存档</span>
      </div>

      <div class="top-actions">
        <button class="btn ghost tiny" title="改写称号特效触发概率（会改动游戏程序，自动备份）" @click="patchOpen = true">称号概率</button>
        <button class="btn ghost" :disabled="busy" @click="openDialog">打开存档</button>
        <button class="btn primary" :disabled="!canSave" @click="save(false)">另存为</button>
        <button class="btn danger" :disabled="!canSave" @click="save(true)">覆盖原档</button>
      </div>
    </header>

    <div v-if="loading" class="splash">
      <span class="splash-seal">書</span>
      <p>正在展开卷宗…</p>
    </div>

    <div v-else class="body" :class="{ empty: !state.roles.length }">
      <RoleRail
        v-if="state.roles.length"
        :roles="state.roles"
        :selected-id="state.selectedId"
        :query="query"
        @update:query="query = $event"
        @select="selectRole"
      />

      <main ref="sheetWrap" class="sheet-wrap" @scroll="onSheetScroll">
        <div v-if="!state.roles.length" class="welcome">
          <div class="welcome-head">
            <span class="welcome-seal">校</span>
            <div>
              <h1>存档校订</h1>
              <p>选择存档开始。写回原档前请先退出游戏。</p>
            </div>
          </div>

          <div v-if="boot.saves.length" class="welcome-list">
            <button
              v-for="item in boot.saves"
              :key="item.path"
              class="save-item"
              @click="openSave(item.path)"
            >
              <span class="save-item-name">{{ item.name }}</span>
              <span class="save-item-meta">{{ formatSize(item.size) }} · {{ formatTime(item.mtime) }}</span>
            </button>
          </div>
          <p v-else class="welcome-empty">未在 {{ boot.directory }} 发现存档。</p>

          <div class="welcome-actions">
            <button class="btn ghost" @click="openDialog">浏览其他存档</button>
          </div>
          <p class="welcome-foot">称号文字、特效、天赋、专精与武学栏位均可校订；装备解限为共享改动。</p>
        </div>

        <div v-else-if="!state.form" class="sheet-skeleton">
          <span class="skeleton-line wide"></span>
          <span class="skeleton-line"></span>
          <span class="skeleton-line short"></span>
          <p>正在翻阅人物卷宗…</p>
        </div>

        <div v-else class="sheet">
          <div class="sheet-head">
            <div class="head-left">
              <div class="role-heading">
                <span class="role-id">卷宗 {{ pad(state.detail.id) }}</span>
                <h1 class="role-name">{{ state.detail.name }}</h1>
              </div>
              <div class="head-tags">
                <span class="pill">{{ state.form.title || '无称号' }}</span>
                <span v-if="state.detail.innerName && state.detail.innerName !== '无'" class="pill soft">
                  内功 · {{ state.detail.innerName }}
                </span>
                <span v-if="state.detail.lightName && state.detail.lightName !== '无'" class="pill soft">
                  轻功 · {{ state.detail.lightName }}
                </span>
                <span v-if="formDirty" class="pill warn">有未保存改动</span>
              </div>
            </div>
            <div class="head-hp">
              <div class="hp-label">生命 <b>{{ state.form.hp }}</b> / {{ state.form.maximum }}</div>
              <div class="hp-bar"><span :style="{ width: hpPercent + '%' }"></span></div>
            </div>
          </div>

          <nav ref="sectionNav" class="section-nav" aria-label="人物编辑章节">
            <button
              v-for="item in SECTIONS"
              :key="item.id"
              :class="{ active: activeSection === item.id }"
              :aria-current="activeSection === item.id ? 'location' : undefined"
              @click="goToSection(item.id)"
            >{{ item.label }}</button>
          </nav>

          <section id="section-name" class="section" data-section="name">
            <div class="sec-head">
              <span class="sec-no">壹</span>
              <h2>名号</h2>
              <span class="sec-hint">显示称号最多 10 字节 GBK（约 5 个汉字）</span>
            </div>
            <div class="field-row">
              <label class="field-label">显示称号</label>
              <input
                v-model="state.form.title"
                class="text-input"
                maxlength="10"
                placeholder="输入称号文字"
                spellcheck="false"
              />
              <button class="btn tiny" @click="openCopyTitle">复制他人</button>
            </div>
            <div class="field-row">
              <label class="field-label">称号特效</label>
              <button class="select-display" @click="openTitleEffect">
                <span class="select-text">
                  {{ currentTitleInfo ? `#${currentTitleInfo.id} · ${currentTitleInfo.name}` : '未设置' }}
                </span>
                <span class="select-caret">▾</span>
              </button>
              <button class="btn tiny ghost" @click="state.form.titleEffect = -1">清除</button>
            </div>
            <p v-if="currentTitleInfo && currentTitleInfo.desc" class="effect-desc">
              {{ currentTitleInfo.desc }}
            </p>
            <p class="hint">这里只替换存档中的特效编号；要改变实际触发概率，请用顶栏「称号概率」。</p>
          </section>

          <section id="section-talent" class="section" data-section="talent">
            <div class="sec-head">
              <span class="sec-no">贰</span>
              <h2>天赋</h2>
              <span class="sec-hint">来自游戏天赋资料</span>
            </div>
            <div class="field-row">
              <label class="field-label">当前天赋</label>
              <button class="select-display" @click="openTalent">
                <span class="select-text">{{ currentTalentName }}</span>
                <span class="select-caret">▾</span>
              </button>
              <button class="btn tiny ghost" @click="state.form.talent = -1">清除</button>
            </div>
            <div v-if="currentTalentEffects.length" class="talent-effects">
              <div v-for="effect in currentTalentEffects" :key="effect" class="talent-effect">
                <span class="talent-effect-dot"></span>
                <span>{{ effect }}</span>
              </div>
            </div>
            <p v-else-if="currentTalentDetail" class="talent-detail">{{ currentTalentDetail }}</p>
            <p v-else-if="currentTalentDesc" class="talent-detail">{{ currentTalentDesc }}</p>
            <p v-else class="hint">游戏资料中没有此项天赋的效果说明。</p>
          </section>

          <section id="section-arts" class="section" data-section="arts">
            <div class="sec-head">
              <span class="sec-no">叁</span>
              <h2>功法</h2>
              <span class="sec-hint">内功、轻功与效果文本</span>
            </div>
            <div class="art-effects">
              <div v-if="state.detail.innerInfo" class="art-effect-card">
                <div class="art-effect-head">
                  <span class="art-effect-kind">内功</span>
                  <span class="art-effect-name">{{ state.detail.innerInfo.name }}</span>
                </div>
                <p v-if="state.detail.innerInfo.effect" class="art-effect-text">{{ state.detail.innerInfo.effect }}</p>
                <p v-else class="hint">游戏资料中没有此内功的效果说明。</p>
              </div>
              <div v-if="state.detail.lightInfo" class="art-effect-card">
                <div class="art-effect-head">
                  <span class="art-effect-kind">轻功</span>
                  <span class="art-effect-name">{{ state.detail.lightInfo.name }}</span>
                </div>
                <p v-if="state.detail.lightInfo.effect" class="art-effect-text">{{ state.detail.lightInfo.effect }}</p>
                <p v-else class="hint">游戏资料中没有此轻功的效果说明。</p>
              </div>
              <p v-if="!state.detail.innerInfo && !state.detail.lightInfo" class="hint">未设置内功与轻功。</p>
            </div>
          </section>

          <section id="section-specialty" class="section" data-section="specialty">
            <div class="sec-head">
              <span class="sec-no">肆</span>
              <h2>专精武学</h2>
              <span class="sec-hint">影响对应武学的发挥</span>
            </div>
            <div class="field-row">
              <label class="field-label">专精</label>
              <button class="select-display" @click="openSpecialty">
                <span class="select-text">
                  {{ state.form.specialty ? nameOf(state.form.specialty) : '未设置' }}
                </span>
                <span
                  v-if="state.form.specialty && specialtyPower"
                  class="power-chip"
                  :title="`基础威力 ${specialtyPower}，专精 ×1.2`"
                >威力 {{ specialtyPowerEffective }}</span>
                <span class="select-caret">▾</span>
              </button>
              <button class="btn tiny ghost" @click="state.form.specialty = 0">清除</button>
            </div>
          </section>

          <section id="section-skills" class="section" data-section="skills">
            <div class="sec-head">
              <span class="sec-no">伍</span>
              <h2>武学修为</h2>
              <span class="sec-hint">人物前 {{ ARTS }} 格武学</span>
            </div>
            <div class="arts-grid">
              <button
                v-for="(value, index) in state.form.arts"
                :key="index"
                class="art-slot"
                :class="{
                  filled: value > 0,
                  changed: state.baseline && value !== state.baseline.arts[index],
                }"
                :title="value ? artName(index) : `第 ${index + 1} 格 · 空槽位`"
                @click="openArt(index)"
              >
                <span class="art-line">
                  <span class="art-index">{{ String(index + 1).padStart(2, '0') }}</span>
                  <span class="art-name">{{ value ? artName(index) : '空槽位' }}</span>
                </span>
                <span v-if="value && artPower(index)" class="art-power">威力 {{ artPower(index) }}</span>
                <span
                  v-if="value"
                  class="art-clear"
                  title="清空此格"
                  @click.stop="state.form.arts[index] = 0"
                >×</span>
              </button>
            </div>
          </section>

          <section id="section-health" class="section" data-section="health">
            <div class="sec-head">
              <span class="sec-no">陆</span>
              <h2>生命</h2>
              <span class="sec-hint">0 – 9999，当前生命不高于上限</span>
            </div>
            <div class="hp-panel" :class="{ low: hpPercent <= 25 }">
              <div class="hp-cell">
                <div class="hp-cell-head"><span>当前生命</span><em>HP</em></div>
                <div class="hp-stepper">
                  <button class="num-step" title="减 100" @click="step('hp', -100)">−</button>
                  <input v-model.number="state.form.hp" type="number" min="0" max="9999" @blur="normalize('hp')" />
                  <button class="num-step" title="加 100" @click="step('hp', 100)">＋</button>
                </div>
              </div>
              <div class="hp-slash">/</div>
              <div class="hp-cell">
                <div class="hp-cell-head"><span>生命上限</span><em>MAX</em></div>
                <div class="hp-stepper">
                  <button class="num-step" title="减 100" @click="step('maximum', -100)">−</button>
                  <input v-model.number="state.form.maximum" type="number" min="0" max="9999" @blur="normalize('maximum')" />
                  <button class="num-step" title="加 100" @click="step('maximum', 100)">＋</button>
                </div>
              </div>
              <div class="hp-footer">
                <div class="hp-meter"><span :style="{ width: hpPercent + '%' }"></span></div>
                <span class="hp-percent">{{ Math.round(hpPercent) }}%</span>
                <button class="btn tiny ghost" @click="fillHp">回满</button>
              </div>
            </div>
            <p v-if="hpError" class="field-error">{{ hpError }}</p>
          </section>

          <section id="section-gear" class="section" data-section="gear">
            <div class="sec-head">
              <span class="sec-no">柒</span>
              <h2>装备</h2>
              <span class="sec-hint">按件解除需求，改动对全存档共享</span>
            </div>
            <div class="gear-grid">
              <div v-for="slot in 3" :key="slot" class="gear-card">
                <div class="gear-head">
                  <span class="gear-glyph" aria-hidden="true">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                      <path v-for="path in SLOT_ICONS[slot - 1]" :key="path" :d="path" />
                    </svg>
                  </span>
                  <span class="gear-slot">{{ SLOT_NAMES[slot - 1] }}</span>
                  <span
                    v-if="needsUnlock(slot - 1)"
                    class="badge"
                    :class="pendingUnlock(slot - 1) ? 'ok' : 'warn'"
                  >
                    {{ pendingUnlock(slot - 1) ? '待解限' : '需解限' }}
                  </span>
                </div>
                <button class="gear-name" @click="openEquipment(slot - 1)">
                  {{ equipName(slot - 1) }}
                </button>
                <p v-if="equipRequirements(slot - 1).length" class="gear-req">
                  {{ equipRequirements(slot - 1).join(' · ') }}
                </p>
                <p v-else class="gear-req muted">无装备需求</p>
                <div class="gear-actions">
                  <button class="btn tiny" @click="openEquipment(slot - 1)">更换</button>
                  <button
                    v-if="needsUnlock(slot - 1)"
                    class="btn tiny ghost"
                    :class="{ active: pendingUnlock(slot - 1) }"
                    @click="toggleUnlock(slot - 1)"
                  >
                    {{ pendingUnlock(slot - 1) ? '取消解限' : '解除需求' }}
                  </button>
                </div>
              </div>
            </div>
            <p v-if="unlocks.size" class="hint warn-text">
              待解除需求的装备 {{ unlocks.size }} 件，保存后对所有人生效。
            </p>
          </section>

          <section id="section-suit" class="section" data-section="suit">
            <div class="sec-head">
              <span class="sec-no">捌</span>
              <h2>套装效果</h2>
              <span class="sec-hint">随当前装备自动匹配</span>
            </div>
            <SuitPanel :suit="state.suit" />
          </section>

          <footer class="sheet-foot">
            保存时会重新校验存档结构，只允许改动人物称号、天赋、专精、武学、生命、装备与所选装备的需求字段。
          </footer>
        </div>
      </main>
    </div>

    <Picker
      :open="picker.open"
      :title="picker.title"
      :hint="picker.hint"
      :items="picker.items"
      :selected="picker.selected"
      :placeholder="picker.placeholder"
      :allow-empty="picker.allowEmpty"
      :empty-label="picker.emptyLabel"
      :empty-value="picker.emptyValue"
      @select="onPick"
      @close="picker.open = false"
    />
    <PatchDialog :open="patchOpen" @close="patchOpen = false" />
    <ToastHost :toasts="toasts" />
  </div>
</template>
