import {test} from 'node:test';
import assert from 'node:assert/strict';
import {importRelayLink, relayForBoot} from '../desktop/src/relay-config.ts';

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

test('autofill cannot opt a guest into the relay and Wi-Fi off never passes credentials', () => {
    const url = ' wss://relay.example/ws ', token = 'x'.repeat(32);
    for (const [endpoint, secret] of [['', token], [url, ''], [url, token]]) {
        assert.equal(relayForBoot(true, false, endpoint, secret), null);
        assert.equal(relayForBoot(false, true, endpoint, secret), null);
    }
    assert.deepEqual(relayForBoot(true, true, url, token), {url: url.trim(), token});
    assert.deepEqual(relayForBoot(true, true, '', token), {url: '', token});
});
