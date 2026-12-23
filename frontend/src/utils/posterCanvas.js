/* eslint-disable import/extensions -- TDesign's wildcard export requires the .js extension. */
import { Ecc, QrCode, QrSegment } from '@tdesign/uniapp/common/shared/qrcode/qrcodegen.js';
/* eslint-enable import/extensions */
import { currentProductName } from '@/services/productProfile';
import { alignRuby } from './rubyAligner';

const ink = '#162b24';
const paper = '#faf8f0';
const font = 'system-ui, sans-serif';
const serif = '"Box Rare Han", "Songti SC", "Noto Serif CJK SC", serif';
export const POSTER_WIDTH = 1080;
export const POSTER_HEIGHT = 1350;

export function shorten(value, limit) {
  const chars = Array.from(String(value || '').replace(/\s+/gu, ' ').trim());
  return chars.length > limit ? `${chars.slice(0, limit - 1).join('')}…` : chars.join('');
}

export function posterUrl(path, origin, base = import.meta.env.BASE_URL) {
  const host = new URL(origin);
  if (!['http:', 'https:'].includes(host.protocol)) return null;
  const url = new URL(`${base.replace(/\/$/u, '')}${path}`, host.origin);
  if (url.origin !== host.origin) return null;
  return url.href;
}

export function wordFields(word, spelling) {
  const title = shorten(word, 12);
  const ruby = alignRuby(title, spelling, [], !word || title !== word.trim());
  return {
    title,
    units: ruby.aligned && !ruby.units.some((unit) => unit.index < 0) ? ruby.units : [],
  };
}

function drawCode(ctx, url) {
  // Keep an integer scale and a quiet zone of at least four modules all around.
  const cells = QrCode.encodeSegments(QrSegment.makeSegments(url), Ecc.MEDIUM).getModules();
  const step = Math.floor(360 / (cells.length + 8));
  if (!step) throw new Error('链接过长');
  const inset = Math.floor((360 - cells.length * step) / 2);
  ctx.fillStyle = '#fff';
  ctx.fillRect(638, 908, 360, 360);
  ctx.fillStyle = '#101915';
  cells.forEach((row, y) => row.forEach((dark, x) => {
    if (dark) ctx.fillRect(638 + inset + x * step, 908 + inset + y * step, step, step);
  }));
}

function drawWord(ctx, { units, title }) {
  ctx.textAlign = 'center';
  const count = units.length || Array.from(title).length;
  const width = Math.min(205, 908 / count);
  const size = Math.min(176, Math.floor(width * 0.89));
  const face = `600 ${size}px ${serif}`;
  ctx.fillStyle = ink;
  if (!units.length) {
    ctx.font = face;
    ctx.fillText(title, 540, 520, 900);
    return;
  }
  units.forEach(({ char, syllable }, index) => {
    const x = 540 + (index - (units.length - 1) / 2) * width;
    ctx.font = `500 ${Math.min(44, Math.floor(size * 0.38))}px ${font}`;
    ctx.fillText(syllable, x, 520 - size, width - 7);
    ctx.font = face;
    ctx.fillText(char, x, 520, width);
  });
}

function drawComparison(ctx, { title, regions }, accent) {
  ctx.textAlign = 'left';
  ctx.font = `600 80px ${serif}`;
  ctx.fillText(title, 82, 256, 900);
  const height = Math.floor(515 / regions.length);
  regions.forEach(({ dialect, writing, spelling }, index) => {
    const y = 275 + height * index;
    ctx.fillStyle = accent;
    ctx.fillRect(82, y + 12, 916, 1);
    // The station accent can be very pale in dark mode. Keep text on paper legible.
    ctx.fillStyle = ink;
    ctx.font = `500 34px ${font}`;
    ctx.fillText(dialect, 82, y + height / 2 + 22, 305);
    ctx.font = `600 46px ${serif}`;
    ctx.fillText(writing, 414, y + height / 2 + 27, 257);
    ctx.font = `34px ${font}`;
    ctx.fillText(spelling, 693, y + height / 2 + 22, 305);
  });
}

function drawHeadline(ctx, fields) {
  drawWord(ctx, fields);
  ctx.font = `41px ${font}`;
  const gloss = Array.from(fields.gloss);
  [gloss.slice(0, 18), gloss.slice(18)].forEach((line, i) => {
    ctx.fillText(line.join(''), 540, 650 + i * 66, 894);
  });
}

function drawPlay(ctx) {
  ctx.fillStyle = ink;
  ctx.beginPath();
  ctx.arc(145, 1050, 61, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = paper;
  ctx.beginPath();
  ctx.moveTo(132, 1021);
  ctx.lineTo(178, 1050);
  ctx.lineTo(132, 1079);
  ctx.fill();
  ctx.fillStyle = ink;
  ctx.textAlign = 'left';
  ctx.font = `600 49px ${font}`;
  ctx.fillText('扫码听乡音', 235, 1067);
}

function drawRegion(ctx, region, accent) {
  ctx.fillStyle = paper;
  ctx.fillRect(82, 892, 507, 86);
  ctx.strokeStyle = accent;
  ctx.strokeRect(82, 892, 507, 86);
  ctx.strokeRect(87, 897, 497, 76);
  ctx.textAlign = 'left';
  ctx.fillStyle = ink;
  ctx.font = `24px ${font}`;
  ctx.fillText('发声人口音地区', 104, 925);
  ctx.font = `32px ${font}`;
  ctx.fillText(region, 104, 962, 459);
}

export function paintPoster(canvas, fields, accent = '#256347') {
  Object.assign(canvas, { width: POSTER_WIDTH, height: POSTER_HEIGHT });
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('无法绘制有声卡片');
  ctx.fillStyle = paper;
  ctx.fillRect(0, 0, 1080, 1350);
  ctx.fillStyle = accent;
  ctx.fillRect(82, 86, 10, 49);
  ctx.fillStyle = ink;
  ctx.font = `600 40px ${font}`;
  ctx.fillText(currentProductName(), 118, 126, 388);
  ctx.textAlign = 'right';
  ctx.font = `36px ${font}`;
  if (!fields.region) ctx.fillText(fields.dialect, 998, 126, 460);
  if (fields.regions) drawComparison(ctx, fields, accent);
  else drawHeadline(ctx, fields);

  // Decorative contours, not an invented waveform or a speaker portrait.
  ctx.fillStyle = accent;
  [0.09, 0.15, 0.24].forEach((opacity, i) => {
    const y = 800 + i * 70;
    ctx.globalAlpha = opacity;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.bezierCurveTo(492, y + 230, 636, y - 180, 1080, y + 8);
    ctx.lineTo(1080, 1350);
    ctx.lineTo(0, 1350);
    ctx.fill();
  });
  ctx.globalAlpha = 1;
  if (fields.waveform?.length) {
    ctx.fillStyle = ink;
    fields.waveform.forEach((level, index) => {
      const height = Math.max(2, level);
      ctx.fillRect(112 + index * 18, 808 - height / 2, 9, height);
    });
  }
  if (fields.region) drawRegion(ctx, fields.region, accent);
  ctx.fillStyle = ink;
  ctx.textAlign = 'left';
  if (fields.caption) {
    ctx.font = `600 54px ${font}`;
    ctx.fillText(fields.caption, 86, 1067, 508);
  } else {
    drawPlay(ctx);
  }
  ctx.font = `36px ${font}`;
  ctx.fillText('你那里怎么说？', 86, 1210);
  drawCode(ctx, fields.url);
}

export default function drawPoster(fields, element, accentColor) {
  const canvas = document.createElement('canvas');
  const accent = element && typeof getComputedStyle === 'function'
    ? getComputedStyle(element).getPropertyValue('--accent-color').trim()
    : '';
  paintPoster(canvas, fields, accent || accentColor || undefined);
  return canvas.toDataURL('image/png');
}
