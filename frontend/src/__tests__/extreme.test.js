import { cn } from '@/utils/cn';
import { formatTimeAgo } from '@/utils/timeUtils';

describe('Frontend Extreme & Boundary Utilities', () => {
  test('cn merges classes and ignores falsy values', () => {
    expect(cn('px-4', false && 'hidden', undefined, null, 'py-2')).toBe('px-4 py-2');
    expect(cn()).toBe('');
  });

  test('formatTimeAgo handles empty, recent, and old timestamps gracefully', () => {
    expect(formatTimeAgo(null)).toBe('');
    expect(formatTimeAgo(undefined)).toBe('');
    expect(formatTimeAgo(new Date().toISOString())).toBe('Just now');
    const twoHoursAgo = new Date(Date.now() - 2 * 3600 * 1000).toISOString();
    expect(formatTimeAgo(twoHoursAgo)).toBe('2h ago');
  });

  test('input validation regex rejects gibberish and accepts valid NL queries', () => {
    const isValidQuery = (raw) => {
      const trimmed = (raw || '').trim();
      return trimmed.length >= 2 && trimmed.length <= 1000 && /[a-zA-Z]{2,}/.test(trimmed);
    };

    expect(isValidQuery('')).toBe(false);
    expect(isValidQuery('a')).toBe(false);
    expect(isValidQuery('????? 12345')).toBe(false);
    expect(isValidQuery('x '.repeat(600))).toBe(false);
    expect(isValidQuery('Show top 5 users')).toBe(true);
  });
});
