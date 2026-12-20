/* Authenticated HTTP(S) download relay for browser WASM builds. */
import {timingSafeEqual} from 'node:crypto';
import {lookup as dnsLookup} from 'node:dns/promises';
import {createServer as createHttpServer, request as httpRequest} from 'node:http';
import {BlockList, isIP} from 'node:net';
import {resolve} from 'node:path';
import {request as httpsRequest} from 'node:https';
import {pathToFileURL} from 'node:url';

const MAX_URL = 8192;
const MAX_BYTES = 64 * 1024 * 1024;
const MAX_REDIRECTS = 5;
const TIMEOUT_MS = 30_000;
const v4Blocked = new BlockList();
for (const [network, prefix] of [
    ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8],
    ['169.254.0.0', 16], ['172.16.0.0', 12], ['192.0.0.0', 24], ['192.0.2.0', 24],
    ['192.88.99.0', 24], ['192.168.0.0', 16], ['198.18.0.0', 15], ['198.51.100.0', 24],
    ['203.0.113.0', 24], ['224.0.0.0', 4], ['240.0.0.0', 4],
]) v4Blocked.addSubnet(network, prefix, 'ipv4');

const v6Blocked = new BlockList();
for (const [network, prefix] of [
    ['::', 128], ['::1', 128], ['64:ff9b::', 96], ['64:ff9b:1::', 48],
    ['100::', 64], ['2001:db8::', 32], ['fc00::', 7], ['fe80::', 10], ['ff00::', 8],
]) v6Blocked.addSubnet(network, prefix, 'ipv6');

export function isPublicAddress(address) {
    if (address.startsWith('::ffff:')) {
        const mapped = address.slice(7);
        if (isIP(mapped) === 4) return !v4Blocked.check(mapped, 'ipv4');
    }
    const family = isIP(address);
    if (family === 4) return !v4Blocked.check(address, 'ipv4');
    // Public IPv6 unicast is within 2000::/3. Reject special-use ranges too.
    return family === 6 && /^[23]/i.test(address) &&
        !v6Blocked.check(address, 'ipv6');
}

function parseTarget(value) {
    if (typeof value !== 'string' || value.length > MAX_URL) throw new Error('Invalid target URL');
    const target = new URL(value);
    if (!['http:', 'https:'].includes(target.protocol) || target.username || target.password ||
        target.hash || (target.port && target.port !==
            (target.protocol === 'https:' ? '443' : '80'))) {
        throw new Error('Only public HTTP and HTTPS download URLs are supported');
    }
    return target;
}

function authorized(received, expected) {
    if (!expected) return false;
    const a = Buffer.from(received || '');
    const b = Buffer.from(`Bearer ${expected}`);
    return a.length === b.length && timingSafeEqual(a, b);
}

async function publicAddresses(hostname, resolver) {
    const family = isIP(hostname);
    const addresses = family ? [{address: hostname, family}] :
        await resolver(hostname, {all: true, verbatim: true});
    if (!addresses.length || addresses.some(item => !isPublicAddress(item.address))) {
        throw new Error('Target resolves to a non-public address');
    }
    return addresses;
}

async function requestRemote(target, method, headers, resolver, redirects = 0) {
    const addresses = await publicAddresses(target.hostname, resolver);
    return new Promise((resolve, reject) => {
        const transport = target.protocol === 'https:' ? httpsRequest : httpRequest;
        const pinnedLookup = (_hostname, options, callback) => {
            if (options?.all) callback(null, addresses);
            else callback(null, addresses[0].address, addresses[0].family);
        };
        const req = transport({
            hostname: target.hostname,
            port: target.port || (target.protocol === 'https:' ? 443 : 80),
            method,
            path: `${target.pathname}${target.search}`,
            headers,
            lookup: pinnedLookup,
            servername: isIP(target.hostname) ? undefined : target.hostname,
        }, response => {
            const status = response.statusCode || 502;
            const location = response.headers.location;
            if ([301, 302, 303, 307, 308].includes(status) && location) {
                response.resume();
                if (redirects >= MAX_REDIRECTS) {
                    reject(new Error('Too many upstream redirects'));
                    return;
                }
                let next;
                try { next = parseTarget(new URL(location, target).href); }
                catch (error) { reject(error); return; }
                requestRemote(next, method, headers, resolver, redirects + 1).then(resolve, reject);
                return;
            }
            resolve(response);
        });
        req.setTimeout(TIMEOUT_MS, () => req.destroy(new Error('Upstream request timed out')));
        req.once('error', reject);
        req.end();
    });
}

function corsHeaders(origin, origins) {
    const headers = {Vary: 'Origin'};
    if (origins.includes('*')) headers['Access-Control-Allow-Origin'] = '*';
    else if (origin && origins.includes(origin)) headers['Access-Control-Allow-Origin'] = origin;
    headers['Access-Control-Allow-Methods'] = 'GET, HEAD, OPTIONS';
    headers['Access-Control-Allow-Headers'] = 'Authorization, Accept, Range';
    headers['Access-Control-Expose-Headers'] =
        'Accept-Ranges, Content-Length, Content-Range, Content-Type, ETag, Last-Modified';
    headers['Access-Control-Max-Age'] = '600';
    return headers;
}

export function createNetworkRelayServer({token, origins = ['https://evoll.github.io',
    'http://127.0.0.1:8000', 'http://localhost:8000'], resolver = dnsLookup,
    remoteRequest = requestRemote, maxBytes = MAX_BYTES} = {}) {
    if (!token || typeof token !== 'string') throw new Error('A non-empty relay token is required');
    const allowedOrigins = Array.isArray(origins) ? origins : [origins];
    return createHttpServer(async (req, res) => {
        let endpoint;
        try { endpoint = new URL(req.url || '/', 'http://relay.invalid'); }
        catch { endpoint = null; }
        const isFetchEndpoint = endpoint && /(?:^|\/)fetch$/.test(endpoint.pathname);
        const origin = req.headers.origin || '';
        const allowed = !origin || allowedOrigins.includes('*') || allowedOrigins.includes(origin);
        const cors = corsHeaders(origin, allowedOrigins);
        if (allowed && cors['Access-Control-Allow-Origin']) {
            for (const [name, value] of Object.entries(cors)) res.setHeader(name, value);
        }
        if (!allowed) {
            res.writeHead(403, {'Content-Type': 'text/plain; charset=utf-8'}).end('Origin not allowed');
            return;
        }
        if (req.method === 'OPTIONS' && isFetchEndpoint) {
            res.writeHead(204).end();
            return;
        }
        if (!['GET', 'HEAD'].includes(req.method) || !isFetchEndpoint) {
            res.writeHead(404, {'Content-Type': 'text/plain; charset=utf-8'}).end('Not found');
            return;
        }
        if (!authorized(req.headers.authorization, token)) {
            res.writeHead(401, {'Content-Type': 'text/plain; charset=utf-8'}).end('Relay authorization required');
            return;
        }
        let target;
        try {
            target = parseTarget(endpoint.searchParams.get('url'));
        } catch (error) {
            res.writeHead(400, {'Content-Type': 'text/plain; charset=utf-8'}).end(error.message);
            return;
        }
        const headers = {};
        for (const name of ['accept', 'range']) {
            if (typeof req.headers[name] === 'string') headers[name] = req.headers[name];
        }
        let upstream;
        try { upstream = await remoteRequest(target, req.method, headers, resolver); }
        catch (error) {
            if (!res.headersSent) res.writeHead(502, {'Content-Type': 'text/plain; charset=utf-8'});
            res.end(`Upstream request failed: ${error.message}`);
            return;
        }
        const status = upstream.statusCode || 502;
        if ((upstream.headers['content-length'] && Number(upstream.headers['content-length']) > maxBytes) ||
            status === 206 && Number(upstream.headers['content-range']?.match(/\/(\d+)$/)?.[1]) > maxBytes) {
            upstream.destroy();
            res.writeHead(413, {'Content-Type': 'text/plain; charset=utf-8'}).end('Download exceeds relay limit');
            return;
        }
        const responseHeaders = {'Cache-Control': 'no-store'};
        for (const name of ['accept-ranges', 'content-length', 'content-range', 'content-type',
            'etag', 'last-modified']) {
            const value = upstream.headers[name];
            if (typeof value === 'string' && !/[\r\n]/.test(value)) responseHeaders[name] = value;
        }
        res.writeHead(status, responseHeaders);
        if (req.method === 'HEAD' || [204, 304].includes(status)) {
            upstream.resume();
            res.end();
            return;
        }
        let bytes = 0;
        upstream.on('data', chunk => {
            bytes += chunk.length;
            if (bytes > maxBytes) {
                upstream.destroy(new Error('Download exceeds relay limit'));
                res.destroy();
            }
        });
        res.on('close', () => { if (!res.writableEnded) upstream.destroy(); });
        upstream.once('error', () => { if (!res.destroyed) res.destroy(); });
        upstream.pipe(res);
    });
}

if (pathToFileURL(resolve(process.argv[1] || '')).href === import.meta.url) {
    const token = process.env.WIFI_RELAY_TOKEN;
    if (!token) {
        console.error('Set WIFI_RELAY_TOKEN to a private, random token before starting the relay.');
        process.exitCode = 2;
    } else {
        const origins = (process.env.WIFI_RELAY_ORIGINS ||
            'https://evoll.github.io,http://127.0.0.1:8000,http://localhost:8000')
            .split(',').map(value => value.trim()).filter(Boolean);
        const host = process.env.WIFI_RELAY_BIND || '127.0.0.1';
        const port = Number(process.env.WIFI_RELAY_PORT || 8788);
        const server = createNetworkRelayServer({token, origins});
        server.listen(port, host, () => console.log(`WASM download relay listening on http://${host}:${port}`));
        for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close());
    }
}
