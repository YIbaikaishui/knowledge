<script setup lang="ts">
import type { Component } from 'vue'

withDefaults(
  defineProps<{
    title: string
    description?: string
    icon?: Component
    /** Small eyebrow above the title, e.g. the module code. */
    eyebrow?: string
  }>(),
  { description: '', icon: undefined, eyebrow: '' },
)
</script>

<template>
  <section class="flex flex-wrap items-start justify-between gap-3">
    <div class="flex min-w-0 items-center gap-3">
      <span
        v-if="icon"
        class="bg-primary/10 text-primary ring-primary/10 flex size-10 shrink-0 items-center justify-center rounded-xl ring-1"
        aria-hidden="true"
      >
        <component :is="icon" class="size-5" />
      </span>
      <div class="min-w-0">
        <p
          v-if="eyebrow"
          class="text-muted-foreground mb-0.5 text-[11px] font-medium tracking-[0.12em] uppercase"
        >
          {{ eyebrow }}
        </p>
        <h1 class="truncate text-lg leading-tight font-semibold tracking-tight">{{ title }}</h1>
        <p v-if="description" class="text-muted-foreground mt-1 text-xs leading-relaxed">
          {{ description }}
        </p>
      </div>
    </div>
    <div class="flex shrink-0 flex-wrap items-center gap-2">
      <slot name="actions" />
    </div>
  </section>
</template>
