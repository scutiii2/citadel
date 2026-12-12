/** The router's base: "/s/<name>/" when the app is opened through a Portcullis service route on Ember's
 * address, else "/". Pair it with `relativeChunkUrls` in vite.config so lazy files load from the same place. */
export const routeBase = (path: string = window.location.pathname): string =>
  /^\/s\/[a-z0-9-]+\//.exec(path)?.[0] ?? "/";
