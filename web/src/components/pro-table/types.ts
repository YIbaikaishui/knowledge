export type ProColumnAlign = 'left' | 'center' | 'right'

export type ProColumn = {
  key: string
  title: string
  /** Any CSS width, e.g. `'120px'`. Omit to let the column flex. */
  width?: string
  align?: ProColumnAlign
  sortable?: boolean
  /** Render the default cell text in the brand color, like Geeker's key columns. */
  primary?: boolean
  /** Set to false to keep the column out of the column-settings dropdown. */
  hideable?: boolean
}

export type SortOrder = 'asc' | 'desc'

export type ProSort = {
  key: string
  order: SortOrder
}
