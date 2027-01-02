import { useEffect, useRef } from "react";

/**
 * True while the screen is mounted. A sign-in that finishes after the person
 * went back or opened another page must not pull them into the portal.
 */
export function useStillHere() {
  const stillHere = useRef(false);
  useEffect(() => {
    stillHere.current = true;
    return () => {
      stillHere.current = false;
    };
  }, []);
  return stillHere;
}
