import { expect, test } from 'vitest';
import { keySequence, withStickyCtrl } from './keybar.ts';

test('esc is the escape byte regardless of cursor-key mode', () => {
  expect(keySequence('esc', false)).toBe('\x1b');
  expect(keySequence('esc', true)).toBe('\x1b');
});

test('tab is a literal tab regardless of cursor-key mode', () => {
  expect(keySequence('tab', false)).toBe('\t');
  expect(keySequence('tab', true)).toBe('\t');
});
test('arrows are CSI sequences when application cursor keys are off', () => {
  expect(keySequence('up', false)).toBe('\x1b[A');
  expect(keySequence('down', false)).toBe('\x1b[B');
  expect(keySequence('left', false)).toBe('\x1b[D');
  expect(keySequence('right', false)).toBe('\x1b[C');
});
test('arrows are SS3 sequences when application cursor keys are on', () => {
  expect(keySequence('up', true)).toBe('\x1bOA');
  expect(keySequence('down', true)).toBe('\x1bOB');
  expect(keySequence('left', true)).toBe('\x1bOD');
  expect(keySequence('right', true)).toBe('\x1bOC');
});
test('an unarmed chunk passes through untouched and stays unarmed', () => {
  expect(withStickyCtrl('c', false)).toEqual({ data: 'c', armed: false });
});
test('an armed letter becomes its control code and disarms', () => {
  expect(withStickyCtrl('c', true)).toEqual({ data: '\x03', armed: false });
  expect(withStickyCtrl('a', true)).toEqual({ data: '\x01', armed: false });
  expect(withStickyCtrl('z', true)).toEqual({ data: '\x1a', armed: false });
});
test('an armed uppercase letter yields the same control code', () => {
  expect(withStickyCtrl('C', true)).toEqual({ data: '\x03', armed: false });
});
test('the armed punctuation class maps through the 0x1f mask', () => {
  expect(withStickyCtrl('@', true)).toEqual({ data: '\x00', armed: false });
  expect(withStickyCtrl('[', true)).toEqual({ data: '\x1b', armed: false });
  expect(withStickyCtrl('\\', true)).toEqual({ data: '\x1c', armed: false });
  expect(withStickyCtrl(']', true)).toEqual({ data: '\x1d', armed: false });
  expect(withStickyCtrl('^', true)).toEqual({ data: '\x1e', armed: false });
  expect(withStickyCtrl('_', true)).toEqual({ data: '\x1f', armed: false });
  expect(withStickyCtrl('?', true)).toEqual({ data: '\x1f', armed: false });
});
test('an armed non-control character passes through and disarms', () => {
  expect(withStickyCtrl('1', true)).toEqual({ data: '1', armed: false });
  expect(withStickyCtrl('\r', true)).toEqual({ data: '\r', armed: false });
});
test('an armed multi-character chunk passes through and disarms', () => {
  expect(withStickyCtrl('\x1b[A', true)).toEqual({ data: '\x1b[A', armed: false });
  expect(withStickyCtrl('cc', true)).toEqual({ data: 'cc', armed: false });
});
test('an armed empty chunk passes through and disarms', () => {
  expect(withStickyCtrl('', true)).toEqual({ data: '', armed: false });
});
