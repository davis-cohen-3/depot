import { test, expect } from 'vitest';
import { chatIdFromPath } from './deeplink.ts';

test('root path has no chat target', () => {
  expect(chatIdFromPath('/')).toBeNull();
});

test('a /chat/<id> path yields the chat id', () => {
  expect(chatIdFromPath('/chat/8f3a1c2d-0001-4abc-9def-000000000001')).toBe(
    '8f3a1c2d-0001-4abc-9def-000000000001',
  );
});

test('a trailing slash is tolerated', () => {
  expect(chatIdFromPath('/chat/abc/')).toBe('abc');
});

test('a /chat path with no id yields null', () => {
  expect(chatIdFromPath('/chat/')).toBeNull();
  expect(chatIdFromPath('/chat')).toBeNull();
});

test('an unrelated path yields null', () => {
  expect(chatIdFromPath('/other')).toBeNull();
});

test('extra nested segments yield null', () => {
  expect(chatIdFromPath('/chat/abc/extra')).toBeNull();
});

test('a url-encoded id is decoded', () => {
  expect(chatIdFromPath('/chat/a%20b')).toBe('a b');
});
