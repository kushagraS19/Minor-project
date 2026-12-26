import assert from 'node:assert/strict';
import test from 'node:test';
import {
  applyNotificationReadState,
  formatNotificationTime,
  resolveNotificationLink,
} from './notificationUtils.js';

test('formatNotificationTime formats relative intervals', () => {
  const now = Date.parse('2026-12-26T12:00:00Z');
  assert.equal(formatNotificationTime('2026-12-26T11:59:30Z', now), 'Just now');
  assert.equal(formatNotificationTime('2026-12-26T11:45:00Z', now), '15m ago');
  assert.equal(formatNotificationTime('2026-12-26T09:00:00Z', now), '3h ago');
  assert.equal(formatNotificationTime('2026-12-24T12:00:00Z', now), '2d ago');
  assert.equal(formatNotificationTime('', now), '');
});

test('resolveNotificationLink accepts only safe internal routes', () => {
  assert.equal(resolveNotificationLink('/app/evidence?projectId=5'), '/app/evidence?projectId=5');
  assert.equal(resolveNotificationLink('/app/projects/1#schedule'), '/app/projects/1#schedule');
  assert.equal(resolveNotificationLink('https://evil.example/phish'), null);
  assert.equal(resolveNotificationLink('//evil.example'), null);
  assert.equal(resolveNotificationLink(null), null);
});

test('applyNotificationReadState marks only the matching notification read', () => {
  const items = [
    { id: 1, is_read: false },
    { id: 2, is_read: false },
  ];
  const updated = applyNotificationReadState(items, 2);
  assert.deepEqual(updated, [
    { id: 1, is_read: false },
    { id: 2, is_read: true },
  ]);
});
