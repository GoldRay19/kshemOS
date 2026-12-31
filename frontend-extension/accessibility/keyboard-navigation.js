/**
 * kshemOS Citizen Digital Safety Guardian - Keyboard Navigation & Screen Reader Helpers
 */

const pendingAnnouncements = new WeakMap();

/**
 * Announce a message to screen readers via a live region element.
 * @param {HTMLElement|null} liveRegionEl
 * @param {string} message
 * @param {'polite'|'assertive'} [politeness='polite']
 */
export function announceToScreenReader(liveRegionEl, message, politeness = 'polite') {
  if (!liveRegionEl || typeof message !== 'string') return;
  const previousTimer = pendingAnnouncements.get(liveRegionEl);
  if (previousTimer !== undefined) {
    clearTimeout(previousTimer);
    pendingAnnouncements.delete(liveRegionEl);
  }
  liveRegionEl.setAttribute('aria-live', politeness);
  // Clear then set so repeated identical announcements are still read by screen readers
  liveRegionEl.textContent = '';
  const timerId = setTimeout(() => {
    pendingAnnouncements.delete(liveRegionEl);
    liveRegionEl.textContent = message;
  }, 20);
  pendingAnnouncements.set(liveRegionEl, timerId);
}

/**
 * Bind Escape key to cancel active listening or close an expanded panel.
 * @param {Document} doc
 * @param {() => void} onEscape
 * @returns {() => void} cleanup function
 */
export function bindEscapeHandler(doc, onEscape) {
  if (!doc || typeof doc.addEventListener !== 'function' || typeof onEscape !== 'function') {
    return () => {};
  }
  const handler = (event) => {
    if (event.key === 'Escape') {
      onEscape(event);
    }
  };
  doc.addEventListener('keydown', handler);
  return () => doc.removeEventListener('keydown', handler);
}

/**
 * Wire Space/Enter keyboard activation on elements with role="switch".
 * @param {HTMLElement|null} switchEl
 * @param {(nextChecked: boolean) => void} onToggle
 * @returns {() => void} cleanup function
 */
export function wireAccessibleSwitch(switchEl, onToggle) {
  if (!switchEl || typeof onToggle !== 'function') return () => {};

  const toggle = () => {
    const current = switchEl.getAttribute('aria-checked') === 'true';
    const next = !current;
    switchEl.setAttribute('aria-checked', String(next));
    onToggle(next);
  };

  const onKeyDown = (event) => {
    if (event.key === ' ' || event.key === 'Enter') {
      event.preventDefault();
      toggle();
    }
  };

  switchEl.addEventListener('click', toggle);
  switchEl.addEventListener('keydown', onKeyDown);
  return () => {
    switchEl.removeEventListener('click', toggle);
    switchEl.removeEventListener('keydown', onKeyDown);
  };
}
