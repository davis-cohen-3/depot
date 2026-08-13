import { test, expect } from 'vitest';
import { sessionIdFromPath } from './deeplink.ts';

test('root path has no session target', () => {
  expect(sessionIdFromPath('/')).toBeNull();
});

test('a /session/<id> path yields the session id', () => {
  expect(sessionIdFromPath('/session/8f3a1c2d-0001-4abc-9def-000000000001')).toBe(
    '8f3a1c2d-0001-4abc-9def-000000000001',
  );
});

test('a trailing slash is tolerated', () => {
  expect(sessionIdFromPath('/session/abc/')).toBe('abc');
});

test('a /session path with no id yields null', () => {
  expect(sessionIdFromPath('/session/')).toBeNull();
  expect(sessionIdFromPath('/session')).toBeNull();
});

test('an unrelated path yields null', () => {
  expect(sessionIdFromPath('/other')).toBeNull();
});

test('extra nested segments yield null', () => {
  expect(sessionIdFromPath('/session/abc/extra')).toBeNull();
});

test('a url-encoded id is decoded', () => {
  expect(sessionIdFromPath('/session/a%20b')).toBe('a b');
});
