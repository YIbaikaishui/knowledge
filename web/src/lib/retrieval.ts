import type { MatchSource } from '@/types/wiki'

export type RetrievalSourceBadge = { label: string; className: string }

/** Minimal hit shape needed to explain where a retrieval hit came from. */
export type ScoredHit = {
  score: number
  rrf_score: number | null
  vector_rank: number | null
  keyword_rank: number | null
  vector_score: number | null
  keyword_score: number | null
  matched_by: MatchSource[]
}

/** Badge describing which retrieval path(s) recalled the hit (shared by Wiki and Chat_Memory). */
export function matchSourceBadge(sources: MatchSource[] | undefined): RetrievalSourceBadge | null {
  const matched = sources ?? []
  const hasVector = matched.includes('vector')
  const hasKeyword = matched.includes('keyword')
  if (hasVector && hasKeyword) {
    return {
      label: '向量+关键词',
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300',
    }
  }
  if (hasVector) {
    return {
      label: '向量',
      className:
        'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-500/30 dark:bg-sky-500/10 dark:text-sky-300',
    }
  }
  if (hasKeyword) {
    return {
      label: '关键词',
      className:
        'border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-500/30 dark:bg-violet-500/10 dark:text-violet-300',
    }
  }
  return null
}

export function formatScore(score: number) {
  return Number.isFinite(score) ? score.toFixed(3) : '—'
}

/** Human-readable score: RRF for hybrid, keyword score for lexical-only, cosine otherwise. */
export function scoreLabel(hit: ScoredHit): string {
  if (!Number.isFinite(hit.score)) {
    return '—'
  }
  if (hit.rrf_score != null) {
    return `RRF ${hit.score.toFixed(4)}`
  }
  if (hit.matched_by?.includes('keyword') && !hit.matched_by?.includes('vector')) {
    return `关键词 ${formatScore(hit.score)}`
  }
  return `余弦 ${formatScore(hit.score)}`
}

/** Tooltip explaining the ranks and raw scores behind the final score. */
export function scoreTitle(hit: ScoredHit): string {
  const parts: string[] = []
  if (hit.vector_rank != null) {
    const detail = hit.vector_score != null ? `（余弦 ${formatScore(hit.vector_score)}）` : ''
    parts.push(`向量路第 ${hit.vector_rank} 名${detail}`)
  }
  if (hit.keyword_rank != null) {
    const detail = hit.keyword_score != null ? `（关键词分 ${formatScore(hit.keyword_score)}）` : ''
    parts.push(`关键词路第 ${hit.keyword_rank} 名${detail}`)
  }
  if (hit.rrf_score != null) {
    parts.push(`RRF(k=60) = ${hit.rrf_score.toFixed(5)}`)
  }
  return parts.join(' · ')
}
