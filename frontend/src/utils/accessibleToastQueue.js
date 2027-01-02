const DEFAULT_MAX_TOASTS = 5;
const DEFAULT_DURATION_MS = 5000;
const ASSERTIVE_TYPES = new Set(['error', 'critical']);

function normalizeType(type) {
  return ['success', 'info', 'warning', 'error', 'critical'].includes(type)
    ? type
    : 'info';
}

function announcementPriority(type, requested) {
  if (requested === 'assertive' || requested === 'polite') return requested;
  return ASSERTIVE_TYPES.has(type) ? 'assertive' : 'polite';
}

/**
 * Create a framework-independent accessible toast queue.
 * Subscribers receive immutable snapshots and an announcement event for each
 * added toast, allowing views to render a live region without owning timers.
 */
export function createAccessibleToastQueue(options = {}) {
  const maxToasts = Number.isInteger(options.maxToasts) && options.maxToasts > 0
    ? options.maxToasts
    : DEFAULT_MAX_TOASTS;
  const durationMs = Number.isFinite(options.durationMs) && options.durationMs >= 0
    ? options.durationMs
    : DEFAULT_DURATION_MS;
  const reducedMotion = Boolean(options.reducedMotion);
  const schedule = options.setTimeout ?? globalThis.setTimeout?.bind(globalThis);
  const cancel = options.clearTimeout ?? globalThis.clearTimeout?.bind(globalThis);
  const createId = options.createId ?? (() => globalThis.crypto?.randomUUID?.() ??
    `toast-${Date.now()}-${Math.random().toString(36).slice(2)}`);

  let toasts = [];
  const listeners = new Set();
  const timers = new Map();

  function snapshot() {
    return toasts.map((toast) => ({ ...toast }));
  }

  function notify(event = null) {
    const current = snapshot();
    for (const listener of listeners) {
      listener(current, event ? { ...event } : null);
    }
  }

  function clearTimer(id) {
    const timer = timers.get(id);
    if (timer !== undefined) {
      if (typeof cancel === 'function') cancel(timer);
      timers.delete(id);
    }
  }

  function dismiss(id) {
    const exists = toasts.some((toast) => toast.id === id);
    if (!exists) return false;
    clearTimer(id);
    toasts = toasts.filter((toast) => toast.id !== id);
    notify({ type: 'dismiss', id });
    return true;
  }

  function push(message, toastOptions = {}) {
    if (typeof message !== 'string' || !message.trim()) {
      throw new TypeError('Toast message must be a non-empty string');
    }

    const type = normalizeType(toastOptions.type);
    const toast = {
      id: String(toastOptions.id ?? createId()),
      message: message.trim(),
      type,
      priority: announcementPriority(type, toastOptions.priority),
      createdAt: Number.isFinite(toastOptions.createdAt)
        ? toastOptions.createdAt
        : Date.now(),
      durationMs: Number.isFinite(toastOptions.durationMs) &&
        toastOptions.durationMs >= 0
        ? toastOptions.durationMs
        : durationMs,
      reducedMotion,
    };

    if (toasts.some((item) => item.id === toast.id)) {
      dismiss(toast.id);
    }
    toasts = [...toasts, toast];

    while (toasts.length > maxToasts) {
      const removed = toasts.shift();
      clearTimer(removed.id);
    }

    if (toast.durationMs > 0 && typeof schedule === 'function') {
      timers.set(toast.id, schedule(() => dismiss(toast.id), toast.durationMs));
    }

    notify({
      type: 'announce',
      id: toast.id,
      message: toast.message,
      priority: toast.priority,
      live: toast.priority,
    });
    return { ...toast };
  }

  function clear() {
    for (const id of timers.keys()) clearTimer(id);
    if (toasts.length === 0) return;
    toasts = [];
    notify({ type: 'clear' });
  }

  function subscribe(listener, { emitCurrent = true } = {}) {
    if (typeof listener !== 'function') return () => {};
    listeners.add(listener);
    if (emitCurrent) listener(snapshot(), null);
    return () => listeners.delete(listener);
  }

  return {
    add: push,
    dismiss,
    clear,
    getSnapshot: snapshot,
    subscribe,
    maxToasts,
    reducedMotion,
  };
}
