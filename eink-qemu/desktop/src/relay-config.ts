/** Called once when the web frontend loads. Only trusted deployment
 * configuration or an explicit link can enable a relay automatically. */
export function initialRelaySelection(hasBuiltin: boolean, hasImportedLink: boolean) {
  return {enabled: hasBuiltin || hasImportedLink, builtin: hasBuiltin && !hasImportedLink};
}

/** Browser autofill can populate password inputs even in a closed panel.
 * Custom credentials are used only when the relay is enabled. */
export function relayForBoot(wifi: boolean, enabled: boolean, url: string, token: string) {
  return wifi && enabled ? {url: url.trim(), token} : null;
}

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

/** Check the relay's authenticated upstream TCP connection without sending guest data. */
export async function testRelay(endpoint: string, token: string, signal: AbortSignal) {
  const url = new URL(endpoint);
  const local = location.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (!(url.protocol === 'wss:' || (local && url.protocol === 'ws:')) ||
      url.username || url.password || url.search || url.hash ||
      !/^[!-~]{32,256}$/.test(token) || token.startsWith('REPLACE_') || signal.aborted) {
    throw new Error('Invalid relay configuration');
  }
  await new Promise<void>((resolve, reject) => {
    const socket = new WebSocket(url.href);
    const fail = () => finish(false);
    const timer = setTimeout(fail, 12000);
    function finish(ok: boolean) {
      clearTimeout(timer);
      signal.removeEventListener('abort', fail);
      socket.onopen = socket.onmessage = socket.onerror = socket.onclose = null;
      socket.close();
      if (ok) resolve();
      else reject(new Error('Relay unavailable'));
    }
    signal.addEventListener('abort', fail, {once: true});
    socket.onopen = () => socket.send(JSON.stringify({host: 'api-prod.xteink.cc', token, flow: 1}));
    socket.onmessage = event => {
      try { finish(typeof event.data === 'string' && JSON.parse(event.data)?.ready === true); }
      catch { fail(); }
    };
    socket.onerror = socket.onclose = fail;
  });
}
