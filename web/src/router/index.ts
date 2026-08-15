import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useTabsStore } from '@/stores/tabs'
import AppShell from '@/layouts/AppShell.vue'
import LoginView from '@/views/LoginView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { public: true },
    },
    {
      path: '/',
      component: AppShell,
      children: [
        { path: '', redirect: '/wiki' },
        {
          path: 'wiki',
          name: 'wiki',
          component: () => import('@/views/wiki/WikiView.vue'),
          meta: { title: 'Wiki 知识库' },
        },
        {
          path: 'tasks',
          name: 'tasks',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: '任务看板' },
        },
        {
          path: 'members',
          name: 'members',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: '成员管理' },
        },
        {
          path: 'agents',
          name: 'agents',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: 'Agents 管理' },
        },
        {
          path: 'api-keys',
          name: 'api-keys',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: 'API Key' },
        },
        {
          path: 'code-graph',
          name: 'code-graph',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: 'Code_Graph' },
        },
        {
          path: 'skills',
          name: 'skills',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: 'Skill 技能' },
        },
        {
          path: 'chat-memory',
          name: 'chat-memory',
          component: () => import('@/views/placeholders/PlaceholderView.vue'),
          meta: { title: 'Chat_Memory' },
        },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  const isPublic = to.meta.public === true

  if (!isPublic && !auth.isAuthenticated) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  if (to.path === '/login' && auth.isAuthenticated) {
    return '/wiki'
  }

  if (!isPublic && auth.isAuthenticated && !auth.user) {
    try {
      await auth.loadMe()
    } catch {
      auth.logout()
      return { path: '/login', query: { redirect: to.fullPath } }
    }
  }

  if (!isPublic) {
    useTabsStore().openPath(to.path)
  }
})

export default router
