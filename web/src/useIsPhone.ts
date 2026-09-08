import { useCallback, useSyncExternalStore } from 'react';

// The one place the phone breakpoint is read from JS; styles.css owns the same value in CSS.
const PHONE_QUERY = '(max-width: 720px)';

function query(): MediaQueryList | null {
  return typeof window.matchMedia === 'function' ? window.matchMedia(PHONE_QUERY) : null;
}

export function useIsPhone(): boolean {
  const subscribe = useCallback((onChange: () => void) => {
    const list = query();
    list?.addEventListener('change', onChange);
    return () => list?.removeEventListener('change', onChange);
  }, []);
  return useSyncExternalStore(
    subscribe,
    () => query()?.matches ?? false,
    () => false,
  );
}
