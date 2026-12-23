/**
 * Runs `work` over `items` without holding the main thread: after `budgetMs`
 * it hands the thread back, then continues. Resolves false when `isCancelled`
 * turned true before the end.
 */
export async function runInSlices<T>(
  items: readonly T[],
  work: (item: T) => void,
  isCancelled: () => boolean,
  budgetMs = 12,
): Promise<boolean> {
  let sliceStart = performance.now();
  for (const item of items) {
    if (performance.now() - sliceStart >= budgetMs) {
      await new Promise<void>((resolve) => setTimeout(resolve, 0));
      if (isCancelled()) return false;
      sliceStart = performance.now();
    }
    work(item);
  }
  return !isCancelled();
}
