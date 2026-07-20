import { afterEach, expect, test, vi } from 'vitest';
import {
  isDepotUpdateReady,
  registerDepotWorker,
  resetDepotUpdateReady,
  subscribeDepotUpdates,
} from './pwa.ts';

afterEach(() => {
  resetDepotUpdateReady();
  vi.restoreAllMocks();
});

test('service worker updates bypass caches and notify an already-controlled client', async () => {
  const update = vi.fn().mockResolvedValue(undefined);
  const register = vi.fn().mockResolvedValue({
    waiting: null,
    installing: null,
    update,
    addEventListener: vi.fn(),
  });
  let controllerChange: (() => void) | undefined;
  const serviceWorker = {
    controller: {},
    register,
    addEventListener: vi.fn((name: string, listener: () => void) => {
      if (name === 'controllerchange') controllerChange = listener;
    }),
  };
  const notified = vi.fn();
  const unsubscribe = subscribeDepotUpdates(notified);

  await registerDepotWorker(serviceWorker as unknown as ServiceWorkerContainer);
  controllerChange?.();

  expect(register).toHaveBeenCalledWith('/sw.js', { scope: '/', updateViaCache: 'none' });
  expect(update).toHaveBeenCalledOnce();
  expect(notified).toHaveBeenCalledOnce();
  expect(isDepotUpdateReady()).toBe(true);
  unsubscribe();
});

test('first service worker installation does not report an application update', async () => {
  const register = vi.fn().mockResolvedValue({
    waiting: null,
    installing: null,
    update: vi.fn(),
    addEventListener: vi.fn(),
  });
  let controllerChange: (() => void) | undefined;
  const serviceWorker = {
    controller: null,
    register,
    addEventListener: vi.fn((name: string, listener: () => void) => {
      if (name === 'controllerchange') controllerChange = listener;
    }),
  };
  const notified = vi.fn();
  const unsubscribe = subscribeDepotUpdates(notified);

  await registerDepotWorker(serviceWorker as unknown as ServiceWorkerContainer);
  controllerChange?.();

  expect(notified).not.toHaveBeenCalled();
  expect(isDepotUpdateReady()).toBe(false);
  unsubscribe();
});

test('an already-installed update is activated before prompting the current client', async () => {
  let workerState = 'installed';
  let workerStateChange: (() => void) | undefined;
  const postMessage = vi.fn(() => {
    workerState = 'activated';
    workerStateChange?.();
  });
  const waiting = {
    get state() {
      return workerState;
    },
    postMessage,
    addEventListener: vi.fn((name: string, listener: () => void) => {
      if (name === 'statechange') workerStateChange = listener;
    }),
  };
  const registration = {
    waiting,
    installing: null,
    update: vi.fn().mockResolvedValue(undefined),
    addEventListener: vi.fn(),
  };
  const serviceWorker = {
    controller: {},
    register: vi.fn().mockResolvedValue(registration),
    addEventListener: vi.fn(),
  };
  const notified = vi.fn();
  const unsubscribe = subscribeDepotUpdates(notified);

  await registerDepotWorker(serviceWorker as unknown as ServiceWorkerContainer);

  expect(postMessage).toHaveBeenCalledWith({ type: 'SKIP_WAITING' });
  expect(notified).toHaveBeenCalledOnce();
  expect(isDepotUpdateReady()).toBe(true);
  unsubscribe();
});
