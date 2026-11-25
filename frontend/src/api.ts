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
