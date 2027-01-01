import {test} from 'node:test';
import assert from 'node:assert/strict';
import {initialRelaySelection, importRelayLink, relayForBoot, testRelay} from '../desktop/src/relay-config.ts';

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

test('relay test waits for authenticated target readiness and releases the socket', async t => {
    const sockets = [];
    const originals = {location: globalThis.location, WebSocket: globalThis.WebSocket};
    t.after(() => Object.assign(globalThis, originals));
    globalThis.location = {protocol: 'https:'};
    globalThis.WebSocket = class {
        constructor(url) { this.url = url; sockets.push(this); }
        send(data) { this.request = JSON.parse(data); }
        close() { this.closed = true; }
    };
    const controller = new AbortController();
    const probe = (url = 'wss://relay.test/relay') => testRelay(url, 'a'.repeat(64), controller.signal);
    await assert.rejects(probe('ws://127.0.0.1/'));
    await assert.rejects(probe('wss://relay.test/?token=leak'));
    assert.equal(sockets.length, 0);
    const ok = probe();
    sockets[0].onopen();
    assert.equal(sockets[0].request.host, 'api-prod.xteink.cc');
    sockets[0].onmessage({data: '{"ready":true,"flow":1}'});
    await ok;
    assert.ok(sockets[0].closed);
    const failed = probe();
    sockets[1].onmessage({data: '{"ready":false}'});
    await assert.rejects(failed);
    const cancelled = probe();
    controller.abort();
    await assert.rejects(cancelled);
    assert.ok(sockets[2].closed);
});

test('web defaults to an available managed or bundled relay, preserving link priority', () => {
    assert.deepEqual(initialRelaySelection(true, false), {enabled: true, builtin: true});
    assert.deepEqual(initialRelaySelection(false, false), {enabled: false, builtin: false});
    for (const available of [false, true]) {
        assert.deepEqual(initialRelaySelection(available, true), {enabled: true, builtin: false});
    }
});
