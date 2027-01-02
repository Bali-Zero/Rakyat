/**
 * After a step the page moves: a button goes away, or a whole card. What is under the finger is
 * then another button, and a second press would close a request for good. So nothing can be
 * pressed until the page has been still for a second.
 */
export const settle = () =>
  new Promise<void>((done) => setTimeout(done, 1_000));
