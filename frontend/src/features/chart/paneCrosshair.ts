import type { Time } from 'lightweight-charts';

type Listener = (time: Time | undefined, source: string) => void;

export function createPaneCrosshair() {
  const listeners = new Set<Listener>();
  let publishing = false;
  return {
    subscribe(listener: Listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    publish(time: Time | undefined, source: string) {
      if (publishing) return;
      publishing = true;
      try {
        listeners.forEach(listener => listener(time, source));
      } finally {
        publishing = false;
      }
    },
  };
}

export type PaneCrosshair = ReturnType<typeof createPaneCrosshair>;
