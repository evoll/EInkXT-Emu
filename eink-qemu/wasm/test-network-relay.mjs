import {after, test} from 'node:test';
import assert from 'node:assert/strict';
import {Readable} from 'node:stream';
import {createNetworkRelayServer, isPublicAddress} from './network-relay.mjs';

const token = 'relay-test-token';
const server = createNetworkRelayServer({token, origins: ['https://reader.example']});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
after(() => new Promise(resolve => server.close(resolve)));

test('public-address filter rejects local and special-use IPv4/IPv6 ranges', () => {
    for (const address of ['127.0.0.1', '10.2.3.4', '172.20.1.1', '192.168.1.1',
        '169.254.2.1', '::1', 'fd00::1', 'fe80::1', '::ffff:127.0.0.1']) {
        assert.equal(isPublicAddress(address), false, address);
    }
    for (const address of ['8.8.8.8', '1.1.1.1', '2606:4700:4700::1111']) {
        assert.equal(isPublicAddress(address), true, address);
    }
});

test('relay requires the bearer token and restricts browser origins', async () => {
    const url = `${base}/fetch?url=${encodeURIComponent('https://example.com/')}`;
    const missing = await fetch(url, {headers: {Origin: 'https://reader.example'}});
    assert.equal(missing.status, 401);
    assert.equal(missing.headers.get('access-control-allow-origin'), 'https://reader.example');
    const blocked = await fetch(url, {headers: {Origin: 'https://attacker.example'}});
    assert.equal(blocked.status, 403);
    assert.equal(blocked.headers.get('access-control-allow-origin'), null);
});

test('preflight permits only the download method and required headers', async () => {
    const response = await fetch(`${base}/downloads/fetch?url=x`, {method: 'OPTIONS', headers: {
        Origin: 'https://reader.example',
        'Access-Control-Request-Method': 'GET',
        'Access-Control-Request-Headers': 'authorization,range',
    }});
    assert.equal(response.status, 204);
    assert.match(response.headers.get('access-control-allow-headers'), /Authorization/);
    assert.match(response.headers.get('access-control-allow-methods'), /GET/);
});

test('relay rejects local targets before attempting a connection', async () => {
    const url = `${base}/fetch?url=${encodeURIComponent('http://127.0.0.1/admin')}`;
    const response = await fetch(url, {headers: {Authorization: `Bearer ${token}`}});
    assert.equal(response.status, 502);
    assert.match(await response.text(), /non-public address/);
});

test('relay forwards arbitrary public download URLs and streams the response', async () => {
    const calls = [];
    const fixture = createNetworkRelayServer({token, origins: ['https://reader.example'],
        remoteRequest: async (target, method, headers) => {
            calls.push({url: target.href, method, accept: headers.accept, range: headers.range});
            const body = method === 'HEAD' ? [] : ['firmware-', 'payload'];
            const response = Readable.from(body);
            response.statusCode = method === 'HEAD' ? 206 : 200;
            response.headers = {'content-type': 'application/octet-stream',
                'content-length': method === 'HEAD' ? '16' : '16',
                'content-range': method === 'HEAD' ? 'bytes 0-15/4096' : undefined};
            return response;
        }});
    await new Promise(resolve => fixture.listen(0, '127.0.0.1', resolve));
    const url = `http://127.0.0.1:${fixture.address().port}/fetch`;
    try {
        const target = 'https://updates.example/releases/latest.bin';
        const response = await fetch(`${url}?url=${encodeURIComponent(target)}`, {headers: {
            Authorization: `Bearer ${token}`, Origin: 'https://reader.example',
            Accept: 'application/octet-stream', Range: 'bytes=0-15',
        }});
        assert.equal(response.status, 200);
        assert.equal(await response.text(), 'firmware-payload');
        assert.deepEqual(calls[0], {url: target, method: 'GET',
            accept: 'application/octet-stream', range: 'bytes=0-15'});

        const head = await fetch(`${url}?url=${encodeURIComponent(target)}`, {method: 'HEAD',
            headers: {Authorization: `Bearer ${token}`, Origin: 'https://reader.example'}});
        assert.equal(head.status, 206);
        assert.equal(head.headers.get('content-range'), 'bytes 0-15/4096');
        assert.equal(calls[1].method, 'HEAD');
    } finally {
        await new Promise(resolve => fixture.close(resolve));
    }
});

test('public HTTPS fetch works through the relay when TEST_INTERNET=1',
    {skip: process.env.TEST_INTERNET !== '1', timeout: 45_000}, async () => {
        const url = `${base}/fetch?url=${encodeURIComponent('https://example.com/')}`;
        const response = await fetch(url, {headers: {Authorization: `Bearer ${token}`}});
        assert.equal(response.status, 200);
        assert.match(await response.text(), /Example Domain/i);
    });
