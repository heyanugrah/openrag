const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000')
  .replace(/\/+$/, '')

export interface ChatResponse {
  message: string
  authenticated_user?: string | null
}

export interface UploadResponse {
  message: string
  pages_loaded: number
  chunks_stored: number
}

export interface ConversationSummary {
  thread_id: string
  title: string
  created_at: string
  updated_at: string
}

export interface ConversationMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ConversationHistory extends ConversationSummary {
  messages: ConversationMessage[]
}

export interface ManagedUser {
  id: string
  username: string
  email: string | null
  first_name: string | null
  last_name: string | null
  enabled: boolean
}

export interface CreateUserPayload {
  username: string
  email: string
  first_name: string
  last_name: string
  temporary_password: string
}

export interface UpdateUserPayload {
  email?: string
  first_name?: string
  last_name?: string
  enabled?: boolean
}

async function getErrorMessage(response: Response): Promise<string> {
  let detail = `Request failed (${response.status}).`
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const { detail: responseDetail } = body
      if (typeof responseDetail === 'string') detail = responseDetail
      else if (Array.isArray(responseDetail)) {
        detail = responseDetail
          .map((item) =>
            typeof item === 'object' && item !== null && 'msg' in item
              ? String(item.msg)
              : String(item),
          )
          .join(', ')
      }
    }
  } catch {
    if (response.status === 429) {
      return 'You have reached the request limit. Please wait a minute and try again.'
    }
  }

  if (response.status === 429) {
    return 'You have reached the request limit. Please wait a minute and try again.'
  }
  if (response.status === 401) {
    return 'Your session has expired. Sign in again to continue.'
  }
  return detail
}

export async function sendChatMessage(
  query: string,
  threadId: string,
  accessToken: string,
): Promise<ChatResponse> {
  const response = await fetch(`${apiBaseUrl}/RAG/chat`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ query, thread_id: threadId }),
  })

  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as ChatResponse
}

export async function listConversations(accessToken: string): Promise<ConversationSummary[]> {
  const response = await fetch(`${apiBaseUrl}/RAG/conversations`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  })

  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as ConversationSummary[]
}

export async function getConversationHistory(
  threadId: string,
  accessToken: string,
): Promise<ConversationHistory> {
  const response = await fetch(
    `${apiBaseUrl}/RAG/conversations/${encodeURIComponent(threadId)}`,
    { headers: { Authorization: `Bearer ${accessToken}` } },
  )

  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as ConversationHistory
}

export async function listManagedUsers(
  accessToken: string,
  search = '',
): Promise<ManagedUser[]> {
  const query = new URLSearchParams({ first: '0', limit: '100' })
  if (search.trim()) query.set('search', search.trim())

  const response = await fetch(`${apiBaseUrl}/admin/users?${query}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  })
  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as ManagedUser[]
}

export async function createManagedUser(
  payload: CreateUserPayload,
  accessToken: string,
): Promise<ManagedUser> {
  const response = await fetch(`${apiBaseUrl}/admin/users`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as ManagedUser
}

export async function updateManagedUser(
  userId: string,
  payload: UpdateUserPayload,
  accessToken: string,
): Promise<ManagedUser> {
  const response = await fetch(`${apiBaseUrl}/admin/users/${encodeURIComponent(userId)}`, {
    method: 'PATCH',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as ManagedUser
}

export async function resetManagedUserPassword(
  userId: string,
  password: string,
  temporary: boolean,
  accessToken: string,
): Promise<void> {
  const response = await fetch(
    `${apiBaseUrl}/admin/users/${encodeURIComponent(userId)}/password`,
    {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ password, temporary }),
    },
  )
  if (!response.ok) throw new Error(await getErrorMessage(response))
}

export async function deleteManagedUser(userId: string, accessToken: string): Promise<void> {
  const response = await fetch(`${apiBaseUrl}/admin/users/${encodeURIComponent(userId)}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${accessToken}` },
  })
  if (!response.ok) throw new Error(await getErrorMessage(response))
}

export async function uploadDocument(file: File): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(`${apiBaseUrl}/RAG/upload`, {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) throw new Error(await getErrorMessage(response))
  return (await response.json()) as UploadResponse
}
