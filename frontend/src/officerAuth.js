/*
 * Shared officer credential lifecycle for gated stores.
 * Cross-tab events never contain or broadcast the officer token.
 */

export const OFFICER_API_TOKEN_KEY = 'kshemos.officer-api-token';

const AUTH_CHANNEL = 'kshemos.officer-auth.v1';
const AUTH_EVENT_KEY = 'kshemos.officer-auth-event.v1';

let authPromptShown = false;
let authChannel = null;

const authListeners = new Set();

function notifyAuthListeners(event) {
  for (const listener of authListeners) {
    try {
      listener(event);
    } catch {
      // One subscriber must not prevent other subscribers from updating.
    }
  }
}

function publishAuthEvent(type) {
  const event = { type, timestamp: Date.now() };

  try {
    if (typeof globalThis.BroadcastChannel === 'function') {
      const channel = getAuthChannel();
      channel?.postMessage(event);
    }
  } catch {
    // BroadcastChannel may be unavailable.
  }

  try {
    globalThis.localStorage?.setItem(AUTH_EVENT_KEY, JSON.stringify(event));
    globalThis.localStorage?.removeItem(AUTH_EVENT_KEY);
  } catch {
    // Storage may be unavailable or blocked.
  }

  notifyAuthListeners(event);
}

function handleRemoteAuthEvent(event) {
  if (!event || !['login', 'logout', 'session_expired'].includes(event.type)) {
    return;
  }

  if (event.type === 'logout' || event.type === 'session_expired') {
    clearOfficerToken(false);
  }

  notifyAuthListeners(event);
}

function getAuthChannel() {
  if (authChannel) return authChannel;

  try {
    if (typeof globalThis.BroadcastChannel === 'function') {
      authChannel = new globalThis.BroadcastChannel(AUTH_CHANNEL);
      authChannel.addEventListener('message', (message) => {
        handleRemoteAuthEvent(message.data);
      });
    }
  } catch {
    authChannel = null;
  }

  return authChannel;
}

export function subscribeOfficerAuthChanges(listener) {
  if (typeof listener !== 'function') {
    throw new TypeError('An authentication change listener is required.');
  }

  authListeners.add(listener);
  getAuthChannel();

  const onStorage = (event) => {
    if (event.key !== AUTH_EVENT_KEY || !event.newValue) return;

    try {
      handleRemoteAuthEvent(JSON.parse(event.newValue));
    } catch {
      // Ignore malformed cross-tab events.
    }
  };

  globalThis.addEventListener?.('storage', onStorage);

  return () => {
    authListeners.delete(listener);
    globalThis.removeEventListener?.('storage', onStorage);
  };
}

export function getOfficerToken() {
  try {
    return globalThis.sessionStorage?.getItem(OFFICER_API_TOKEN_KEY)?.trim() || '';
  } catch {
    return '';
  }
}

export function promptForOfficerToken() {
  const existing = getOfficerToken();
  if (existing) return existing;
  if (typeof globalThis.window === 'undefined' || authPromptShown) return '';

  authPromptShown = true;
  const entered = globalThis.window.prompt?.('Enter the Officer API bearer token')?.trim() || '';

  if (entered) {
    try {
      globalThis.sessionStorage?.setItem(OFFICER_API_TOKEN_KEY, entered);
    } catch {
      // Token remains available for this call if storage is unavailable.
    }

    publishAuthEvent('login');
    return entered;
  }

  return '';
}

export function clearOfficerToken(broadcast = true) {
  try {
    globalThis.sessionStorage?.removeItem(OFFICER_API_TOKEN_KEY);
  } catch {
    // Ignore unavailable storage.
  }

  authPromptShown = false;

  if (broadcast) {
    publishAuthEvent('logout');
  }
}

export function officerAuthHeaders() {
  const token = getOfficerToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function notifyOfficerSessionExpired() {
  clearOfficerToken(false);
  publishAuthEvent('session_expired');
}

