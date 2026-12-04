<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps({
  roles: { type: Array, default: () => [] },
  selectedId: { type: Number, default: null },
  query: { type: String, default: '' },
})
const emit = defineEmits(['update:query', 'select'])

const ITEM = 42
const viewport = ref(null)
const scrollTop = ref(0)
const viewHeight = ref(560)
let observer = null

onMounted(() => {
  if (!viewport.value) return
  viewHeight.value = viewport.value.clientHeight || 560
  observer = new ResizeObserver((entries) => {
    viewHeight.value = entries[0].contentRect.height
  })
  observer.observe(viewport.value)
})
onBeforeUnmount(() => observer && observer.disconnect())

const filtered = computed(() => {
  const q = props.query.trim().toLowerCase()
  if (!q) return props.roles
  return props.roles.filter((role) => {
    if (String(role.id) === q) return true
    return (
      role.name.toLowerCase().includes(q) ||
      (role.title || '').toLowerCase().includes(q) ||
      String(role.id).includes(q)
    )
  })
})

const totalHeight = computed(() => filtered.value.length * ITEM)
const start = computed(() => Math.max(0, Math.floor(scrollTop.value / ITEM) - 8))
const end = computed(() =>
  Math.min(
    filtered.value.length,
    Math.ceil((scrollTop.value + viewHeight.value) / ITEM) + 8,
  ),
)
const visible = computed(() =>
  filtered.value.slice(start.value, end.value).map((row, index) => ({
    ...row,
    _index: start.value + index,
  })),
)

function onScroll(event) {
  scrollTop.value = event.target.scrollTop
}
function onInput(event) {
  emit('update:query', event.target.value)
  scrollTop.value = 0
  if (viewport.value) viewport.value.scrollTop = 0
}
function clearQuery() {
  emit('update:query', '')
  scrollTop.value = 0
  if (viewport.value) viewport.value.scrollTop = 0
}
function pad(id) {
  return String(id).padStart(4, '0')
}
</script>

<template>
  <aside class="rail">
    <div class="rail-head">
      <div class="rail-head-row">
        <span class="rail-title">人物名录</span>
        <span class="rail-count">{{ filtered.length }}<i>/{{ roles.length }}</i></span>
      </div>
      <label class="search">
        <span class="search-glyph">寻</span>
        <input
          :value="query"
          placeholder="搜索姓名 · 称号 · 编号"
          spellcheck="false"
          @input="onInput"
        />
        <button v-if="query" class="search-clear" @click="clearQuery">×</button>
      </label>
    </div>

    <div ref="viewport" class="rail-view" @scroll="onScroll">
      <div class="rail-spacer" :style="{ height: totalHeight + 'px' }">
        <button
          v-for="row in visible"
          :key="row.id"
          class="role-row"
          :class="{ active: row.id === selectedId }"
          :style="{ transform: `translateY(${row._index * ITEM}px)` }"
          @click="$emit('select', row.id)"
        >
          <span class="role-row-id">{{ pad(row.id) }}</span>
          <span class="role-row-main">
            <span class="role-row-name">{{ row.name }}</span>
            <span class="role-row-title">{{ row.title || '暂无称号' }}</span>
          </span>
        </button>
      </div>
      <div v-if="!filtered.length" class="rail-empty">没有匹配的人物</div>
    </div>

    <div class="rail-foot">单击人物开始校订</div>
  </aside>
</template>
