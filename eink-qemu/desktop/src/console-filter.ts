import type { Settings } from './types';

/** Hide routine SSD1677 command waits from the visible X4 Classic console.
 * The caller must still feed the original lines to readiness and diagnostics. */
export function visibleConsoleLines(lines: string[], machine: Machine | null, panel: Settings['panel']): string[] {
  if (machine !== 'x4classic' || panel !== 'ssd1677') return lines;
  return lines.filter(line => !/^\[\d+\]\s+Wait complete:\s+(?:CMD_SOFT_RESET|CMD_AUTO_WRITE_BW_RAM|CMD_AUTO_WRITE_RED_RAM)\b/.test(line));
}

/** Treat all guest output as untrusted. Never open a URL automatically. */
export function failedReleaseAsset(line: string) {
  if (line.length > 1024) return null;
  const match = /\[HTTP\] wolfSSL request failed: status -1: https:\/\/github\.com\/([a-z0-9-]{1,39})\/([a-z0-9_][a-z0-9_.-]{0,99})\/releases\/download\/([a-z0-9_][a-z0-9_.-]{0,99})\/([a-z0-9_][a-z0-9_.-]{0,180}\.(?:bin|xota))\s*$/i.exec(line);
  if (!match) return null;
  const [, owner, repo, tag, file] = match;
  const source = owner + '/' + repo;
  return {source, file, href: 'https://github.com/' + source + '/releases/download/' + tag + '/' + file};
}

export function recoveryTag(asset: {source: string; file: string; href: string}, machine: Machine | null) {
  if (!machine || asset.source !== 'crosspoint-reader/crosspoint-reader') return null;
  const match = /^crosspoint-([0-9]+\.[0-9]+\.[0-9]+)-(x4pro|x4classic|x4|x3)\.bin$/.exec(asset.file);
  if (!match || match[2] !== machine) return null;
  const tag = match[1];
  return asset.href === 'https://github.com/' + asset.source + '/releases/download/' + tag + '/' + asset.file ? tag : null;
}
