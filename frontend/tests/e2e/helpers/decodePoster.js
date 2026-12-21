import { expect } from '@playwright/test';
import { PNG } from 'pngjs';
import jsQR from 'jsqr';
import { readFileSync } from 'node:fs';

export default function decode(file) {
  const { data, width, height } = PNG.sync.read(readFileSync(file));
  expect([width, height]).toEqual([1080, 1350]);
  // Scan the actual downloaded card without assuming a fixed QR position.
  const code = jsQR(new Uint8ClampedArray(data), width, height);
  expect(code, 'the downloaded poster must contain a readable QR code').not.toBeNull();
  return code.data;
}
