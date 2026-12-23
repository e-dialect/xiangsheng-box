import { test, expect } from '@playwright/test';

test('a second tab can save an orphan while cleanup opens IndexedDB', async ({ context, page }) => {
  // Serve the actual services without a running backend or a shared app profile.
  const origin = 'https://draft.test';
  await context.route(origin + '/**', (route) => {
    const name = new URL(route.request().url()).pathname.slice(1);
    if (!name) return route.fulfill({
      contentType: 'text/html',
      body: '<script type="importmap">{"imports":{"vue":"/vue"}}</script>',
    });
    if (!['vue', 'draftMaintenance', 'recordingDrafts', 'recordingDraftAudio',
      'session', 'guestDraftSession'].includes(name)) return route.abort();
    return route.fulfill({
      contentType: 'text/javascript',
      path: name === 'vue' ? 'node_modules/vue/dist/vue.esm-browser.prod.js' : 'src/services/' + name + '.js',
    });
  });
  await context.addInitScript(() => {
    window.uni = {
      getSystemInfoSync: () => ({ uniPlatform: 'web' }),
      getStorageInfoSync: () => ({ keys: Object.keys(localStorage) }),
      getStorageSync: (key) => localStorage.getItem(key) || '',
      setStorageSync: (key, value) => localStorage.setItem(key, value),
    };
  });
  const editor = await context.newPage();
  await Promise.all([page.goto(origin), editor.goto(origin)]);
  const audio = await page.evaluate(async () => {
    const { draftOwner } = await import('/guestDraftSession');
    const { persistDraftAudio } = await import('/recordingDraftAudio');
    const { default: planCleanup } = await import('/draftMaintenance');
    const owner = draftOwner();
    const stored = await persistDraftAudio({ path: 'blob:fixture', blob: new Blob(['voice']) },
      owner + ':old:' + (Date.now() - 90000000));
    const plan = await planCleanup(owner);
    if (plan.summary.files !== 1) throw new Error('expected one orphan');
    const open = indexedDB.open.bind(indexedDB);
    const paused = new Promise((resolve) => {
      indexedDB.open = (...args) => {
        const request = open(...args);
        request.addEventListener('success', (event) => {
          event.stopImmediatePropagation();
          window.resume = () => request.onsuccess();
          resolve();
        }, { once: true });
        return request;
      };
    });
    window.cleanup = plan.clean();
    await paused;
    return stored;
  });
  const id = await editor.evaluate(async (stored) => {
    const { saveRecordingDraft } = await import('/recordingDrafts');
    return (await saveRecordingDraft({ audio: { ...stored, path: 'blob:fixture' } })).id;
  }, audio);
  expect(await page.evaluate(() => { window.resume(); return window.cleanup; })).toBe(0);
  await editor.reload();
  expect(await editor.evaluate(async (draftId) => {
    const { restoreRecordingDraft } = await import('/recordingDrafts');
    const draft = await restoreRecordingDraft(draftId);
    return draft.audio.path && (await fetch(draft.audio.path)).text();
  }, id)).toBe('voice');
});
