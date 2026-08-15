<script setup lang="ts">
import { Construction } from '@lucide/vue'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { Card } from '@/components/ui/card'

const route = useRoute()
const title = computed(() =>
  typeof route.meta.title === 'string' ? route.meta.title : '即将上线',
)
</script>

<template>
  <Card class="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
    <Construction class="text-muted-foreground size-10" />
    <h1 class="text-lg font-semibold">{{ title }}</h1>
    <p class="text-muted-foreground text-sm">即将上线，当前仅 Wiki 知识库已接入入库与检索。</p>
  </Card>
</template>
