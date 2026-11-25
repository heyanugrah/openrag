<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  createManagedUser,
  deleteManagedUser,
  listManagedUsers,
  resetManagedUserPassword,
  updateManagedUser,
  type ManagedUser,
} from '../api'
import { getAccessToken } from '../auth'

type DialogMode = 'create' | 'edit' | 'password' | null

const users = ref<ManagedUser[]>([])
const search = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const success = ref('')
const dialogMode = ref<DialogMode>(null)
const selectedUser = ref<ManagedUser | null>(null)
const form = reactive({
  username: '',
  email: '',
  first_name: '',
  last_name: '',
  temporary_password: '',
  enabled: true,
  temporary: true,
})

const enabledCount = computed(() => users.value.filter((user) => user.enabled).length)

onMounted(loadUsers)

function showError(value: unknown) {
  error.value = value instanceof Error ? value.message : 'The user request failed.'
}

async function loadUsers() {
  loading.value = true
  error.value = ''
  try {
    const token = await getAccessToken()
    users.value = await listManagedUsers(token, search.value)
  } catch (value) {
    showError(value)
  } finally {
    loading.value = false
  }
}

function resetForm() {
  form.username = ''
  form.email = ''
  form.first_name = ''
  form.last_name = ''
  form.temporary_password = ''
  form.enabled = true
  form.temporary = true
}

function openCreateDialog() {
  selectedUser.value = null
  resetForm()
  dialogMode.value = 'create'
}

function openEditDialog(user: ManagedUser) {
  selectedUser.value = user
  form.email = user.email || ''
  form.first_name = user.first_name || ''
  form.last_name = user.last_name || ''
  form.enabled = user.enabled
  dialogMode.value = 'edit'
}

function openPasswordDialog(user: ManagedUser) {
  selectedUser.value = user
  form.temporary_password = ''
  form.temporary = true
  dialogMode.value = 'password'
}

function closeDialog() {
  if (saving.value) return
  dialogMode.value = null
  selectedUser.value = null
}

async function saveUser() {
  saving.value = true
  error.value = ''
  success.value = ''
  try {
    const token = await getAccessToken()
    if (dialogMode.value === 'create') {
      await createManagedUser(
        {
          username: form.username.trim(),
          email: form.email.trim(),
          first_name: form.first_name.trim(),
          last_name: form.last_name.trim(),
          temporary_password: form.temporary_password,
        },
        token,
      )
      success.value = 'User created. They will be asked to change the temporary password.'
    } else if (dialogMode.value === 'edit' && selectedUser.value) {
      await updateManagedUser(
        selectedUser.value.id,
        {
          email: form.email.trim(),
          first_name: form.first_name.trim(),
          last_name: form.last_name.trim(),
          enabled: form.enabled,
        },
        token,
      )
      success.value = 'User details updated.'
    }
    dialogMode.value = null
    selectedUser.value = null
    await loadUsers()
  } catch (value) {
    showError(value)
  } finally {
    saving.value = false
  }
}

async function savePassword() {
  if (!selectedUser.value) return
  saving.value = true
  error.value = ''
  success.value = ''
  try {
    const token = await getAccessToken()
    await resetManagedUserPassword(
      selectedUser.value.id,
      form.temporary_password,
      form.temporary,
      token,
    )
    success.value = form.temporary
      ? `Password reset. ${selectedUser.value.username} must change it at next sign-in.`
      : `Password reset for ${selectedUser.value.username}.`
    dialogMode.value = null
    selectedUser.value = null
  } catch (value) {
    showError(value)
  } finally {
    saving.value = false
  }
}

async function toggleEnabled(user: ManagedUser) {
  if (user.enabled && !window.confirm(`Disable ${user.username}'s account?`)) return

  saving.value = true
  error.value = ''
  success.value = ''
  try {
    const token = await getAccessToken()
    await updateManagedUser(user.id, { enabled: !user.enabled }, token)
    success.value = user.enabled ? 'User disabled.' : 'User enabled.'
    await loadUsers()
  } catch (value) {
    showError(value)
  } finally {
    saving.value = false
  }
}

async function permanentlyDelete(user: ManagedUser) {
  if (!window.confirm(`Permanently delete ${user.username}? This cannot be undone.`)) return

  saving.value = true
  error.value = ''
  success.value = ''
  try {
    const token = await getAccessToken()
    await deleteManagedUser(user.id, token)
    success.value = `User ${user.username} deleted.`
    await loadUsers()
  } catch (value) {
    showError(value)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="admin-page">
    <div class="admin-page-header">
      <div>
        <span class="eyebrow">ADMINISTRATION</span>
        <h1>Users</h1>
        <p>Manage accounts in this Keycloak realm.</p>
      </div>
      <button class="primary-action" :disabled="saving" @click="openCreateDialog">
        <span aria-hidden="true">+</span> Add user
      </button>
    </div>

    <div class="admin-summary">
      <div>
        <span>Total listed</span>
        <strong>{{ users.length }}</strong>
      </div>
      <div>
        <span>Enabled</span>
        <strong>{{ enabledCount }}</strong>
      </div>
    </div>

    <p v-if="error" class="admin-feedback admin-feedback-error" role="alert">{{ error }}</p>
    <p v-if="success" class="admin-feedback admin-feedback-success" role="status">{{ success }}</p>

    <div class="admin-toolbar">
      <form class="admin-search" @submit.prevent="loadUsers">
        <label class="visually-hidden" for="user-search">Search users</label>
        <input id="user-search" v-model="search" placeholder="Search username, name, or email" />
        <button class="secondary-action" :disabled="loading">Search</button>
      </form>
      <button class="secondary-action" :disabled="loading" @click="loadUsers">
        {{ loading ? 'Loading…' : 'Refresh' }}
      </button>
    </div>

    <div class="admin-user-table-wrap">
      <table class="admin-user-table">
        <thead>
          <tr>
            <th>User</th>
            <th>Email</th>
            <th>Status</th>
            <th><span class="visually-hidden">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="user in users" :key="user.id">
            <td>
              <strong>{{ user.first_name || user.last_name ? `${user.first_name || ''} ${user.last_name || ''}`.trim() : user.username }}</strong>
              <span class="admin-user-username">{{ user.username }}</span>
            </td>
            <td>{{ user.email || '—' }}</td>
            <td>
              <span class="admin-user-status" :class="{ 'admin-user-status-disabled': !user.enabled }">
                {{ user.enabled ? 'Enabled' : 'Disabled' }}
              </span>
            </td>
            <td class="admin-user-actions">
              <button class="admin-action-button" :disabled="saving" @click="openEditDialog(user)">Edit</button>
              <button class="admin-action-button" :disabled="saving" @click="openPasswordDialog(user)">Reset password</button>
              <button class="admin-action-button" :disabled="saving" @click="toggleEnabled(user)">
                {{ user.enabled ? 'Disable' : 'Enable' }}
              </button>
              <button class="admin-action-button admin-action-danger" :disabled="saving" @click="permanentlyDelete(user)">
                Delete
              </button>
            </td>
          </tr>
          <tr v-if="!loading && users.length === 0">
            <td colspan="4" class="admin-empty">No users found.</td>
          </tr>
          <tr v-if="loading && users.length === 0">
            <td colspan="4" class="admin-empty">Loading users…</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="dialogMode" class="admin-dialog-backdrop" @click.self="closeDialog">
      <section
        class="admin-dialog"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="'admin-dialog-title'"
      >
        <div class="admin-dialog-heading">
          <div>
            <span class="eyebrow">USER ACCOUNT</span>
            <h2 id="admin-dialog-title">
              {{ dialogMode === 'create' ? 'Add user' : dialogMode === 'edit' ? 'Edit user' : 'Reset password' }}
            </h2>
          </div>
          <button class="icon-button" aria-label="Close dialog" :disabled="saving" @click="closeDialog">×</button>
        </div>

        <form v-if="dialogMode === 'create'" class="admin-user-form" @submit.prevent="saveUser">
          <label>Username<input v-model="form.username" required maxlength="255" autocomplete="off" /></label>
          <label>Email<input v-model="form.email" type="email" maxlength="255" /></label>
          <div class="admin-form-row">
            <label>First name<input v-model="form.first_name" maxlength="255" /></label>
            <label>Last name<input v-model="form.last_name" maxlength="255" /></label>
          </div>
          <label>
            Temporary password
            <input v-model="form.temporary_password" type="password" required autocomplete="new-password" />
          </label>
          <p class="admin-form-hint">The new user must change this password at first sign-in.</p>
          <div class="admin-dialog-actions">
            <button type="button" class="secondary-action" :disabled="saving" @click="closeDialog">Cancel</button>
            <button type="submit" class="primary-action" :disabled="saving">{{ saving ? 'Creating…' : 'Create user' }}</button>
          </div>
        </form>

        <form v-else-if="dialogMode === 'edit'" class="admin-user-form" @submit.prevent="saveUser">
          <label>Username<input :value="selectedUser?.username" disabled /></label>
          <label>Email<input v-model="form.email" type="email" maxlength="255" /></label>
          <div class="admin-form-row">
            <label>First name<input v-model="form.first_name" maxlength="255" /></label>
            <label>Last name<input v-model="form.last_name" maxlength="255" /></label>
          </div>
          <label class="admin-checkbox-label">
            <input v-model="form.enabled" type="checkbox" />
            Account enabled
          </label>
          <div class="admin-dialog-actions">
            <button type="button" class="secondary-action" :disabled="saving" @click="closeDialog">Cancel</button>
            <button type="submit" class="primary-action" :disabled="saving">{{ saving ? 'Saving…' : 'Save changes' }}</button>
          </div>
        </form>

        <form v-else class="admin-user-form" @submit.prevent="savePassword">
          <p>Set a new password for <strong>{{ selectedUser?.username }}</strong>.</p>
          <label>
            New password
            <input v-model="form.temporary_password" type="password" required autocomplete="new-password" />
          </label>
          <label class="admin-checkbox-label">
            <input v-model="form.temporary" type="checkbox" />
            Require password change at next sign-in
          </label>
          <div class="admin-dialog-actions">
            <button type="button" class="secondary-action" :disabled="saving" @click="closeDialog">Cancel</button>
            <button type="submit" class="primary-action" :disabled="saving">{{ saving ? 'Resetting…' : 'Reset password' }}</button>
          </div>
        </form>
      </section>
    </div>
  </section>
</template>
