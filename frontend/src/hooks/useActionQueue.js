// Runs async actions (commands, reset, replay) one at a time, in the order they were
// asked for. A line typed while an earlier one is still animating waits its turn.
// @ts-check
import { useCallback, useRef } from "react";

export function useActionQueue() {
  const tail = useRef(Promise.resolve());
  /** @param {() => Promise<void>} action */
  const enqueue = useCallback((action) => {
    const next = tail.current.then(() => action()).catch((err) => {
      console.error(err); // an action failed unexpectedly; keep the queue going
    });
    tail.current = next;
    return next;
  }, []);
  return enqueue;
}
