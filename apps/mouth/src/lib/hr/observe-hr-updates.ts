/** Refresh the current viewer's data while open, including approvals made by another user. */
export function observeHrUpdates(read: () => Promise<void>) {
  let disposed = false;
  let reading = false;
  let changedDuringRead = false;
  let timer: number | undefined;
  const visible = () => !document.hidden && navigator.onLine;

  async function refresh() {
    window.clearTimeout(timer);
    if (disposed || reading || !visible()) return;
    reading = true;
    try {
      await read();
    } finally {
      reading = false;
      if (!disposed && visible()) {
        timer = window.setTimeout(refresh, changedDuringRead ? 0 : 30_000);
      }
      changedDuringRead = false;
    }
  }

  function changed() {
    if (reading) changedDuringRead = true;
    else void refresh();
  }

  window.addEventListener("kita:delivery-changed", changed);
  window.addEventListener("focus", refresh);
  window.addEventListener("online", refresh);
  document.addEventListener("visibilitychange", refresh);
  void refresh();
  return () => {
    disposed = true;
    window.clearTimeout(timer);
    document.removeEventListener("visibilitychange", refresh);
    window.removeEventListener("online", refresh);
    window.removeEventListener("focus", refresh);
    window.removeEventListener("kita:delivery-changed", changed);
  };
}
