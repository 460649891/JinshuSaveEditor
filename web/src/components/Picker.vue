<script setup>
import { computed, nextTick, ref, watch } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: '选择' },
  hint: { type: String, default: '' },
  items: { type: Array, default: () => [] },
  selected: { type: [Number, String], default: null },
  placeholder: { type: String, default: '输入关键字筛选' },
  allowEmpty: { type: Boolean, default: false },
  emptyLabel: { type: String, default: '不使用' },
  emptyValue: { type: [Number, String], default: -1 },
})
const emit = defineEmits(['select', 'close'])

const LIMIT = 240
const search = ref('')
const input = ref(null)

watch(
  () => props.open,
  async (open) => {
    if (!open) return
    search.value = ''
    await nextTick()
    input.value && input.value.focus()
  },
)

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return props.items
  return props.items.filter(
    (item) =>
      item.name.toLowerCase().includes(q) ||
      (item.desc || '').toLowerCase().includes(q) ||
      String(item.id).includes(q),
  )
})
const shown = computed(() => filtered.value.slice(0, LIMIT))

function choose(value) {
  emit('select', value)
}
</script>

<template>
  <Transition name="modal">
    <div v-if="open" class="modal-mask" @mousedown.self="$emit('close')">
      <div class="modal" role="dialog" aria-modal="true">
        <header class="modal-head">
          <div class="modal-title-wrap">
            <h3>{{ title }}</h3>
            <p v-if="hint">{{ hint }}</p>
          </div>
          <button class="modal-x" title="关闭" @click="$emit('close')">×</button>
        </header>

        <label class="modal-search">
          <span class="search-glyph">寻</span>
          <input
            ref="input"
            v-model="search"
            :placeholder="placeholder"
            spellcheck="false"
            @keydown.esc="$emit('close')"
          />
          <span class="modal-count">{{ filtered.length }}</span>
        </label>

        <div class="modal-list">
          <button
            v-if="allowEmpty"
            class="pick-row empty"
            :class="{ selected: selected === emptyValue }"
            @click="choose(emptyValue)"
          >
            <span class="pick-name">{{ emptyLabel }}</span>
          </button>

          <button
            v-for="item in shown"
            :key="item.id"
            class="pick-row"
            :class="{ selected: item.id === selected }"
            @click="choose(item.id)"
          >
            <span class="pick-main">
              <span class="pick-name">{{ item.name }}</span>
              <span v-if="item.desc" class="pick-desc">{{ item.desc }}</span>
            </span>
            <span class="pick-side">
              <span v-if="item.badge" class="badge" :class="item.badgeKind || 'warn'">{{ item.badge }}</span>
              <span v-if="item.meta" class="pick-meta">{{ item.meta }}</span>
            </span>
          </button>

          <p v-if="!filtered.length" class="pick-none">没有匹配项</p>
          <p v-if="filtered.length > shown.length" class="pick-more">
            已显示前 {{ shown.length }} 项，请继续输入以缩小范围。
          </p>
        </div>
      </div>
    </div>
  </Transition>
</template>
