<script setup>
defineProps({
  toasts: { type: Array, default: () => [] },
})
</script>

<template>
  <div class="toast-host">
    <TransitionGroup name="toast">
      <div v-for="toast in toasts" :key="toast.id" class="toast" :class="toast.kind">
        <span class="toast-mark"></span>
        <span class="toast-text">{{ toast.message }}</span>
      </div>
    </TransitionGroup>
  </div>
</template>
