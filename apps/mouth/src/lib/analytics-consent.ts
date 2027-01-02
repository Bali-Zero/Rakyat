/**
 * Google Consent Mode v2 bootstrap for the root layout (COM-253, reverts DAI-104).
 *
 * Every category defaults to "denied". The marketing hosts keep their old
 * behaviour: an automatic `analytics_storage: granted` update right after the
 * default. The client portal never gets that automatic grant — not on
 * my.balizero.com (or any subdomain of it) and not on any path that starts
 * with /portal (DAI-115: /portal, /portal/*, and /portal-anything alike). Kita,
 * where staff work on client files, does not get it either. Neither of them
 * loads Google's tag: see `isPrivateArea` and `GoogleTag`.
 *
 * Fail-closed: the grant is sent only when the host is positively known to be a
 * non-portal Bali Zero host. An unknown, empty or unreadable host (preview URLs,
 * localhost, a proxy that rewrote the Host) is treated like the portal.
 *
 * Runs as a raw inline <script> in <head>, before gtag.js loads, so it is plain
 * ES5 and defines the global `gtag` the way Google's snippet does.
 */

/**
 * Where people work on client data: the client portal (its hosts, their
 * subdomains and its paths) and Kita.
 */
export const PRIVATE_HOSTS = [
  "my.balizero.com",
  "www.my.balizero.com",
  "kita.balizero.com",
  "www.kita.balizero.com",
  // Kita's older address: src/proxy.ts serves the same pages there.
  "zantara.balizero.com",
] as const;
const PORTAL_SUBDOMAIN = /\.my\.balizero\.com$/;
const PORTAL_PATH_PREFIX = "/portal";

/** Exact hosts (besides *.balizero.com) that keep the automatic grant. */
export const GRANT_EXACT_HOSTS = [
  "balizero.com",
  "nuzantara.co.id",
  "www.nuzantara.co.id",
] as const;

export function isPrivateArea(hostname: string, pathname: string): boolean {
  const host = hostname.toLowerCase().replace(/\.$/, "");
  return (
    (PRIVATE_HOSTS as readonly string[]).includes(host) ||
    PORTAL_SUBDOMAIN.test(host) ||
    pathname.toLowerCase().startsWith(PORTAL_PATH_PREFIX)
  );
}

export const consentModeScript =
  "window.dataLayer=window.dataLayer||[];" +
  "function gtag(){window.dataLayer.push(arguments);}" +
  "gtag('consent','default',{'analytics_storage':'denied','ad_storage':'denied','ad_user_data':'denied','ad_personalization':'denied','wait_for_update':500});" +
  `(function(){try{var P=${JSON.stringify(PRIVATE_HOSTS)};var G=${JSON.stringify(GRANT_EXACT_HOSTS)};` +
  "var l=window.location||{};" +
  "var h=String(l.hostname||'').toLowerCase().replace(/\\.$/,'');" +
  "var p=String(l.pathname||'').toLowerCase();" +
  `if(!h||P.indexOf(h)!==-1||${PORTAL_SUBDOMAIN}.test(h))return;` +
  `if(p.indexOf('${PORTAL_PATH_PREFIX}')===0)return;` +
  "var known=G.indexOf(h)!==-1||/^[a-z0-9-]+(\\.[a-z0-9-]+)*\\.balizero\\.com$/.test(h);" +
  "if(!known)return;" +
  "gtag('consent','update',{'analytics_storage':'granted'});" +
  "}catch(e){}})();";
