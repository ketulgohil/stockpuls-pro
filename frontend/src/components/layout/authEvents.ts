export const AUTH_CHANGED_EVENT = 'stockpulse-auth-changed';
export const OPEN_MODAL_EVENT = 'stockpulse-open-api-key-modal';

export function openGlobalApiKeyModal() {
  window.dispatchEvent(new Event(OPEN_MODAL_EVENT));
}

export function notifyAuthTokenChanged() {
  window.dispatchEvent(new Event(AUTH_CHANGED_EVENT));
}
