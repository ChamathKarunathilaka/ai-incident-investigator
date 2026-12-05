import { expect, it } from 'vitest';
import { relativeTime, formatTimestamp } from './time';
it('handles invalid timestamps and invalid reference dates', () => {
  expect(relativeTime('invalid')).toBe('Unknown time');
  expect(formatTimestamp('invalid')).toBe('Unknown time');
  expect(relativeTime('2026-01-01', new Date('invalid'))).toBe('Unknown time');
});
it('distinguishes clock skew from a recent past event', () => {
  const now = new Date('2026-01-01T00:00:00Z');
  expect(relativeTime('2026-01-02T00:00:00Z', now)).toBe('in the future');
  expect(relativeTime(now.toISOString(), now)).toBe('just now');
});
