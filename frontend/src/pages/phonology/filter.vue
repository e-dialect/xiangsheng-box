<template>
  <PageShell :title="pageTitle">
    <view class="tools-wrap">
      <view class="tools-selector">
        <view class="tools-selector__current">
          <text class="tools-caption">
            当前方言
          </text>
          <text class="tools-region">
            {{ currentDialect?.name || dialect || '请先选择' }}
          </text>
        </view>
        <BaseButton
          class="tools-selector__action"
          size="small"
          variant="ghost"
          :text="selectorVisible ? '收起方言' : '选择方言'"
          :aria-expanded="String(selectorVisible)"
          :loading="catalogLoading"
          @click="openSelector"
        />
      </view>
      <view
        v-if="selectorVisible"
        class="tools-panel"
      >
        <DialectTreeFilterBar
          :model-value="browsePrefix"
          :dialects="dialects"
          label="选择查音方言"
          @update:model-value="browseDialect"
        />
        <BaseButton
          v-if="browsedDialect"
          size="small"
          :text="`查看${browsedDialect.name}资料`"
          @click="selectDialect(browsedDialect)"
        />
        <EmptyState
          v-if="!dialects.length"
          title="当前站点暂无方言可选"
        />
      </view>
      <EmptyState
        v-if="catalogError && !selectorVisible"
        title="无法加载方言目录"
        action-text="重试"
        @action="openSelector"
      />

      <view
        v-if="tools.length && tool"
        class="tools-nav"
      >
        <BaseButton
          v-for="item in tools"
          :key="item.id"
          size="small"
          :variant="tool === item.id ? 'primary' : 'ghost'"
          :text="item.label"
          @click="tool = item.id"
        />
      </view>

      <BaseLoading
        v-if="loading"
        text="正在加载地方资料…"
      />
      <EmptyState
        v-else-if="error"
        title="无法加载地方资料"
        description="请检查网络后重试。"
        action-text="重试"
        @action="refresh"
      />
      <EmptyState
        v-else-if="!material || !toolEnabled"
        :title="missingTitle"
        :description="missingDescription"
      />
      <view
        v-else
        class="tools-panel"
      >
        <text
          class="tools-title"
        >
          {{ displayMaterial.title }}
        </text>
        <MaterialSource
          v-if="tool !== 'pinyin'"
          :material="displayMaterial"
        />
        <PinyinGuide
          v-if="tool === 'pinyin'"
          ref="guide"
          :key="`${dialect}:${material.version}`"
          :sections="material.content.sections"
          :sound-rows="material.content.sound_rows"
          :city-guide="cityGuide"
          :local-reference="localReference"
        />
        <SoundLookup
          v-else-if="tool === 'sounds'"
          ref="sounds"
          :key="`${dialect}:${material.version}`"
          :rows="material.content.sound_rows"
          :initial-selection="soundSelection"
          :dialect="dialect"
        />
        <template v-else-if="tool === 'quiz'">
          <LocalQuiz
            :key="`${dialect}:${material.version}`"
            :questions="material.content.questions"
          />
          <BaseButton
            v-if="canShare"
            class="tools-share"
            size="small"
            variant="ghost"
            :open-type="nativeMiniShare ? 'share' : ''"
            toolbar
            icon="share"
            title="分享这组题"
            aria-label="分享这组题"
            @click="shareQuiz"
          />
        </template>
        <MaterialSource
          v-if="tool === 'pinyin'"
          :material="displayMaterial"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import EmptyState from '@/components/EmptyState.vue';
import LocalQuiz from '@/components/localtools/LocalQuiz.vue';
import MaterialSource from '@/components/localtools/MaterialSource.vue';
import PinyinGuide from '@/components/localtools/PinyinGuide.vue';
import SoundLookup from '@/components/localtools/SoundLookup.vue';
import PageShell from '@/components/PageShell.vue';
import { pinyinAudioBase } from '@/const/runtimeConfig';
import { CITY_DIALECT } from '@/utils/cityReading';
import { listAllDialects } from '@/services/guantou';
import {
  loadLocalMaterials, quizShareMessage, readLocalParam, readSoundSelection, resolveLocalDialect,
} from '@/services/localTools';
import {
  hasShareTarget, sharePage, showWechatShareMenu, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';
import { ROUTES } from '@/services/navigation';
import { nativePageShareMessage, publicPageShareMessage } from '@/services/contentShare';
import * as platform from '@/services/platform';
import { browsingCode } from '@/services/dialectCapabilities';
import { isHinghwaDialect } from '@/utils/dialectTree';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import { productProfile } from '@/services/productProfile';
import { resolveSessionUserId } from '@/services/session';
import { observeSharedOpen } from '@/services/shareObservation';
import { getUserInfo } from '@/services/user';

function hasNativeMiniShare() {
  return Boolean(
    ('canUseNativeMiniProgramShare' in platform && platform.canUseNativeMiniProgramShare?.())
    || ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
    || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.()),
  );
}

export default {
  components: {
    BaseButton,
    BaseLoading,
    DialectTreeFilterBar,
    EmptyState,
    LocalQuiz,
    MaterialSource,
    PageShell,
    PinyinGuide,
    SoundLookup,
  },
  data() {
    return {
      tool: '',
      soundSelection: {},
      routeDialect: '',
      selectedDialect: '',
      profileDialect: '',
      quizVersion: '',
      loading: true,
      error: false,
      generation: 0,
      currentDialect: null,
      packs: {},
      quizUnavailable: false,
      selectorVisible: false,
      browsePrefix: '',
      catalogLoading: false,
      catalogError: false,
      dialects: [],
      userId: '',
    };
  },
  computed: {
    nativeMiniShare() {
      return hasNativeMiniShare();
    },
    browsedDialect() {
      return this.dialects.find((dialect) => dialect.qualified_code === this.browsePrefix);
    },
    tools() {
      const modes = [];
      if (this.packs.pinyin?.content?.sound_rows?.length) {
        modes.push({ id: 'sounds', label: '按声韵调找字' });
      }
      if (this.packs.pinyin) modes.push({ id: 'pinyin', label: '拼音方案' });
      if (this.packs.quiz && this.tool === 'quiz') modes.push({ id: 'quiz', label: '口音挑战' });
      return modes;
    },
    toolEnabled() {
      return this.tools.some(({ id }) => id === this.tool);
    },
    pageTitle() {
      return this.tools.find(({ id }) => id === this.tool)?.label || '按声韵调找字';
    },
    dialect() {
      return resolveLocalDialect({
        chosen: this.selectedDialect,
        shared: this.quizVersion ? this.routeDialect : '',
        profile: this.profileDialect,
        route: this.routeDialect,
      });
    },
    material() {
      if (!this.toolEnabled) return null;
      if (this.tool === 'sounds') {
        const guide = this.packs.pinyin;
        return guide?.content?.sound_rows?.length ? guide : null;
      }
      if (this.tool === 'quiz') {
        const { quiz } = this.packs;
        if (this.quizUnavailable) return null;
        if (!Array.isArray(quiz?.content?.questions) || !quiz.content.questions.length) return null;
      }
      return this.packs[this.tool];
    },
    cityGuide() {
      const guide = this.packs.pinyin;
      const code = this.currentDialect?.qualified_code;
      return guide?.version === 'putian-city-reference-3' && isHinghwaDialect(code)
        && (code === '闽.莆仙' || code === CITY_DIALECT || guide.reference_for === CITY_DIALECT);
    },
    localReference() {
      return this.cityGuide && (isHinghwaDialect(productProfile.default_dialect)
        || Boolean(pinyinAudioBase()));
    },
    displayMaterial() {
      const { material } = this;
      if (!material || !['pinyin', 'sounds', 'quiz'].includes(this.tool)) return material;
      const modernName = (text = '') => text.replace(/(?:莆仙)?乡音社(?:旧版)?拼音(?:方案)?/gu, '莆仙话拼音');
      return {
        ...material,
        title: this.cityGuide && this.tool !== 'quiz' ? '莆仙话拼音' : modernName(material.title),
        source: modernName(material.source),
      };
    },
    shareMessage() {
      if (this.tool === 'quiz') {
        return quizShareMessage(this.currentDialect?.qualified_code, this.material);
      }
      if (['pinyin', 'sounds'].includes(this.tool)) {
        return publicPageShareMessage(ROUTES.phonologyFilter, { tool: this.tool }, this);
      }
      return null;
    },
    canShare() {
      return Boolean(this.shareMessage && hasShareTarget());
    },
    missingTitle() {
      if (!this.dialect) return '先选择一种方言';
      if (this.tool === 'quiz' && this.quizUnavailable) return '分享的这组题暂不可用';
      if (this.tool === 'quiz' && this.packs.quiz) return '这组题暂时没有可作答的题目';
      if (this.tool === 'sounds') return '当前方言暂无可按声韵调查找的例字';
      const label = this.tool === 'quiz' ? '口音挑战' : '拼音方案';
      return `当前方言暂无发布的${label}`;
    },
    missingDescription() {
      return this.dialect ? '可以换一种方言看看。' : '用上方的「选择方言」查看当地资料。';
    },
  },
  watch: {
    shareMessage() {
      this.syncShareMenu();
    },
  },
  async onLoad(query = {}) {
    const { generation } = this;
    this.routeDialect = readLocalParam(query.dialect);
    if (query.tool === 'sounds' && this.routeDialect) this.soundSelection = readSoundSelection(query);
    this.quizVersion = readLocalParam(query.quiz);
    if (!this.routeDialect && browsingCode.value !== 'all') this.routeDialect = browsingCode.value;
    this.tool = ['pinyin', 'sounds', 'quiz'].includes(query.tool)
      ? query.tool : 'sounds';
    this.userId = resolveSessionUserId();
    const requestedDialect = query.tool === 'pinyin' || (this.tool === 'quiz' && query.dialect)
      || (this.tool === 'sounds' && this.routeDialect);
    if (this.userId && !this.quizVersion && !requestedDialect) {
      const cachedUser = getApp().globalData.userInfo;
      try {
        const user = cachedUser?.id === this.userId
          ? cachedUser : (await getUserInfo(this.userId, true)).user;
        if (generation !== this.generation) return;
        this.profileDialect = user?.primary_dialect?.qualified_code || '';
      } catch {
        // The requested station dialect still works if the profile is unavailable.
      }
    }
    if (generation === this.generation) await this.refresh();
  },
  onShow() {
    this.syncShareMenu();
  },
  onHide() {
    this.$refs.guide?.stopPlayback();
    this.$refs.sounds?.stopPlayback();
  },
  onUnload() {
    this.$refs.guide?.stopPlayback();
    this.$refs.sounds?.stopPlayback();
    this.generation += 1;
  },
  // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
  onShareAppMessage() {
    return nativePageShareMessage(this.shareMessage || publicPageShareMessage(ROUTES.home));
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const message = this.shareMessage || publicPageShareMessage(ROUTES.home);
    return {
      title: message.title,
      query: message.path.split('?')[1] || '',
      imageUrl: WECHAT_SHARE_IMAGE,
    };
  },
  // #endif
  methods: {
    syncShareMenu() {
      if (!this.nativeMiniShare) return;
      if (this.shareMessage) showWechatShareMenu();
      else if (typeof uni.hideShareMenu === 'function') {
        // #ifdef MP-WEIXIN
        uni.hideShareMenu({ menus: ['shareAppMessage', 'shareTimeline'], fail() {} });
        // #endif
        // #ifndef MP-WEIXIN
        uni.hideShareMenu({ fail() {} });
        // #endif
      }
    },
    async refresh() {
      this.generation += 1;
      const request = this.generation;
      this.currentDialect = null;
      this.packs = {};
      this.quizUnavailable = false;
      this.error = false;
      this.loading = Boolean(this.dialect);
      if (!this.loading) return;
      try {
        const response = await loadLocalMaterials(this.dialect, this.quizVersion);
        if (request !== this.generation) return;
        this.currentDialect = response.dialect;
        this.packs = response.packs || {};
        this.quizUnavailable = response.quiz_unavailable
          || Boolean(this.quizVersion && this.packs.quiz?.version !== this.quizVersion);
        if (this.tool === 'quiz' && this.toolEnabled && this.quizVersion && !this.quizUnavailable
          && this.currentDialect?.qualified_code === this.routeDialect
          && this.packs.quiz?.version === this.quizVersion) {
          observeSharedOpen(this.shareMessage?.path);
        }
      } catch {
        if (request === this.generation) this.error = true;
      } finally {
        if (request === this.generation) this.loading = false;
      }
    },
    async openSelector() {
      if (this.catalogLoading) return;
      if (this.selectorVisible) {
        this.selectorVisible = false;
        return;
      }
      this.catalogError = false;
      this.catalogLoading = true;
      try {
        if (!this.dialects.length) this.dialects = await listAllDialects();
        this.browsePrefix = '';
        this.selectorVisible = true;
      } catch {
        this.catalogError = true;
      } finally {
        this.catalogLoading = false;
      }
    },
    browseDialect(prefix) {
      this.browsePrefix = prefix;
      if (this.browsedDialect && !this.dialects.some(({ qualified_code: code }) => (
        code !== prefix && matchesDialect(code, prefix)
      ))) this.selectDialect(this.browsedDialect);
    },
    selectDialect(dialect) {
      this.selectorVisible = false;
      this.soundSelection = {};
      this.selectedDialect = dialect.qualified_code;
      this.quizVersion = '';
      this.refresh();
    },
    shareQuiz() {
      if (!this.nativeMiniShare) sharePage(this.shareMessage, '已复制题集链接');
    },
  },
};
</script>

<style scoped>
.tools-wrap {
  display: grid;
  gap: var(--space-3);
  max-width: 700px;
  margin: 0 auto;
  padding: var(--space-3) var(--space-3) var(--space-5);
}
.tools-selector,
.tools-panel {
  min-width: 0;
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.tools-selector {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  justify-content: space-between;
  align-items: center;
}
.tools-selector__current {
  flex: 1 1 11rem;
  min-width: 0;
}
.tools-selector__action {
  flex-shrink: 0;
}
.tools-nav {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.tools-caption,
.tools-region,
.tools-title {
  display: block;
}
.tools-caption {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.tools-region,
.tools-title {
  font-weight: 700;
  overflow-wrap: anywhere;
}
.tools-title {
  font-size: var(--font-size-xl);
}
.tools-share {
  margin-top: 18px;
}
</style>
