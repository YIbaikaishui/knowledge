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

export type NavLeaf = {
  kind: 'leaf'
  name: string
  path: string
  title: string
  icon: NavIconName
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

export const navEntries: NavEntry[] = [
  {
    kind: 'leaf',
    name: 'tasks',
    path: '/tasks',
    title: '任务看板',
    icon: 'tasks',
    placeholder: true,
  },
  {
    kind: 'group',
    name: 'assets',
    title: '资产管理',
    icon: 'assets',
    children: [
      { kind: 'leaf', name: 'wiki', path: '/wiki', title: 'Wiki 知识库', icon: 'wiki' },
      {
        kind: 'leaf',
        name: 'code-graph',
        path: '/code-graph',
        title: 'Code_Graph',
        icon: 'code-graph',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'skills',
        path: '/skills',
        title: 'Skill 技能',
        icon: 'skills',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'chat-memory',
        path: '/chat-memory',
        title: 'Chat_Memory',
        icon: 'chat-memory',
        placeholder: true,
      },
    ],
  },
  {
    kind: 'group',
    name: 'org',
    title: '组织与权限',
    icon: 'org',
    children: [
      {
        kind: 'leaf',
        name: 'members',
        path: '/members',
        title: '成员管理',
        icon: 'members',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'agents',
        path: '/agents',
        title: 'Agents 管理',
        icon: 'agents',
        placeholder: true,
      },
      {
        kind: 'leaf',
        name: 'api-keys',
        path: '/api-keys',
        title: 'API Key',
        icon: 'api-keys',
        placeholder: true,
      },
    ],
  },
]

export const allNavItems: NavLeaf[] = navEntries.flatMap((entry) =>
  entry.kind === 'group' ? entry.children : [entry],
)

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
