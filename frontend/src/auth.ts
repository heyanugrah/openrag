import Keycloak from 'keycloak-js'

const keycloak = new Keycloak({
  url: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8080',
  realm: import.meta.env.VITE_KEYCLOAK_REALM || 'openrag',
  clientId: import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'openrag-frontend',
})

function getApplicationRedirectUri(): string {
  return new URL('/', window.location.origin).toString()
}

export async function initializeAuth(): Promise<boolean> {
  return keycloak.init({
    pkceMethod: 'S256',
    checkLoginIframe: false,
  })
}

export function getAuthenticatedUsername(): string | null {
  return (
    keycloak.tokenParsed?.preferred_username ??
    keycloak.tokenParsed?.name ??
    keycloak.tokenParsed?.sub ??
    null
  )
}

export function hasRealmRole(role: string): boolean {
  const roles = keycloak.tokenParsed?.realm_access?.roles
  return Array.isArray(roles) && roles.includes(role)
}

export async function login(): Promise<void> {
  await keycloak.login({ redirectUri: getApplicationRedirectUri() })
}

export async function logout(): Promise<void> {
  await keycloak.logout({ redirectUri: getApplicationRedirectUri() })
}

export async function getAccessToken(): Promise<string> {
  if (!keycloak.authenticated || !keycloak.token) {
    throw new Error('Sign in to send a message.')
  }
  await keycloak.updateToken(30)
  if (!keycloak.token) throw new Error('Your session has expired. Sign in again.')
  return keycloak.token
}
