const STORAGE_KEY = 'kshemos:accessibility-preferences';
const SCHEMA_VERSION = 1;

export const DEFAULT_ACCESSIBILITY_PREFS = Object.freeze({
  theme: 'system',
  highContrast: 'system',
  reducedMotion: 'system',
});

const THEME_VALUES = new Set(['system', 'light', 'dark']);
const BOOLEAN_MODES = new Set(['system', 'on', 'off']);

function getStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

function normalizePreferences(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return { ...DEFAULT_ACCESSIBILITY_PREFS };
  }

  return {
    theme: THEME_VALUES.has(value.theme) ? value.theme : 'system',
    highContrast: BOOLEAN_MODES.has(value.highContrast)
      ? value.highContrast
      : 'system',
    reducedMotion: BOOLEAN_MODES.has(value.reducedMotion)
      ? value.reducedMotion
      : 'system',
  };
}

function mediaMatches(query, fallback = false) {
  try {
    return typeof globalThis.matchMedia === 'function'
      ? Boolean(globalThis.matchMedia(query).matches)
      : fallback;
  } catch {
    return fallback;
  }
}

/** Return the operating system's current accessibility preferences. */
export function getSystemAccessibilityPrefs() {
  return {
    theme: mediaMatches('(prefers-color-scheme: dark)') ? 'dark' : 'light',
    highContrast: mediaMatches('(prefers-contrast: more)'),
    reducedMotion: mediaMatches('(prefers-reduced-motion: reduce)'),
  };
}

/** Resolve stored choices to concrete values suitable for applying to the UI. */
export function resolveAccessibilityPrefs(preferences) {
  const prefs = normalizePreferences(preferences);
  const system = getSystemAccessibilityPrefs();

  return {
    theme: prefs.theme === 'system' ? system.theme : prefs.theme,
    highContrast: prefs.highContrast === 'system'
      ? system.highContrast
      : prefs.highContrast === 'on',
    reducedMotion: prefs.reducedMotion === 'system'
      ? system.reducedMotion
      : prefs.reducedMotion === 'on',
  };
}

/** Load user choices; invalid or unavailable storage safely falls back to system. */
export function loadAccessibilityPrefs(storage = getStorage()) {
  if (!storage || typeof storage.getItem !== 'function') {
    return { ...DEFAULT_ACCESSIBILITY_PREFS };
  }

  try {
    const stored = JSON.parse(storage.getItem(STORAGE_KEY) ?? 'null');
    if (
      !stored ||
      stored.version !== SCHEMA_VERSION ||
      !Object.hasOwn(stored, 'preferences')
    ) {
      return { ...DEFAULT_ACCESSIBILITY_PREFS };
    }
    return normalizePreferences(stored.preferences);
  } catch {
    return { ...DEFAULT_ACCESSIBILITY_PREFS };
  }
}

/** Save validated preferences. Returns false when storage is unavailable. */
export function saveAccessibilityPrefs(preferences, storage = getStorage()) {
  if (!storage || typeof storage.setItem !== 'function') return false;

  const normalized = normalizePreferences(preferences);
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify({
      version: SCHEMA_VERSION,
      preferences: normalized,
    }));
    return true;
  } catch {
    return false;
  }
}

/** Update only supplied settings, preserving other explicit user choices. */
export function updateAccessibilityPrefs(patch, storage = getStorage()) {
  if (!patch || typeof patch !== 'object' || Array.isArray(patch)) {
    return loadAccessibilityPrefs(storage);
  }

  const updated = normalizePreferences({
    ...loadAccessibilityPrefs(storage),
    ...patch,
  });
  saveAccessibilityPrefs(updated, storage);
  return updated;
}

/** Remove saved choices so subsequent loads follow system preferences again. */
export function resetAccessibilityPrefs(storage = getStorage()) {
  if (!storage || typeof storage.removeItem !== 'function') return false;
  try {
    storage.removeItem(STORAGE_KEY);
    return true;
  } catch {
    return false;
  }
}
