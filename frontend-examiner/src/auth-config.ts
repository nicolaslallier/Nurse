import type { AuthProviderProps } from 'react-oidc-context'

// Keycloak realm "nurse" in the sibling Infra repo — see
// /Users/nicolaslallier/Claude/Infra/keycloak/realm-import/nurse-realm.json.
export const oidcConfig: AuthProviderProps = {
  authority: 'https://keycloak.famillelallier.net/realms/nurse',
  client_id: 'examiner-frontend',
  redirect_uri: window.location.origin,
  scope: 'openid profile',
  onSigninCallback: () => {
    window.history.replaceState({}, document.title, window.location.pathname)
  },
}
