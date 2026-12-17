import { execFileSync } from 'node:child_process';
import { mkdir, readdir, stat, writeFile } from 'node:fs/promises';
import { cpus } from 'node:os';
import { join, relative } from 'node:path';
import { chromium } from 'playwright';

const baseURL = process.env.E2E_BASE_URL || 'http://localhost:8181';
const viewport = { width: 390, height: 844 };
const output = 'test-results/h5-performance';
const keyword = process.env.PERF_SEARCH_TERM || '莆田';
const entryId = process.env.PERF_ENTRY_ID;
const expectAudio = process.env.PERF_EXPECT_AUDIO === '1';
const uploadFile = process.env.PERF_UPLOAD_FILE;
if (uploadFile && !process.env.PERF_STORAGE_STATE) {
  throw new Error('PERF_UPLOAD_FILE requires PERF_STORAGE_STATE for an isolated test account');
}

async function measureBuild(directory) {
  try {
    const entries = await readdir(directory, { recursive: true, withFileTypes: true });
    const files = await Promise.all(entries.filter((entry) => entry.isFile()).map(async (entry) => {
      const path = join(entry.parentPath, entry.name);
      return { path: relative(directory, path).replaceAll('\\', '/'), bytes: (await stat(path)).size };
    }));
    files.sort((a, b) => b.bytes - a.bytes || a.path.localeCompare(b.path));
    return {
      files: files.length,
      bytes: files.reduce((total, file) => total + file.bytes, 0),
      largestFiles: files.slice(0, 10),
    };
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

function firstPageResponse(page, endpoint) {
  return page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === 'GET'
      && url.pathname === endpoint && url.searchParams.get('page') === '1';
  });
}

const journeys = {
  listen: async (page, mark) => {
    const [response] = await Promise.all([
      firstPageResponse(page, '/recordings/'),
      (async () => {
        await page.goto('/');
        await page.getByRole('tab', { name: '推荐乡音', selected: true }).waitFor();
        await mark('homeVisible');
      })(),
    ]);
    await response.finished();
    await mark('feedResponseComplete');
    const feed = page.locator('[data-feed-state="normal"], [data-feed-state="empty"], [data-feed-state="error"]');
    await feed.waitFor();
    const state = await feed.getAttribute('data-feed-state');
    if (!response.ok() || state === 'error') {
      throw new Error(`Home feed failed (HTTP ${response.status()}, state ${state})`);
    }
    await mark(state === 'empty' ? 'feedEmptyVisible' : 'feedListVisible');
    const play = feed.getByRole('button', { name: /^播放真人录音/ }).first();
    if (expectAudio) await play.waitFor();
    if (await play.isVisible()) await mark('playControlVisible');
    if (expectAudio) {
      await page.evaluate(() => {
        const originalPlay = HTMLMediaElement.prototype.play;
        HTMLMediaElement.prototype.play = function measuredPlay(...args) {
          if (this instanceof HTMLAudioElement) {
            this.addEventListener('playing', () => {
              window.baselineAudioPlayingMs = performance.now();
            }, { once: true });
          }
          return originalPlay.apply(this, args);
        };
      });
      await mark('playClickStart');
      await play.click();
      await page.waitForFunction(() => window.baselineAudioPlayingMs !== undefined);
      return { playbackStartMs: await page.evaluate(() => window.baselineAudioPlayingMs) };
    }
  },
  search: async (page, mark) => {
    await page.goto('/pages/search');
    const input = page.getByRole('searchbox', { name: '写法、意思或读音' });
    await input.waitFor();
    await mark('inputVisible');
    await input.fill(keyword);
    await mark('submitStart');
    const [response] = await Promise.all([
      firstPageResponse(page, '/entries/'),
      page.getByRole('button', { name: '搜索', exact: true }).click(),
    ]);
    if (!response.ok()) throw new Error(`Search API returned ${response.status()}`);
    await page.locator('[data-search-state="summary"], [data-search-state="empty"]').waitFor();
    await mark('resultsVisible');
    return { searchQuery: new URL(response.url()).searchParams.get('search') };
  },
  entry: async (page, mark) => {
    await page.goto(`/pages/entries/details?id=${encodeURIComponent(entryId)}`);
    await page.locator('.entry-hero__title').waitFor();
    await mark('entryVisible');
  },
  record: async (page, mark) => {
    await page.goto('/pages/recordings/create');
    if (process.env.PERF_STORAGE_STATE) {
      const description = page.locator('textarea:visible').first();
      await description.waitFor();
      await mark('recordFormVisible');
      if (uploadFile) {
        await description.fill('H5 performance sample');
        const dialect = process.env.PERF_UPLOAD_DIALECT || '莆田';
        await page.getByRole('button', { name: '选择方言点', exact: true }).click();
        const selector = page.getByRole('dialog', { name: '选择方言点' });
        await selector.getByRole('textbox').fill(dialect);
        await page.locator('.dialect-selector__result').filter({
          has: page.getByText(dialect, { exact: true }),
        }).getByRole('button', { name: /就选这里|已选/ }).click();
        const [chooser] = await Promise.all([
          page.waitForEvent('filechooser'),
          page.getByText('选择本地录音', { exact: true }).click(),
        ]);
        await mark('fileSelected');
        await chooser.setFiles(uploadFile);
        await page.getByRole('button', { name: '试听录音', exact: true }).waitFor();
        await mark('audioPreviewReady');
        await page.getByRole('button', { name: '帮他人录，发声人已口头同意' }).click();
        await mark('uploadStart');
        await page.getByText('同意并提交审核', { exact: true }).click();
        await page.waitForURL(/\/pages\/recordings\/details\?id=\d+/).catch(async (error) => {
          const feedback = await page.locator('.record-draft-message, .field-error').allTextContents();
          throw new Error(`Recording submission did not finish: ${feedback.join(' ') || error.message}`);
        });
        await mark('uploadFeedback');
      }
    } else {
      await page.getByText('你刚才想录制乡音，验证身份后会回到原来的位置。').waitFor();
      await mark('loginPromptVisible');
    }
  },
};

async function sample(browser, name, journey) {
  const context = await browser.newContext({
    baseURL,
    viewport,
    reducedMotion: 'reduce',
    storageState: process.env.PERF_STORAGE_STATE,
  });
  try {
    await context.addInitScript(() => {
      const state = { lcpMs: null, cls: 0, longTaskBlockingMs: null };
      const observers = [];
      function observe(type, consume) {
        if (!PerformanceObserver.supportedEntryTypes.includes(type)) return;
        const observer = new PerformanceObserver((list) => list.getEntries().forEach(consume));
        observer.observe({ type, buffered: true });
        observers.push(() => observer.takeRecords().forEach(consume));
      }
      observe('largest-contentful-paint', (entry) => { state.lcpMs = entry.startTime; });
      let sessionStart;
      let lastShift;
      let sessionScore = 0;
      observe('layout-shift', (entry) => {
        if (entry.hadRecentInput) return;
        if (lastShift === undefined || entry.startTime - lastShift >= 1000
          || entry.startTime - sessionStart >= 5000) {
          sessionStart = entry.startTime;
          sessionScore = 0;
        }
        lastShift = entry.startTime;
        sessionScore += entry.value;
        state.cls = Math.max(state.cls, sessionScore);
      });
      if (PerformanceObserver.supportedEntryTypes.includes('longtask')) state.longTaskBlockingMs = 0;
      observe('longtask', (entry) => {
        state.longTaskBlockingMs += Math.max(0, entry.duration - 50);
      });
      window.readBaseline = () => {
        observers.forEach((flush) => flush());
        return state;
      };
    });
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const marksMs = {};
    const { searchQuery, ...extraMarks } = await journey(page, async (label) => {
      marksMs[label] = await page.evaluate(() => performance.now());
    }) || {};
    Object.assign(marksMs, extraMarks);
    if (name === 'search') marksMs.searchLatency = marksMs.resultsVisible - marksMs.submitStart;
    if (marksMs.playbackStartMs !== undefined) {
      marksMs.playbackLatency = marksMs.playbackStartMs - marksMs.playClickStart;
    }
    if (marksMs.uploadFeedback !== undefined) {
      marksMs.uploadLatency = marksMs.uploadFeedback - marksMs.uploadStart;
    }
    const observed = await page.evaluate(() => ({
      ...window.readBaseline(),
      fcpMs: performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? null,
      resources: performance.getEntriesByType('resource').map((resource) => {
        const url = new URL(resource.name);
        return {
          origin: url.origin,
          path: url.pathname,
          type: resource.initiatorType,
          startMs: resource.startTime,
          durationMs: resource.duration,
          // Cross-origin requests without Timing-Allow-Origin expose zero here.
          transferBytes: resource.transferSize,
        };
      }),
    }));
    return { name, marksMs, searchQuery, ...observed };
  } finally {
    await context.close();
  }
}

function summarize(samples) {
  const series = new Map();
  for (const { name, marksMs, fcpMs, lcpMs, cls, longTaskBlockingMs } of samples) {
    for (const [label, value] of Object.entries({ ...marksMs, fcpMs, lcpMs, cls, longTaskBlockingMs })) {
      if (value === null) continue;
      const key = `${name}.${label}`;
      if (!series.has(key)) series.set(key, []);
      series.get(key).push(value);
    }
  }
  return Object.fromEntries(Array.from(series, ([key, values]) => {
    values.sort((a, b) => a - b);
    const middle = Math.floor(values.length / 2);
    const median = values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2;
    return [key, { count: values.length, min: values[0], median, max: values.at(-1) }];
  }));
}

const browser = await chromium.launch({
  executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
});
const report = {
  commit: execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim(),
  browser: browser.version(),
  node: process.version,
  platform: process.platform,
  cpu: cpus()[0]?.model,
  origin: new URL(baseURL).origin,
  viewport,
  cache: 'fresh Chromium context per sample',
  network: 'unthrottled',
  builds: {
    h5: await measureBuild(process.env.PERF_H5_DIST || 'dist/build/h5'),
    mpWeixin: await measureBuild(process.env.PERF_MP_WEIXIN_DIST || 'dist/build/mp-weixin'),
  },
  samples: [],
  skipped: entryId ? [] : [{ name: 'entry', reason: 'PERF_ENTRY_ID is unset' }],
  failures: [],
};
try {
  for (let run = 1; run <= 3; run += 1) {
    for (const [name, journey] of Object.entries(journeys)) {
      if (name === 'entry' && !entryId) continue;
      try {
        report.samples.push({ run, ...await sample(browser, name, journey) });
      } catch (error) {
        report.failures.push({ run, name, message: error.message });
      }
    }
  }
} finally {
  await browser.close();
}
report.summary = summarize(report.samples);
await mkdir(output, { recursive: true });
await writeFile(`${output}/baseline.json`, `${JSON.stringify(report, null, 2)}\n`);
console.log(`Wrote ${output}/baseline.json (${report.samples.length} samples, ${report.failures.length} failures)`);
if (report.failures.length) process.exitCode = 1;
