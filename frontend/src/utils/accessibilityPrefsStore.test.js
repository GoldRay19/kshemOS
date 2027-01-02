import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_ACCESSIBILITY_PREFS,
  getSystemAccessibilityPrefs,
  loadAccessibilityPrefs,
  resetAccessibilityPrefs,
  resolveAccessibilityPrefs,
  saveAccessibilityPrefs,
  updateAccessibilityPrefs,
} from './accessibilityPrefsStore.js';

function mockStorage() {
  const values = new Map();
  return {
    getItem(key) {
      return values.get(key) ?? null;
    },
    setItem(key, value) {
      values.set(key, String(value));
    },
    removeItem(key) {
      values.delete(key);
    },
  };
}

test('preferences persist and partial updates keep existing selections', () => {
  const storage = mockStorage();
  assert.equal(saveAccessibilityPrefs({ theme: 'dark' }, storage), true);
  const updated = updateAccessibilityPrefs({ reducedMotion: 'off' }, storage);

  assert.deepEqual(updated, {
    theme: 'dark',
    highContrast: 'system',
    reducedMotion: 'off',
  });
  assert.deepEqual(loadAccessibilityPrefs(storage), updated);
});

test('system settings resolve theme, contrast and reduced-motion defaults', () => {
  const originalMatchMedia = globalThis.matchMedia;
  globalThis.matchMedia = (query) => ({
    matches: query.includes('prefers-color-scheme: dark') ||
      query.includes('prefers-reduced-motion: reduce'),
  });

  try {
    assert.deepEqual(getSystemAccessibilityPrefs(), {
      theme: 'dark',
      highContrast: false,
      reducedMotion: true,
    });
    assert.deepEqual(resolveAccessibilityPrefs(DEFAULT_ACCESSIBILITY_PREFS), {
      theme: 'dark',
      highContrast: false,
      reducedMotion: true,
    });
  } finally {
    if (originalMatchMedia === undefined) delete globalThis.matchMedia;
    else globalThis.matchMedia = originalMatchMedia;
  }
});

test('reset removes persisted choices and restores system mode', () => {
  const storage = mockStorage();
  saveAccessibilityPrefs({ theme: 'light', highContrast: 'on' }, storage);

  assert.equal(resetAccessibilityPrefs(storage), true);
  assert.deepEqual(loadAccessibilityPrefs(storage), DEFAULT_ACCESSIBILITY_PREFS);
});

test('unavailable and throwing storage degrade without throwing', () => {
  const brokenStorage = {
    getItem() { throw new Error('blocked'); },
    setItem() { throw new Error('blocked'); },
    removeItem() { throw new Error('blocked'); },
  };

  assert.deepEqual(loadAccessibilityPrefs(brokenStorage), DEFAULT_ACCESSIBILITY_PREFS);
  assert.equal(saveAccessibilityPrefs({ theme: 'dark' }, brokenStorage), false);
  assert.equal(resetAccessibilityPrefs(brokenStorage), false);
  assert.equal(saveAccessibilityPrefs({ theme: 'dark' }, null), false);
});

test('unknown values are normalized to system defaults', () => {
  const storage = mockStorage();
  saveAccessibilityPrefs({ theme: 'sepia', reducedMotion: true }, storage);

  assert.deepEqual(loadAccessibilityPrefs(storage), DEFAULT_ACCESSIBILITY_PREFS);
});
