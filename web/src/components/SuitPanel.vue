<script setup>
defineProps({
  suit: { type: Object, default: null },
})
</script>

<template>
  <div v-if="suit" class="suit">
    <div class="suit-head">
      <span class="suit-seal">套</span>
      <div class="suit-head-text">
        <div class="suit-title-row">
          <div class="suit-name">{{ suit.name }}</div>
          <span class="suit-active">已激活</span>
        </div>
        <div class="suit-pieces">
          <span v-for="piece in suit.pieces" :key="piece.slot" class="piece">
            {{ piece.slot }} · {{ piece.name }}
          </span>
        </div>
      </div>
    </div>

    <div class="suit-body">
      <div v-if="suit.bonuses.length" class="suit-block">
        <div class="suit-label">属性加成</div>
        <div class="bonus-grid">
          <span
            v-for="bonus in suit.bonuses"
            :key="bonus.label"
            class="bonus"
            :class="bonus.value > 0 ? 'up' : 'down'"
          >
            {{ bonus.label }}
            <b>{{ bonus.value > 0 ? '+' : '' }}{{ bonus.value }}</b>
          </span>
        </div>
      </div>

      <div class="suit-block">
        <div class="suit-label">套装武学</div>
        <div class="grant-list">
          <div v-if="suit.inner" class="grant">
            <div class="grant-head">
              <span class="grant-kind">内功</span>
              <span class="grant-name">{{ suit.inner.name }}</span>
            </div>
            <p v-if="suit.inner.effect" class="grant-effects">{{ suit.inner.effect }}</p>
          </div>
          <div v-if="suit.light" class="grant">
            <div class="grant-head">
              <span class="grant-kind">轻功</span>
              <span class="grant-name">{{ suit.light.name }}</span>
            </div>
            <p v-if="suit.light.effect" class="grant-effects">{{ suit.light.effect }}</p>
          </div>
          <div v-if="suit.talent" class="grant">
            <div class="grant-head">
              <span class="grant-kind">天赋</span>
              <span class="grant-name">{{ suit.talent.name }}</span>
            </div>
            <p v-if="suit.talent.effects && suit.talent.effects.length" class="grant-effects">
              {{ suit.talent.effects.join(' · ') }}
            </p>
            <p v-else-if="suit.talent.detail" class="grant-effects">{{ suit.talent.detail }}</p>
          </div>
          <div v-if="!suit.inner && !suit.light && !suit.talent" class="grant muted">
            此套装没有额外授予武学。
          </div>
        </div>
      </div>
    </div>
  </div>

  <div v-else class="suit-empty">
    <span class="suit-empty-mark">◇</span>
    <span>当前装备未组成套装。装备对应的武器、防具与坐骑后，此处会显示套装属性。</span>
  </div>
</template>
