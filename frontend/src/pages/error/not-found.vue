<template>
  <PageShell
    title="页面走丢了"
    :show-back="false"
  >
    <view class="not-found-card">
      <view class="status-row">
        <view
          class="status-code"
          aria-hidden="true"
        >
          404
        </view>
        <view class="status-copy">
          <view class="eyebrow">
            路径暂时中断
          </view>
          <view class="title">
            找不到这个页面
          </view>
        </view>
      </view>

      <view
        class="description"
        role="status"
      >
        {{ recoveryMessage || '链接可能已过期。试试查词，或回到首页听乡音。' }}
      </view>

      <view
        v-if="requestedPath"
        class="attempted-path"
        role="note"
        aria-label="刚才访问的路径"
      >
        <view class="path-label">
          刚才访问
        </view>
        <text class="path-value">
          {{ requestedPath }}
        </text>
      </view>

      <view class="recovery-panel">
        <view
          class="recovery-mark"
          aria-hidden="true"
        />
        <view class="recovery-copy">
          <view class="recovery-title">
            从熟悉的地方重新开始
          </view>
          <view class="recovery-description">
            回到首页后，可以继续听乡音、查词条或录下会说的方言。
          </view>
        </view>
      </view>

      <BaseButton
        v-if="legacyWord"
        block
        :loading="locating"
        text="查找对应的公开词条"
        @click="findWord"
      />
      <BaseButton
        v-if="recoveryTool"
        block
        :text="recoveryTool === 'pinyin' ? '打开本站拼音方案' : '打开本站地方题集'"
        @click="openTool"
      />
      <BaseButton
        block
        variant="ghost"
        text="查找词条"
        @click="search"
      />
      <BaseButton
        block
        size="large"
        text="回到首页"
        aria-label="返回首页"
        @click="goHome"
      />
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import PageShell from '@/components/PageShell.vue';
import { productProfile } from '@/services/productProfile';
import {
  goEntryDetail, goHome, goSearch, openPage,
} from '@/services/navigation';
import { ROUTES } from '@/routers/pages';
import rawRequest from '@/utils/rawRequest';

const NOT_FOUND_ROUTE = ROUTES.notFound;
const legacyTools = new Map([['/pinyin', 'pinyin'], ['/PuxianExam', 'quiz']]);

function decodePath(value) {
  try {
    return decodeURIComponent(value);
  } catch (error) {
    return value;
  }
}

function pathnameOnly(value) {
  const raw = decodePath(String(value || '').trim());
  if (!raw) return '';
  const withoutQuery = raw.split(/[?#]/)[0];
  return withoutQuery.replace(/^https?:\/\/[^/]+/i, '') || '/';
}

export default {
  name: 'NotFoundPage',
  components: { BaseButton, PageShell },
  data() {
    return {
      requestedPath: '', mobileWord: '', locating: false, lookupNotice: '', generation: 0,
    };
  },
  computed: {
    legacyWord() {
      if (productProfile.key !== 'pxm') return '';
      if (this.requestedPath === '/pages/words/details') return this.mobileWord;
      return /^\/words\/([1-9][0-9]{0,18})\/?$/u.exec(this.requestedPath)?.[1] || '';
    },
    recoveryMessage() {
      if (productProfile.key !== 'pxm') return '';
      if (this.legacyWord) return this.lookupNotice || '这是旧版词条链接，可以查找它在本站的公开词条。';
      if (/^\/(?:pages\/)?articles(?:\/|$)/u.test(this.requestedPath)) return '旧版文章链接暂未接入。';
      if (['/music', '/pages/music'].includes(this.requestedPath)) return '本站已停止提供旧版音乐。';
      return '';
    },
    recoveryTool() {
      if (productProfile.key !== 'pxm' || !productProfile.local_tools_dialect) return '';
      const tool = legacyTools.get(this.requestedPath);
      return productProfile.enabled_tools.includes(tool) ? tool : '';
    },
  },
  onLoad(query = {}) {
    this.requestedPath = this.resolveRequestedPath(query);
    this.mobileWord = typeof query.legacyWord === 'string' && /^[1-9][0-9]{0,18}$/u.test(query.legacyWord)
      ? query.legacyWord : '';
  },
  onHide() {
    this.cancelLookup();
  },
  onUnload() {
    this.cancelLookup();
  },
  methods: {
    cancelLookup() {
      this.generation += 1;
      this.locating = false;
    },
    async findWord() {
      const source = this.legacyWord;
      if (!source || this.locating) return;
      this.locating = true;
      this.lookupNotice = '';
      const { generation } = this;
      try {
        const result = await rawRequest.get(`/entries/from-hinghwa/${source}/`, null, {
          auth: false, visitor: false, loading: false,
        });
        if (generation !== this.generation || source !== this.legacyWord) return;
        if (Number.isSafeInteger(result?.id) && result.id > 0) {
          goEntryDetail(result.id, { replace: true, standalone: true });
          return;
        }
      } catch (error) {
        if (generation !== this.generation || source !== this.legacyWord) return;
      } finally {
        if (generation === this.generation) this.locating = false;
      }
      this.lookupNotice = '暂时找不到对应的公开词条。可以重试或按词面查找。';
    },
    openTool() {
      if (this.recoveryTool) {
        openPage(ROUTES.phonologyFilter, {
          dialect: productProfile.local_tools_dialect, tool: this.recoveryTool,
        }, { replace: true });
      }
    },
    search() { goSearch(); },
    resolveRequestedPath(query = {}) {
      const explicitPath = query.path || query.from;
      const navigationState = typeof window !== 'undefined'
        ? window.history?.state
        : null;
      const historyPath = navigationState?.replaced === false
        ? navigationState.back
        : '';
      const path = pathnameOnly(explicitPath || historyPath);
      return path === NOT_FOUND_ROUTE ? '' : path;
    },
    goHome: () => goHome(),
  },
};
</script>

<style scoped>
.not-found-card {
  max-width: 640rpx;
  margin: var(--space-5) auto 0;
  padding: var(--space-5);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.status-row,
.recovery-panel {
  display: flex;
  align-items: center;
}

.status-row {
  gap: var(--space-3);
}

.status-code {
  display: flex;
  width: 112rpx;
  height: 112rpx;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--accent-color);
  border-radius: 50%;
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-lg);
  font-weight: 900;
  letter-spacing: 0.04em;
}

.status-copy,
.recovery-copy {
  min-width: 0;
  flex: 1;
}

.eyebrow,
.path-label {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: 0.1em;
}

.title {
  margin-top: var(--space-1);
  color: var(--text-color);
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 900;
  line-height: 1.35;
}

.description,
.recovery-description {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.7;
}

.description {
  margin-top: var(--space-4);
}

.attempted-path {
  margin-top: var(--space-4);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.path-value {
  display: block;
  margin-top: var(--space-1);
  color: var(--muted-color);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: var(--font-size-xs);
  line-height: 1.6;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.recovery-panel {
  gap: var(--space-2);
  margin: var(--space-4) 0;
  padding-top: var(--space-4);
  border-top: 1px solid var(--border-color);
}

.recovery-mark {
  width: 12rpx;
  height: 12rpx;
  flex: 0 0 auto;
  border-radius: 50%;
  background: var(--accent-color);
}

.recovery-title {
  color: var(--text-color);
  font-size: var(--font-size-sm);
  font-weight: 800;
}

.recovery-description {
  margin-top: var(--space-1);
}

@media (max-width: 360px) {
  .not-found-card {
    padding: var(--space-4);
  }

  .status-code {
    width: 96rpx;
    height: 96rpx;
  }
}
</style>
