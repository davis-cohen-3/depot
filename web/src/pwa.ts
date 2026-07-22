let updateReady = false;
const updateSubscribers = new Set<() => void>();

export function reportDepotUpdateReady() {
  if (updateReady) return;
  updateReady = true;
  updateSubscribers.forEach((subscriber) => subscriber());
}

export function subscribeDepotUpdates(subscriber: () => void) {
  updateSubscribers.add(subscriber);
  return () => updateSubscribers.delete(subscriber);
}

export function isDepotUpdateReady() {
  return updateReady;
}

export function resetDepotUpdateReady() {
  updateReady = false;
  updateSubscribers.forEach((subscriber) => subscriber());
}

export async function registerDepotWorker(serviceWorker: ServiceWorkerContainer) {
  const updatingExistingClient = Boolean(serviceWorker.controller);
  serviceWorker.addEventListener('controllerchange', () => {
    if (updatingExistingClient) reportDepotUpdateReady();
  });
  const registration = await serviceWorker.register('/sw.js', {
    scope: '/',
    updateViaCache: 'none',
  });

  const activate = (worker: ServiceWorker | null) => {
    if (!updatingExistingClient || !worker) return;

    const handleState = () => {
      if (worker.state === 'activated') {
        reportDepotUpdateReady();
      } else if (worker.state === 'installed') {
        worker.postMessage({ type: 'SKIP_WAITING' });
      }
    };

    worker.addEventListener('statechange', handleState);
    handleState();
  };

  registration.addEventListener('updatefound', () => activate(registration.installing));
  activate(registration.waiting ?? registration.installing);
  await registration.update();
  activate(registration.waiting ?? registration.installing);
}

export function startDepotPwa() {
  if (!('serviceWorker' in navigator)) return;
  window.addEventListener(
    'load',
    () => {
      registerDepotWorker(navigator.serviceWorker).catch(() => {
        // Depot remains fully usable online if service-worker registration is unavailable.
      });
    },
    { once: true },
  );
}
