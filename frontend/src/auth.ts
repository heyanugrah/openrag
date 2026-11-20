import Keycloak from 'keycloak-js'

const keycloak = new Keycloak({
  url: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8080',
  realm: import.meta.env.VITE_KEYCLOAK_REALM || 'banking_realm',
  clientId: import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'banking-rag-frontend',
})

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

export async function login(): Promise<void> {
  await keycloak.login({ redirectUri: window.location.origin })
}

export async function logout(): Promise<void> {
  await keycloak.logout({ redirectUri: window.location.origin })
}

export async function getAccessToken(): Promise<string> {
  if (!keycloak.authenticated || !keycloak.token) {
    throw new Error('Sign in to send a message.')
  }
  await keycloak.updateToken(30)
  if (!keycloak.token) throw new Error('Your session has expired. Sign in again.')
  return keycloak.token
}
