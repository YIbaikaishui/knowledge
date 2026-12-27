export type NavIconName =
  | 'tasks'
  | 'assets'
  | 'org'
  | 'members'
  | 'agents'
  | 'api-keys'
  | 'wiki'
  | 'code-graph'
  | 'skills'
  | 'chat-memory'

/**
 * Where a navigation entry lives in the product surface.
 * - `online`: shipped and usable
 * - `planned`: reserved route, rendered as a placeholder page
 */
export type NavStatus = 'online' | 'planned'

export type NavLeaf = {
  kind: 'leaf'
  name: string
  path: string
  title: string
  icon: NavIconName
  /** Short label shown in the sidebar next to the title. */
  caption?: string
  status?: NavStatus
  placeholder?: boolean
}

export type NavGroup = {
  kind: 'group'
  name: string
  title: string
  icon: NavIconName
  children: NavLeaf[]
}

export type NavEntry = NavLeaf | NavGroup

export const PINNED_PATH = '/wiki'

/**
 * Sidebar order: the shipped console pages first, the roadmap group last,
 * so the two tiers never look like one mixed list.
 */
export const navEntries: NavEntry[] = [
  {
    kind: 'group',
    name: 'workspace',
    title: '控制台',
    icon: 'wiki',
    children: [
      {
        kind: 'leaf',
        name: 'wiki',
        path: '/wiki',
        title: 'Wiki 知识库',
        icon: 'wiki',
        caption: '导入 · 检索 · 问答',
        status: 'online',
      },
      {
        kind: 'leaf',
        name: 'chat-memory',
        path: '/chat-memory',
        title: 'Chat_Memory',
        icon: 'chat-memory',
        caption: '分层记忆',
        status: 'online',
      },
      {
        kind: 'leaf',
        name: 'api-keys',
        path: '/api-keys',
        title: 'API Key',
        icon: 'api-keys',
        caption: 'MCP · CLI 凭据',
        status: 'online',
      },
    ],
  },
  {
    kind: 'group',
    name: 'roadmap',
    title: '规划中',
    icon: 'assets',
    children: [
      {
        kind: 'leaf',
        name: 'tasks',
        path: '/tasks',
        title: '任务看板',
        icon: 'tasks',
        status: 'planned',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'code-graph',
        path: '/code-graph',
        title: 'Code_Graph',
        icon: 'code-graph',
        status: 'planned',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'skills',
        path: '/skills',
        title: 'Skill 技能',
        icon: 'skills',
        status: 'planned',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'members',
        path: '/members',
        title: '成员管理',
        icon: 'members',
        status: 'planned',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'agents',
        path: '/agents',
        title: 'Agents 管理',
        icon: 'agents',
        status: 'planned',
        placeholder: true,
      },
    ],
  },
]

export const allNavItems: NavLeaf[] = navEntries.flatMap((entry) =>
  entry.kind === 'group' ? entry.children : [entry],
)

export const onlineNavItems = allNavItems.filter((item) => item.status !== 'planned')

export function findNavItem(path: string): NavLeaf | undefined {
  return allNavItems.find((item) => item.path === path)
}

/** Parent group of a route, used by the header breadcrumb. */
export function findNavGroup(path: string): NavGroup | undefined {
  return navEntries.find(
    (entry): entry is NavGroup =>
      entry.kind === 'group' && entry.children.some((child) => child.path === path),
  )
}
