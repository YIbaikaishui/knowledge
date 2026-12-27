<script setup lang="ts">
defineProps<{
  label: string
  for?: string
}>()
</script>

<template>
  <div class="flex h-8 min-w-0 items-center gap-2.5">
    <label
      :for="$props.for"
      class="text-muted-foreground w-16 shrink-0 text-right text-xs whitespace-nowrap"
    >
      {{ label }}：
    </label>
    <div class="min-w-0 flex-1">
      <slot />
    </div>
  </div>
</template>
