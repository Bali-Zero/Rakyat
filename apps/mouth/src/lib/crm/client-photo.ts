/**
 * Where a browser asks for a client's photo.
 *
 * A photo in our own storage is asked from the server, which checks that the person signed in may
 * see this client. The address of the file itself is never used: it would open without a login.
 * The file name stays in the query, so a new photo is not hidden by the cached one.
 */
export function clientPhoto(client: {
  id: number;
  avatar_url?: string | null;
  has_avatar?: boolean;
}): string | null {
  const route = `/api/crm/clients/${client.id}/avatar`;
  const url = client.avatar_url;
  // The list leaves out photos kept as text in the record, and says only that there is one.
  if (!url) return client.has_avatar ? route : null;
  const own = url.match(/\/client-avatar\/[^?#]*?([^/?#]+)$/);
  return own ? `${route}?v=${own[1]}` : url;
}
