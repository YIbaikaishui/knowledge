import type { MemoryLayer } from '@/types/memory'

export type MemoryLayerMeta = {
  value: MemoryLayer
  /** Compact label shown on badges. */
  label: string
  /** Longer label with the raw layer value, used in selects. */
  optionLabel: string
  hint: string
  className: string
}

const RAW: MemoryLayerMeta = {
  value: 'raw',
  label: 'L0 原始',
  optionLabel: 'L0 原始（raw）',
  hint: 'L0 原始层：会话原文片段、引用、未加工记录',
  className:
    'border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-zinc-500/30 dark:bg-zinc-500/10 dark:text-zinc-300',
}

const FACT: MemoryLayerMeta = {
  value: 'fact',
  label: 'L1 事实',
  optionLabel: 'L1 事实（fact）',
  hint: 'L1 事实层：原子事实，一条只讲一件事（默认）',
  className:
    'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300',
}

const PREFERENCE: MemoryLayerMeta = {
  value: 'preference',
  label: 'L2 偏好',
  optionLabel: 'L2 偏好（preference）',
  hint: 'L2 稳定层：跨会话稳定的偏好',
  className:
    'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-500/30 dark:bg-sky-500/10 dark:text-sky-300',
}

const DECISION: MemoryLayerMeta = {
  value: 'decision',
  label: 'L2 决策',
  optionLabel: 'L2 决策（decision）',
  hint: 'L2 稳定层：已拍板且需长期遵守的决策',
  className:
    'border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-500/30 dark:bg-violet-500/10 dark:text-violet-300',
}

export const MEMORY_LAYERS: MemoryLayerMeta[] = [RAW, FACT, PREFERENCE, DECISION]

export function memoryLayerMeta(layer: string): MemoryLayerMeta {
  return MEMORY_LAYERS.find((meta) => meta.value === layer) ?? FACT
}

export function isMemoryLayer(value: string): value is MemoryLayer {
  return MEMORY_LAYERS.some((meta) => meta.value === value)
}

/** Parse a comma-separated tag input, trimming and deduplicating like the backend. */
export function parseTagInput(value: string): string[] {
  const tags: string[] = []
  for (const part of value.split(',')) {
    const tag = part.trim()
    if (tag && !tags.includes(tag)) {
      tags.push(tag)
    }
  }
  return tags
}
