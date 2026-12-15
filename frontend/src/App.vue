<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import {
  ArrowRight,
  ArrowUp,
  BadgeCheck,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  CircleHelp,
  FileText,
  FolderOpen,
  LockKeyhole,
  LogIn,
  LogOut,
  Menu,
  MessageCircle,
  Paperclip,
  Plus,
  ShieldCheck,
  Sparkles,
  Users,
  Upload,
  X,
} from '@lucide/vue'
import {
  deleteDocument,
  getConversationHistory,
  listConversations,
  listDocuments,
  sendChatMessage,
  uploadDocument,
  type ConversationSummary,
} from './api'
import {
  getAccessToken,
  getAuthenticatedUsername,
  hasRealmRole,
  initializeAuth,
  login,
  logout,
} from './auth'
import UserManagement from './components/UserManagement.vue'

type ViewName = 'chat' | 'knowledge' | 'users'
type Message = {
  id: string
  role: 'user' | 'assistant'
  text: string
  failed?: boolean
}
type DocumentItem = {
  id: string
  backendId?: string
  name: string
  size: number
  file?: File
  uploadedAt: Date
  status: 'uploading' | 'ready' | 'error'
  detail?: string
  pages?: number
  chunks?: number
}

const activeView = ref<ViewName>('chat')
const isAdmin = ref(false)
const messages = ref<Message[]>([])
const conversations = ref<ConversationSummary[]>([])
const documents = ref<DocumentItem[]>([])
const draft = ref('')
const threadId = ref<string>(crypto.randomUUID())
const isSending = ref(false)
const authState = ref<'loading' | 'ready' | 'error'>('loading')
const username = ref<string | null>(null)
const authError = ref('')
const historyError = ref('')
const historyLoading = ref(false)
const openingConversationId = ref<string | null>(null)
const uploadInput = ref<HTMLInputElement | null>(null)
const messageList = ref<HTMLElement | null>(null)
const composer = ref<HTMLTextAreaElement | null>(null)
const isDragging = ref(false)
const mobileMenuOpen = ref(false)
const documentPollingTimers = new Map<string, number>()

const isAuthenticated = computed(() => Boolean(username.value))
const activeViewLabel = computed(() => ({
  chat: 'Assistant',
  knowledge: 'Knowledge base',
  users: 'User management',
})[activeView.value])
const readyDocuments = computed(
  () => documents.value.filter((document) => document.status === 'ready').length,
)

const suggestions = [
  {
    icon: BookOpen,
    title: 'Summarize a document',
    prompt: 'Can you summarize the key points in the documents I uploaded?',
  },
  {
    icon: ShieldCheck,
    title: 'Find a requirement',
    prompt: 'What steps or requirements are described in my uploaded documents?',
  },
  {
    icon: CircleHelp,
    title: 'Ask a question',
    prompt: 'How can I get the most accurate answer from this assistant?',
  },
]

onMounted(async () => {
  try {
    await initializeAuth()
    username.value = getAuthenticatedUsername()
    isAdmin.value = hasRealmRole('openrag-admin')
    authState.value = 'ready'
    if (isAuthenticated.value) {
      await refreshConversationList()
      await refreshDocumentList()
    }
  } catch {
    authState.value = 'error'
    authError.value = 'Could not connect to sign-in. Check your Keycloak settings and try again.'
  }
})

watch(
  () => messages.value.length,
  async () => {
    await nextTick()
    if (messageList.value) {
      messageList.value.scrollTop = messageList.value.scrollHeight
    }
  },
)

async function refreshConversationList() {
  if (!isAuthenticated.value) return

  historyLoading.value = true
  historyError.value = ''
  try {
    const token = await getAccessToken()
    conversations.value = await listConversations(token)
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : 'Could not load saved conversations.'
  } finally {
    historyLoading.value = false
  }
}

async function refreshDocumentList() {
  if (!isAuthenticated.value) return

  try {
    const token = await getAccessToken()
    const records = await listDocuments(token)
    documents.value = records.map((record) => ({
      id: record.document_id,
      backendId: record.document_id,
      name: record.filename,
      size: record.file_size,
      uploadedAt: new Date(record.uploaded_at),
      status: record.status === 'INDEXED'
        ? 'ready'
        : record.status === 'UPLOADED' || record.status === 'PROCESSING'
          ? 'uploading'
          : 'error',
      detail: record.status === 'INDEXED'
        ? `${record.total_pages} ${record.total_pages === 1 ? 'page' : 'pages'} · Searchable`
        : record.status === 'UPLOADED'
          ? 'Queued for indexing'
          : record.status === 'PROCESSING'
            ? 'Processing document'
            : record.status,
    }))
  } catch (error) {
    if (error instanceof Error) historyError.value = error.message
  }
}

async function pollDocumentStatus(documentId: string) {
  if (documentPollingTimers.has(documentId)) return

  const startedAt = Date.now()
  const poll = async () => {
    try {
      const token = await getAccessToken()
      const records = await listDocuments(token)
      const record = records.find((item) => item.document_id === documentId)
      if (!record) {
        updateDocument(documentId, {
          status: 'error',
          detail: 'Document is no longer available.',
        })
        documentPollingTimers.delete(documentId)
        return
      }

      if (record.status === 'INDEXED') {
        updateDocument(documentId, {
          status: 'ready',
          pages: record.total_pages,
          detail: `${record.total_pages} ${record.total_pages === 1 ? 'page' : 'pages'} · Searchable`,
        })
        documentPollingTimers.delete(documentId)
        return
      }

      if (record.status === 'FAILED' || record.status === 'QUEUE_FAILED') {
        updateDocument(documentId, {
          status: 'error',
          detail: record.status === 'QUEUE_FAILED'
            ? 'Document stored but indexing could not be queued.'
            : 'Document indexing failed. Please retry.',
        })
        documentPollingTimers.delete(documentId)
        return
      }

      if (Date.now() - startedAt >= 120_000) {
        updateDocument(documentId, {
          status: 'error',
          detail: 'Indexing is taking longer than expected. Please retry.',
        })
        documentPollingTimers.delete(documentId)
        return
      }

      const timerId = window.setTimeout(() => {
        documentPollingTimers.delete(documentId)
        void pollDocumentStatus(documentId)
      }, 2000)
      documentPollingTimers.set(documentId, timerId)
    } catch (error) {
      updateDocument(documentId, {
        status: 'error',
        detail: error instanceof Error ? error.message : 'Could not check indexing status.',
      })
      documentPollingTimers.delete(documentId)
    }
  }

  await poll()
}

function startNewConversation() {
  if (isSending.value || openingConversationId.value) return
  messages.value = []
  threadId.value = crypto.randomUUID()
  activeView.value = 'chat'
  mobileMenuOpen.value = false
  nextTick(() => composer.value?.focus())
}

async function openConversation(conversationId: string) {
  if (isSending.value || openingConversationId.value) return

  openingConversationId.value = conversationId
  historyError.value = ''
  try {
    const token = await getAccessToken()
    const conversation = await getConversationHistory(conversationId, token)
    threadId.value = conversation.thread_id
    messages.value = conversation.messages.map((message) => ({
      id: crypto.randomUUID(),
      role: message.role,
      text: message.content,
    }))
    activeView.value = 'chat'
    mobileMenuOpen.value = false
    await nextTick()
    composer.value?.focus()
  } catch (error) {
    historyError.value =
      error instanceof Error ? error.message : 'Could not open this conversation.'
  } finally {
    openingConversationId.value = null
  }
}

async function submitMessage(text = draft.value) {
  const query = text.trim()
  if (!query || isSending.value || !isAuthenticated.value) return

  messages.value.push({ id: crypto.randomUUID(), role: 'user', text: query })
  const activeThreadId = threadId.value
  draft.value = ''
  isSending.value = true
  await nextTick()
  if (composer.value) composer.value.style.height = 'auto'

  try {
    const token = await getAccessToken()
    const response = await sendChatMessage(query, activeThreadId, token)
    messages.value.push({
      id: crypto.randomUUID(),
      role: 'assistant',
      text: response.message,
    })
  } catch (error) {
    messages.value.push({
      id: crypto.randomUUID(),
      role: 'assistant',
      text: error instanceof Error ? error.message : 'Something went wrong. Please try again.',
      failed: true,
    })
  } finally {
    isSending.value = false
    await refreshConversationList()
    await nextTick()
    composer.value?.focus()
  }
}

function handleComposerInput() {
  if (!composer.value) return
  composer.value.style.height = 'auto'
  composer.value.style.height = `${Math.min(composer.value.scrollHeight, 160)}px`
}

function openFilePicker() {
  if (!isAuthenticated.value) {
    void signIn()
    return
  }
  uploadInput.value?.click()
}

function handleFileSelection(event: Event) {
  const target = event.target as HTMLInputElement
  if (target.files) void uploadFiles(Array.from(target.files))
  target.value = ''
}

function handleDrop(event: DragEvent) {
  isDragging.value = false
  if (!isAuthenticated.value) {
    void signIn()
    return
  }
  if (event.dataTransfer?.files.length) {
    void uploadFiles(Array.from(event.dataTransfer.files))
  }
}

async function uploadFiles(files: File[]) {
  if (!isAuthenticated.value) {
    void signIn()
    return
  }

  let accessToken: string
  try {
    accessToken = await getAccessToken()
  } catch (error) {
    const detail =
      error instanceof Error ? error.message : 'Your session has expired. Sign in again.'
    authError.value = detail
    authState.value = 'error'

    for (const file of files) {
      documents.value.unshift({
        id: crypto.randomUUID(),
        name: file.name,
        size: file.size,
        file,
        uploadedAt: new Date(),
        status: 'error',
        detail,
      })
    }

    void signIn()
    return
  }

  const allowedExtensions = ['.pdf']
  for (const file of files) {
    const extension = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    const document: DocumentItem = {
      id: crypto.randomUUID(),
      name: file.name,
      size: file.size,
      file,
      uploadedAt: new Date(),
      status: 'uploading',
    }
    documents.value.unshift(document)

    if (!allowedExtensions.includes(extension)) {
      updateDocument(document.id, {
        status: 'error',
        detail: 'Unsupported file type. Choose a PDF file.',
      })
      continue
    }

    let timeoutId: number | undefined
    try {
      const uploadTimeout = new Promise<never>((_, reject) => {
        timeoutId = window.setTimeout(
          () => reject(new Error('Upload timed out. Please retry.')),
          30_000,
        )
      })
      const result = await Promise.race([
        uploadDocument(file, accessToken),
        uploadTimeout,
      ])
      updateDocument(document.id, {
        status: 'uploading',
        pages: result.total_pages,
        backendId: result.document_id,
        detail: `${result.total_pages} ${result.total_pages === 1 ? 'page' : 'pages'} · ${result.status === 'UPLOADED' ? 'Uploaded and queued for indexing' : result.message}`,
      })
      void pollDocumentStatus(result.document_id)
    } catch (error) {
      updateDocument(document.id, {
        status: 'error',
        detail:
          error instanceof Error ? error.message : 'Upload failed. Please try again.',
      })
    } finally {
      if (timeoutId !== undefined) window.clearTimeout(timeoutId)
    }
  }
}

function updateDocument(documentId: string, patch: Partial<DocumentItem>) {
  const document = documents.value.find(
    (item) => item.id === documentId || item.backendId === documentId,
  )
  if (document) Object.assign(document, patch)
}

function retryDocument(document: DocumentItem) {
  if (!document.file) {
    document.detail = 'This file is no longer available. Choose it again.'
    return
  }
  const file = document.file
  void removeDocument(document.id)
  void uploadFiles([file])
}

async function removeDocument(documentId: string) {
  const document = documents.value.find((item) => item.id === documentId)
  if (document?.backendId) {
    try {
      const token = await getAccessToken()
      await deleteDocument(document.backendId, token)
    } catch (error) {
      historyError.value =
        error instanceof Error ? error.message : 'Could not remove this document.'
      return
    }
  }
  documents.value = documents.value.filter((document) => document.id !== documentId)
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatTime(date: Date): string {
  return new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(date)
}

async function signIn() {
  try {
    await login()
  } catch (error) {
    authError.value = error instanceof Error ? error.message : 'Could not start sign-in.'
    authState.value = 'error'
  }
}

async function signOut() {
  await logout()
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar" :class="{ 'sidebar-open': mobileMenuOpen }">
      <a class="brand" href="#" aria-label="OpenRAG home" @click.prevent="activeView = 'chat'">
        <img class="brand-mark" src="/openrag-icon.svg" alt="" />
        <span class="brand-name">openrag<span class="brand-period">.</span></span>
      </a>

      <div class="workspace-label">WORKSPACE</div>
      <nav class="primary-nav" aria-label="Main navigation">
        <button
          class="nav-link"
          :class="{ 'nav-link-active': activeView === 'chat' }"
          @click="activeView = 'chat'; mobileMenuOpen = false"
        >
          <MessageCircle :size="18" :stroke-width="1.8" />
          <span>Assistant</span>
          <span v-if="activeView === 'chat'" class="active-dot"></span>
        </button>
        <button
          class="nav-link"
          :class="{ 'nav-link-active': activeView === 'knowledge' }"
          @click="activeView = 'knowledge'; mobileMenuOpen = false"
        >
          <BookOpen :size="18" :stroke-width="1.8" />
          <span>Knowledge base</span>
          <span v-if="readyDocuments" class="nav-count">{{ readyDocuments }}</span>
        </button>
        <button
          v-if="isAdmin"
          class="nav-link"
          :class="{ 'nav-link-active': activeView === 'users' }"
          @click="activeView = 'users'; mobileMenuOpen = false"
        >
          <Users :size="18" :stroke-width="1.8" />
          <span>User management</span>
          <span v-if="activeView === 'users'" class="active-dot"></span>
        </button>
      </nav>

      <div class="sidebar-divider"></div>
      <div class="sidebar-section-heading">
        <span>CONVERSATIONS</span>
        <button
          class="icon-button sidebar-add"
          aria-label="Start a new chat"
          :disabled="isSending || Boolean(openingConversationId)"
          @click="startNewConversation"
        >
          <Plus :size="16" />
        </button>
      </div>
      <button
        class="conversation-link"
        :disabled="isSending || Boolean(openingConversationId)"
        @click="startNewConversation"
      >
        <MessageCircle :size="16" />
        <span>New conversation</span>
      </button>
      <div class="conversation-history">
        <button
          v-for="conversation in conversations"
          :key="conversation.thread_id"
          class="conversation-link conversation-link-history"
          :class="{
            'conversation-link-current':
              threadId === conversation.thread_id && messages.length > 0,
          }"
          :title="conversation.title"
          :disabled="isSending || Boolean(openingConversationId)"
          @click="openConversation(conversation.thread_id)"
        >
          <MessageCircle :size="15" />
          <span>{{ conversation.title }}</span>
        </button>
      </div>
      <p v-if="historyLoading" class="conversation-history-status" aria-live="polite">
        Loading conversations…
      </p>
      <p v-else-if="historyError" class="conversation-history-status conversation-history-error" role="alert">
        {{ historyError }}
      </p>
      <p v-else-if="isAuthenticated && conversations.length === 0" class="conversation-history-status">
        No saved conversations yet
      </p>

      <div class="sidebar-spacer"></div>
      <div class="sidebar-security">
        <span class="security-icon"><ShieldCheck :size="17" /></span>
        <div>
          <strong>Private by design</strong>
          <span>Your conversations stay yours</span>
        </div>
        <BadgeCheck :size="15" class="verified-icon" />
      </div>
      <div class="sidebar-footer">
        <span class="avatar">{{ username?.slice(0, 1).toUpperCase() || 'G' }}</span>
        <div class="profile-copy">
          <strong>{{ username || 'Guest workspace' }}</strong>
          <span>{{ isAuthenticated ? 'Authenticated' : 'Sign in to chat' }}</span>
        </div>
        <button
          v-if="isAuthenticated"
          class="icon-button profile-action"
          aria-label="Sign out"
          title="Sign out"
          @click="signOut"
        >
          <LogOut :size="16" />
        </button>
        <button
          v-else-if="authState !== 'loading'"
          class="icon-button profile-action"
          aria-label="Sign in"
          title="Sign in"
          @click="signIn"
        >
          <LogIn :size="16" />
        </button>
      </div>
    </aside>

    <main class="main-shell">
      <header class="topbar">
        <div class="topbar-left">
          <button
            class="icon-button mobile-menu-button"
            aria-label="Open navigation"
            @click="mobileMenuOpen = !mobileMenuOpen"
          >
            <Menu :size="20" />
          </button>
          <div class="breadcrumb">
            <span>Workspace</span><ArrowRight :size="13" />
            <strong>{{ activeViewLabel }}</strong>
          </div>
        </div>
        <div class="topbar-right">
          <span class="connection-status">
            <span class="connection-dot" :class="{ 'connection-dot-muted': authState !== 'ready' }"></span>
            {{ authState === 'loading' ? 'Connecting' : authState === 'error' ? 'Connection issue' : isAuthenticated ? 'Authenticated' : 'Sign-in ready' }}
          </span>
          <button v-if="!isAuthenticated && authState !== 'loading'" class="topbar-signin" @click="signIn">
            <LogIn :size="15" /> Sign in
          </button>
          <button v-else-if="isAuthenticated" class="topbar-user" @click="signOut" title="Sign out">
            <span class="avatar avatar-small">{{ username?.slice(0, 1).toUpperCase() }}</span>
            <span>{{ username }}</span>
            <ChevronDown :size="14" />
          </button>
        </div>
      </header>

      <section v-if="activeView === 'chat'" class="chat-layout">
        <div
          class="chat-main"
          :class="{ 'chat-main-dragging': isDragging }"
          @dragover.prevent="isDragging = true"
          @dragleave.prevent="isDragging = false"
          @drop.prevent="handleDrop"
        >
          <div v-if="messages.length === 0" class="welcome-state">
            <img class="welcome-icon" src="/openrag-icon.svg" alt="OpenRAG" />
            <p class="eyebrow">YOUR KNOWLEDGE, IN CONVERSATION</p>
            <h1>Good questions<br /><span>make clearer answers.</span></h1>
            <p class="welcome-copy">
              Ask questions about your uploaded documents and get answers grounded in your knowledge base.
            </p>

            <div class="suggestion-grid">
              <button
                v-for="suggestion in suggestions"
                :key="suggestion.title"
                class="suggestion-card"
                :disabled="!isAuthenticated"
                @click="submitMessage(suggestion.prompt)"
              >
                <component :is="suggestion.icon" :size="18" :stroke-width="1.8" />
                <span>{{ suggestion.title }}</span>
                <ArrowUp :size="15" class="suggestion-arrow" />
              </button>
            </div>

            <div v-if="authState === 'error'" class="auth-notice auth-notice-error">
              <CircleHelp :size="17" />
              <span>{{ authError }}</span>
              <button class="auth-retry" @click="signIn"><LogIn :size="14" /> Sign in</button>
            </div>
            <button v-else-if="authState === 'ready' && !isAuthenticated" class="welcome-signin" @click="signIn">
              <LockKeyhole :size="16" /> Sign in securely to start a conversation
              <ArrowRight :size="15" />
            </button>
            <div v-else-if="authState === 'loading'" class="auth-loading">
              <span class="spinner"></span> Preparing your secure workspace…
            </div>
          </div>

          <div v-else ref="messageList" class="message-list" aria-live="polite">
            <div class="conversation-heading">
              <div>
                <span class="eyebrow">DOCUMENT ASSISTANT</span>
                <h1>Your conversation</h1>
              </div>
              <button class="new-chat-button" @click="startNewConversation">
                <Plus :size="15" /> New chat
              </button>
            </div>
            <article
              v-for="message in messages"
              :key="message.id"
              class="message-row"
              :class="[`message-${message.role}`, { 'message-failed': message.failed }]"
            >
              <div class="message-avatar" :class="{ 'assistant-avatar': message.role === 'assistant' }">
                <span v-if="message.role === 'user'">{{ username?.slice(0, 1).toUpperCase() || 'Y' }}</span>
                <img v-else class="mini-brand-mark" src="/openrag-icon.svg" alt="" />
              </div>
              <div class="message-body">
                <div class="message-meta">
                  <strong>{{ message.role === 'user' ? 'You' : 'OpenRAG assistant' }}</strong>
                  <span>{{ message.failed ? 'Unable to respond' : '' }}</span>
                </div>
                <p>{{ message.text }}</p>
              </div>
            </article>
            <article v-if="isSending" class="message-row message-assistant">
              <div class="message-avatar assistant-avatar"><img class="mini-brand-mark" src="/openrag-icon.svg" alt="" /></div>
              <div class="message-body">
                <div class="message-meta"><strong>OpenRAG assistant</strong></div>
                <div class="typing-indicator" aria-label="Assistant is responding"><i></i><i></i><i></i></div>
              </div>
            </article>
          </div>

          <div class="composer-wrap">
            <div v-if="isDragging" class="drop-overlay">
              <Upload :size="23" />
              <strong>Drop documents to add them</strong>
              <span>PDF</span>
            </div>
            <div v-if="!isAuthenticated && messages.length > 0" class="composer-signin">
              <LockKeyhole :size="15" /> Sign in to continue this conversation.
              <button @click="signIn">Sign in <ArrowRight :size="13" /></button>
            </div>
            <div class="composer">
              <button class="composer-attach" aria-label="Attach a document" title="Upload a document" @click="openFilePicker">
                <Paperclip :size="18" />
              </button>
              <textarea
                ref="composer"
                v-model="draft"
                rows="1"
                aria-label="Message"
                placeholder="Ask a question about your documents…"
                :disabled="!isAuthenticated || isSending"
                @input="handleComposerInput"
                @keydown.enter.exact.prevent="submitMessage()"
              ></textarea>
              <button
                class="send-button"
                :disabled="!draft.trim() || !isAuthenticated || isSending"
                aria-label="Send message"
                @click="submitMessage()"
              >
                <ArrowUp :size="18" />
              </button>
            </div>
            <p class="composer-hint">
              <LockKeyhole :size="12" /> AI can make mistakes. Please verify important information.
              <span>Enter to send · Shift + Enter for a new line</span>
            </p>
            <input
              ref="uploadInput"
              class="visually-hidden"
              type="file"
              accept=".pdf,application/pdf"
              multiple
              @change="handleFileSelection"
            />
          </div>
        </div>

        <aside class="context-panel">
          <div class="panel-heading">
            <div>
              <span class="panel-kicker">YOUR SOURCES</span>
              <h2>Knowledge base</h2>
            </div>
            <button class="icon-button panel-expand" aria-label="Open knowledge base" @click="activeView = 'knowledge'">
              <ArrowRight :size="17" />
            </button>
          </div>
          <p class="panel-description">Answers are grounded in the documents you add to your workspace.</p>

          <button class="upload-dropzone" @click="openFilePicker">
            <span class="upload-icon"><Upload :size="18" /></span>
            <strong>Add your documents</strong>
            <span>PDF</span>
            <span class="upload-button-label"><Plus :size="14" /> Browse files</span>
          </button>

          <div class="source-list-heading">
            <span>RECENT DOCUMENTS</span>
            <span>{{ readyDocuments }}</span>
          </div>
          <div v-if="documents.length" class="source-list">
            <article v-for="document in documents.slice(0, 4)" :key="document.id" class="source-item">
              <span class="file-icon"><FileText :size="17" /></span>
              <div class="source-copy">
                <strong :title="document.name">{{ document.name }}</strong>
                <span v-if="document.status === 'uploading'">Adding document…</span>
                <span v-else-if="document.status === 'error'" class="source-error">{{ document.detail }}</span>
                <span v-else>{{ document.detail }}</span>
              </div>
              <span v-if="document.status === 'ready'" class="source-actions">
                <button type="button" aria-label="Remove document" title="Remove" @click.stop="removeDocument(document.id)">
                  <X :size="13" />
                </button>
              </span>
              <span v-else-if="document.status === 'uploading'" class="source-spinner"></span>
              <span v-else class="source-actions">
                <button type="button" aria-label="Retry failed upload" title="Retry" @click.stop="retryDocument(document)">Retry</button>
                <button type="button" aria-label="Remove failed document" title="Remove" @click.stop="removeDocument(document.id)">
                  <X :size="13" />
                </button>
              </span>
            </article>
          </div>
          <div v-else class="empty-sources">
            <FolderOpen :size="20" />
            <span>No documents yet</span>
            <small>Add a source to get started</small>
          </div>

          <button class="view-all-link" @click="activeView = 'knowledge'">
            View all documents <ArrowRight :size="14" />
          </button>

          <div class="source-tip">
            <span class="tip-icon"><Sparkles :size="15" /></span>
            <p><strong>A helpful tip</strong> Upload clear, searchable documents for answers with more context.</p>
          </div>
          <div class="panel-trust"><ShieldCheck :size="14" /> Protected with secure sign-in</div>
        </aside>
      </section>

      <section v-else-if="activeView === 'knowledge'" class="knowledge-page">
        <div class="knowledge-content">
          <div class="knowledge-title-row">
            <div>
              <span class="eyebrow">YOUR REFERENCE LIBRARY</span>
              <h1>Knowledge base</h1>
              <p>Documents added here help ground your assistant's answers in your knowledge base.</p>
            </div>
            <button class="primary-action" @click="openFilePicker">
              <Plus :size="17" /> Add documents
            </button>
          </div>

          <div
            class="large-upload-zone"
            @dragover.prevent="isDragging = true"
            @dragleave.prevent="isDragging = false"
            @drop.prevent="handleDrop"
            @click="openFilePicker"
          >
            <span class="large-upload-icon"><Upload :size="22" /></span>
            <strong>Drop your documents here</strong>
            <span>or <button @click.stop="openFilePicker">browse files</button> from your computer</span>
            <small>Supported format: PDF</small>
          </div>

          <div class="documents-table-heading">
            <div>
              <h2>Your documents</h2>
              <span>{{ documents.length }} {{ documents.length === 1 ? 'document' : 'documents' }} in this session</span>
            </div>
            <span class="document-session-note"><LockKeyhole :size="13" /> Private to this workspace</span>
          </div>

          <div v-if="documents.length" class="documents-list">
            <article v-for="document in documents" :key="document.id" class="document-card">
              <span class="file-icon file-icon-large"><FileText :size="19" /></span>
              <div class="document-main">
                <strong>{{ document.name }}</strong>
                <span>{{ formatBytes(document.size) }} · Added {{ formatTime(document.uploadedAt) }}</span>
                <span v-if="document.detail" class="document-detail" :class="{ 'source-error': document.status === 'error' }">
                  {{ document.detail }}
                </span>
              </div>
              <span v-if="document.status === 'ready'" class="document-actions">
                <span class="document-status status-ready"><CheckCircle2 :size="15" /> Searchable</span>
                <button type="button" class="document-remove" aria-label="Remove document" @click="removeDocument(document.id)">
                  <X :size="14" /> Remove
                </button>
              </span>
              <span v-else-if="document.status === 'uploading'" class="document-status status-uploading"><span class="source-spinner"></span> Processing</span>
              <span v-else class="document-actions">
                <button type="button" class="document-retry" @click="retryDocument(document)">Retry</button>
                <button type="button" class="document-remove" aria-label="Remove failed document" @click="removeDocument(document.id)">
                  <X :size="14" /> Remove
                </button>
              </span>
            </article>
          </div>
          <div v-else class="documents-empty">
            <span class="empty-folder-icon"><FolderOpen :size="23" /></span>
            <strong>Your library is ready for its first document</strong>
            <span>Upload a handbook, guide or other supported document to give the assistant more context.</span>
            <button class="secondary-action" @click="openFilePicker"><Upload :size="15" /> Choose a document</button>
          </div>

          <div class="knowledge-footnote">
            <ShieldCheck :size="15" />
            <span>Only PDF files are supported. Uploads are processed by your OpenRAG service.</span>
          </div>
        </div>
      </section>
      <UserManagement v-else-if="activeView === 'users' && isAdmin" />
    </main>
  </div>
</template>
