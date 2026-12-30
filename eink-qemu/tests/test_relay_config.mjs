import {test} from 'node:test';
import assert from 'node:assert/strict';
import {importRelayLink} from '../desktop/src/relay-config.ts';

test('legacy relay parameters are removed without changing other settings', () => {
    const input = new URL('https://example.org/emu/?wifi=on#other=a%2Bb');
    const fragment = new URLSearchParams(input.hash.slice(1));
    const token = 'secret-token-012345678901234567890123456789';
    fragment.append('tlsRelay', 'wss://relay.example/ws');
    fragment.append('relayToken', token);
    fragment.append('relayToken', 'duplicate-secret');
    input.hash = fragment.toString();
    const result = importRelayLink(input.href);
    assert.deepEqual(result, {url: 'wss://relay.example/ws', token,
        cleanHref: 'https://example.org/emu/?wifi=on#other=a%2Bb'});
    assert.equal(importRelayLink(result.cleanHref), null);
});

test('missing relay parameters are preserved as incomplete configuration, not credentials in the URL', () => {
    assert.deepEqual(importRelayLink('https://example.org/#relayToken=example-secret'),
        {url: '', token: 'example-secret', cleanHref: 'https://example.org/'});
    assert.equal(importRelayLink('https://example.org/#ordinary-anchor'), null);
});
