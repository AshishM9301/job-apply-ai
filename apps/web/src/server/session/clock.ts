import type { Clock } from "./types";

/** Wall-clock seconds. Tests inject a deterministic fake clock. */
export const systemClock: Clock = {
  now: () => Math.floor(Date.now() / 1000),
};
