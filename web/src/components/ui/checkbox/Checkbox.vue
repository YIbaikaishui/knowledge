<script setup lang="ts">
import { Check, Minus } from '@lucide/vue'
import { computed, type HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'

const model = defineModel<boolean>({ default: false })

const props = defineProps<{
  class?: HTMLAttributes['class']
  indeterminate?: boolean
  disabled?: boolean
  label?: string
}>()

const ariaChecked = computed(() => {
  if (props.indeterminate) {
    return 'mixed'
  }
  return model.value ? 'true' : 'false'
})

function toggle() {
  if (props.disabled) {
    return
  }
  model.value = !model.value
}
</script>

<template>
  <button
    type="button"
    role="checkbox"
    :aria-checked="ariaChecked"
    :aria-label="label"
    :disabled="disabled"
    :class="
      cn(
        'flex size-4 shrink-0 cursor-pointer items-center justify-center rounded-[3px] border transition-colors disabled:cursor-not-allowed disabled:opacity-50',
        model || indeterminate
          ? 'border-primary bg-primary text-primary-foreground'
          : 'border-input bg-background hover:border-primary',
        props.class,
      )
    "
    @click.stop="toggle"
  >
    <Minus v-if="indeterminate" class="size-3" />
    <Check v-else-if="model" class="size-3" />
  </button>
</template>
