export type DoorMethod = "link" | "pin";

const KEY = "bz.portal.door.method";

/** Only the method is remembered, never the address. Storage may be blocked. */
export function readDoorMethod(): DoorMethod {
  try {
    return window.localStorage.getItem(KEY) === "pin" ? "pin" : "link";
  } catch {
    return "link";
  }
}

export function rememberDoorMethod(method: DoorMethod): void {
  try {
    window.localStorage.setItem(KEY, method);
  } catch {
    // Private mode or blocked storage: the door still opens.
  }
}
