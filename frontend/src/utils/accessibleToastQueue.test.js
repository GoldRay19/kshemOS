import test from 'node:test';
import assert from 'node:assert/strict';
import { createAccessibleToastQueue } from './accessibleToastQueue.js';

function deterministicOptions(overrides = {}) {
  let nextId = 0;
  return {
    durationMs: 0,
    createId: () => `id-${++nextId}`,
    ...overrides,
  };
}

test('queue caps visible notifications and evicts the oldest item', () => {
  const queue = createAccessibleToastQueue(deterministicOptions({ maxToasts: 2 }));
  const first = queue.add('First');
  queue.add('Second');
  queue.add('Third');

  assert.deepEqual(queue.getSnapshot().map((toast) => toast.message), [
    'Second',
    'Third',
  ]);
  assert.equal(queue.dismiss(first.id), false);
});

test('error and critical notifications are announced assertively', () => {
  const queue = createAccessibleToastQueue(deterministicOptions());
  const events = [];
  queue.subscribe((_toasts, event) => {
    if (event?.type === 'announce') events.push(event);
  }, { emitCurrent: false });

  queue.add('Saved', { type: 'success' });
  queue.add('Request failed', { type: 'error' });
  queue.add('Emergency action required', { type: 'critical' });
  queue.add('Override', { type: 'info', priority: 'assertive' });

  assert.deepEqual(events.map((event) => event.priority), [
    'polite',
    'assertive',
    'assertive',
    'assertive',
  ]);
  assert.equal(events[1].live, 'assertive');
});

test('manual dismiss and clear remove visible toasts', () => {
  const queue = createAccessibleToastQueue(deterministicOptions());
  const first = queue.add('One');
  queue.add('Two');

  assert.equal(queue.dismiss(first.id), true);
  assert.equal(queue.dismiss(first.id), false);
  assert.deepEqual(queue.getSnapshot().map((toast) => toast.message), ['Two']);
  queue.clear();
  assert.deepEqual(queue.getSnapshot(), []);
});

test('auto-dismiss timers are cleared when an item is manually removed', () => {
  const scheduled = new Map();
  const cancelled = [];
  let timerId = 0;
  const queue = createAccessibleToastQueue(deterministicOptions({
    durationMs: 1000,
    setTimeout(callback) {
      const id = ++timerId;
      scheduled.set(id, callback);
      return id;
    },
    clearTimeout(id) {
      cancelled.push(id);
      scheduled.delete(id);
    },
  }));

  const toast = queue.add('Temporary');
  assert.equal(scheduled.size, 1);
  queue.dismiss(toast.id);
  assert.deepEqual(cancelled, [1]);
  assert.equal(scheduled.size, 0);
});

test('reduced-motion state is exposed to renderers and invalid messages are rejected', () => {
  const queue = createAccessibleToastQueue(deterministicOptions({ reducedMotion: true }));
  assert.equal(queue.add('No animation', { id: 'motion' }).reducedMotion, true);
  assert.throws(() => queue.add('  '), TypeError);
});
