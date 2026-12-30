/** Legacy links may contain relay credentials in a fragment. Keep a copy only
 * in the live page and remove just these parameters from the displayed URL. */
export function importRelayLink(href: string) {
  const clean = new URL(href);
  const fragment = new URLSearchParams(clean.hash.slice(1));
  if (!fragment.has('tlsRelay') && !fragment.has('relayToken')) return null;
  const url = fragment.get('tlsRelay') ?? '';
  const token = fragment.get('relayToken') ?? '';
  fragment.delete('tlsRelay');
  fragment.delete('relayToken');
  clean.hash = fragment.toString();
  return { url, token, cleanHref: clean.href };
}
