/** How long the page must have been still, after it moved, before a button works again. */
export const settle = () =>
  new Promise<void>((done) => setTimeout(done, 1_000));
