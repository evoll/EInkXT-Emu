import assert from 'node:assert/strict';
import { recoveryTag, failedReleaseAsset, visibleConsoleLines } from './console-filter.ts';

const lines = [
  '[1304]   Wait complete:  CMD_SOFT_RESET (0 ms)',
  '[1309]   Wait complete:  CMD_AUTO_WRITE_BW_RAM (5 ms)',
  '[1314]   Wait complete:  CMD_AUTO_WRITE_RED_RAM (5 ms)',
  '[1326]   Wait complete:  refresh (1 ms)',
  '[10044] [INF] [MEM] Free: 173636 bytes',
];
assert.deepEqual(visibleConsoleLines(lines, 'x4classic', 'ssd1677'), lines.slice(3));
assert.deepEqual(visibleConsoleLines(lines, 'x4classic', 'uc8279-68'), lines);
assert.deepEqual(visibleConsoleLines(lines, 'x4pro', 'ssd1677'), lines);
console.log('console-filter: only routine X4 Classic SSD1677 command waits are hidden');

const error = '[23179] [ERR] [HTTP] wolfSSL request failed: status -1: ';
const url = 'https://github.com/crosspoint-reader/crosspoint-reader/releases/download/2.1.0/crosspoint-2.1.0-x4pro.bin';
assert.equal(failedReleaseAsset(error + url)?.href, url);
assert.equal(failedReleaseAsset(error + 'https://github.com/owner/project/releases/download/v1.0/image.xota')?.file, 'image.xota');
for (const other of [url + '?token=x', url + '#more', url.replace('github.com', 'github.com.evil.test'),
                     url.replace('2.1.0', '..'), url.replace('bin', 'exe'), url.replace('https:', 'http:'),
                     url.replace('github.com', 'github.com@other.test')]) {
  assert.equal(failedReleaseAsset(error + other), null);
}
assert.equal(failedReleaseAsset(url), null);

const asset = failedReleaseAsset(error + url);
assert.equal(recoveryTag(asset, 'x4pro'), '2.1.0');
assert.equal(recoveryTag(asset, 'x4classic'), null);
assert.equal(recoveryTag({...asset, source: 'other/other'}, 'x4pro'), null);
assert.equal(recoveryTag({...asset, href: url.replace('/2.1.0/', '/2.2.0/')}, 'x4pro'), null);
