import { QueryClient, useMutation, useQuery, useQueryClient, type UseQueryOptions } from '@tanstack/react-query'
import type { components } from './schema'

export type S = components['schemas']

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly field: string | null = null,
    readonly params: Record<string, unknown> = {},
    readonly requestId: string | null = null,
  ) {
    super(message)
  }
}

let csrf = ''
export const setCsrf = (token: string) => {
  csrf = token
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      credentials: 'same-origin',
      headers: { ...(method === 'GET' ? {} : { 'x-csrf-token': csrf }), ...(body !== undefined && !form ? { 'content-type': 'application/json' } : {}) },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'network', 'network error')
  }
  if (!response.ok) {
    const e = (await response.json().catch(() => null))?.error
    if (response.status === 401 && path !== '/auth/session' && path !== '/auth/login') queryClient.setQueryData(['/auth/session'], null)
    throw new ApiError(response.status, e?.code ?? 'server_error', e?.message ?? response.statusText, e?.field ?? null, e?.params ?? {}, e?.request_id ?? null)
  }
  return (await response.json()) as T
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 600),
    },
  },
})

/** Enter or leave an account and forget everything cached for the previous one. */
export function switchSession(session: S['SessionOut'] | null) {
  // The session query itself must stay: the app observes it, and clear() would cut that link.
  queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== '/auth/session' })
  if (session) setCsrf(session.csrf_token)
  queryClient.setQueryData(['/auth/session'], session)
}

/** GET as a query. The path is the cache key, so `invalidate` works by path prefix. */
export function useApi<T>(path: string | null, options: Partial<UseQueryOptions<T, ApiError>> = {}) {
  return useQuery<T, ApiError>({ queryKey: [path], queryFn: () => request<T>('GET', path!), enabled: path !== null, ...options })
}

export function useInvalidate() {
  const client = useQueryClient()
  return (...prefixes: string[]) =>
    client.invalidateQueries({ predicate: (q) => prefixes.some((p) => String(q.queryKey[0]).startsWith(p)) })
}

interface Call {
  method?: 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  path: string
  body?: unknown
}
export function useSave<T = unknown>(invalidates: string[], onDone?: (data: T) => void) {
  const invalidate = useInvalidate()
  return useMutation<T, ApiError, Call>({
    mutationFn: ({ method = 'POST', path, body }) => request<T>(method, path, body),
    onSuccess: (data) => {
      void invalidate(...invalidates)
      onDone?.(data)
    },
  })
}

export const query = (params: Record<string, string | number | null | undefined>) => {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}
