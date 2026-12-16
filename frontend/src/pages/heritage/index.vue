<template>
  <PageShell :title="pageTitle">
    <view class="station-paper">
      <view
        v-if="section === 'expressions' && today.character"
        class="station-panel"
      >
        <text class="station-note">
          每日一句 · {{ today.mandarin }}
        </text>
        <text class="station-title">
          {{ today.character }}
        </text>
        <PronunciationForms
          v-if="today.pinyin || today.ipa || today.plan_romanization || today.plan_version"
          :variant="today"
          :writing="today.character"
        />
        <text
          v-if="today.english"
          class="station-note"
        >
          {{ today.english }}
        </text>
      </view>
      <view
        v-if="section !== 'tools'"
        class="station-tools station-page-actions"
      >
        <BaseButton
          v-if="section === 'articles' && canWriteArticle"
          text="投稿"
          size="small"
          variant="ghost"
          @click="openSection('write')"
        />
        <BaseButton
          text="更多工具"
          size="small"
          variant="ghost"
          @click="openSection('tools')"
        />
      </view>
      <template v-if="section === 'tools'">
        <view class="tool-directory">
          <view
            v-for="group in toolGroups"
            :key="group.title"
            class="tool-directory__group"
          >
            <BaseButton
              block
              variant="ghost"
              shape="rectangle"
              class="tool-directory__heading"
              :aria-label="group.title"
              :aria-expanded="openGroup === group.title"
              @click="openGroup = openGroup === group.title ? '' : group.title"
            >
              <text>{{ group.title }}</text>
              <text aria-hidden="true">
                {{ openGroup === group.title ? '−' : '＋' }}
              </text>
            </BaseButton>
            <view
              v-if="openGroup === group.title"
              class="tool-directory__items"
            >
              <BaseButton
                v-for="item in group.items"
                :key="item.label"
                shape="rectangle"
                size="small"
                variant="ghost"
                :text="item.label"
                @click="openTool(item)"
              />
            </view>
          </view>
        </view>
        <view class="station-panel">
          <text class="station-title">
            补词与纠错
          </text>
          <view class="tool-directory__items">
            <BaseButton
              v-if="can('entry_create') || (entry && can('correction'))"
              :text="entry ? '给这个词纠错' : '补一个词'"
              size="small"
              variant="ghost"
              @click="openSection('correct')"
            />
            <BaseButton
              v-if="!entry && can('correction')"
              text="找词纠错"
              size="small"
              variant="ghost"
              @click="go('search')"
            />
            <BaseButton
              text="我的补词与纠错"
              size="small"
              variant="ghost"
              @click="openSection('corrections')"
            />
          </view>
        </view>
        <ProductHighlights
          v-if="isHinghwa"
          hub
        />
        <view
          v-if="isHinghwa"
          class="station-about"
        >
          <text class="station-about__title">
            关于兴化语记
          </text>
          <text>{{ platformCredit }}</text>
        </view>
      </template>
      <template v-else-if="section === 'corrections'">
        <EmptyState
          v-if="!historyOwner"
          title="登录后查看自己的补词与纠错"
          action-text="去登录"
          @action="signInForHistory"
        />
      </template>
      <view
        v-else-if="section === 'correct'"
        class="station-panel"
      >
        <text class="station-title">
          {{ entry ? '词条纠错' : '补充一个词' }}
        </text>
        <text
          v-if="entry"
          class="station-note"
        >
          关联词条 #{{ entry }}
        </text>
        <BaseForm
          v-if="can(entry ? 'correction' : 'entry_create')"
          :data="suggestion"
        >
          <BaseField
            v-model="suggestion.writing"
            name="writing"
            label="方言写法"
            :maxlength="160"
          />
          <BaseField
            v-model="suggestion.body"
            name="body"
            label="释义、读音或修改建议"
            type="textarea"
            :maxlength="4000"
          />
          <BaseField
            v-model="suggestion.reason"
            name="reason"
            label="来源或当地说法（选填）"
            :maxlength="400"
          />
          <BaseButton
            text="提交给词典编辑"
            :loading="posting"
            :disabled="!suggestion.body.trim() || (!entry && !suggestion.writing.trim())"
            @click="correct"
          />
        </BaseForm>
        <text v-else>
          当前地区暂未开放这项操作。
        </text>
        <BaseButton
          text="我的补词与纠错"
          variant="ghost"
          size="small"
          @click="openSection('corrections')"
        />
      </view>
      <view
        v-else-if="section === 'write' && canWriteArticle"
        class="station-panel"
      >
        <BaseForm :data="draft">
          <BaseField
            v-model="draft.title"
            name="title"
            label="标题"
            :maxlength="200"
          />
          <BaseField
            v-model="draft.description"
            name="description"
            label="摘要"
            :maxlength="500"
          />
          <BaseField
            v-model="draft.content"
            name="content"
            type="textarea"
            label="正文"
            :maxlength="50000"
          />
          <BaseButton
            text="提交审核"
            :loading="posting"
            :disabled="!draft.title.trim() || !draft.content.trim()"
            @click="publish"
          />
        </BaseForm>
      </view>
      <EmptyState
        v-else-if="section === 'write'"
        title="投稿暂未开放"
      />
      <EmptyState
        v-else-if="section === 'articles' && !canReadArticles"
        title="文章暂未开放"
      />
      <view
        v-else
        class="station-panel"
      >
        <BaseForm :data="filter">
          <BaseField
            v-model="filter.q"
            name="q"
            :label="searchLabel"
            clearable
            @confirm="load(1)"
          />
          <view
            v-if="section === 'readings'"
            class="station-phonetics"
          >
            <BaseField
              v-model="filter.initial"
              name="initial"
              label="声母"
              @confirm="load(1)"
            />
            <BaseField
              v-model="filter.final"
              name="final"
              label="韵母"
              @confirm="load(1)"
            />
            <BaseField
              v-model="filter.tone"
              name="tone"
              label="声调"
              @confirm="load(1)"
            />
          </view>
          <BaseButton
            block
            text="查询"
            :loading="busy"
            @click="load(1)"
          />
        </BaseForm>
      </view>
      <EmptyState
        v-if="canList && error"
        title="无法读取资料"
        action-text="重试"
        @action="load(1)"
      />
      <BaseLoading
        v-else-if="canList && busy && !items.length"
        text="正在查找…"
      />
      <EmptyState
        v-else-if="canList && searched && !items.length"
        :title="section === 'corrections' ? '还没有提交过补词或纠错' : '暂时没有匹配的记录'"
      />
      <view
        v-for="row in canList ? items : []"
        :key="row.id"
        class="station-panel"
      >
        <template v-if="section === 'articles'">
          <view
            class="station-article"
            role="link"
            tabindex="0"
            :aria-label="`阅读${row.title}`"
            @tap="go('heritageArticle', { id: row.id })"
            @keydown.enter="go('heritageArticle', { id: row.id })"
          >
            <view class="station-article__heading">
              <text class="station-title">
                {{ row.title }}
              </text>
              <text aria-hidden="true">
                ›
              </text>
            </view>
            <text v-if="row.description">
              {{ row.description }}
            </text>
            <text
              v-if="row.author"
              class="station-note"
            >
              {{ row.author }}
            </text>
          </view>
        </template>
        <template v-else-if="section === 'corrections'">
          <text class="station-title">
            {{ row.writing || '词条纠错' }}
          </text>
          <text class="station-note">
            {{ row.status }}
          </text>
          <text class="station-copy">
            {{ row.body }}
          </text>
          <text
            v-if="row.reason"
            class="station-note"
          >
            {{ row.reason }}
          </text>
          <BaseButton
            v-if="row.entry_id"
            size="small"
            variant="ghost"
            text="查看词条"
            @click="go('entryDetail', { id: row.entry_id })"
          />
        </template>
        <template v-else>
          <text class="station-title">
            {{ row.character }} {{ row.traditional === row.character ? '' : row.traditional }}
          </text>
          <PronunciationForms
            :variant="row"
            :writing="row.character"
          />
          <text
            v-if="section === 'readings'"
            class="station-note"
          >
            {{ row.locality }}
          </text>
          <text v-else>
            {{ row.mandarin }} {{ row.english }}
          </text>
        </template>
      </view>
      <BaseButton
        v-if="canList && more"
        :loading="busy"
        text="加载更多"
        variant="ghost"
        @click="load(page + 1)"
      />
    </view>
  </PageShell>
</template>
<script>
import { syncContentShareMenu } from '@/services/contentShare';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PronunciationForms from '@/components/PronunciationForms.vue';
import ProductHighlights from '@/components/home/ProductHighlights.vue';
import { takeResumedEditor } from '@/services/authGuard';
import { ROUTES, openPage, registeredPagePaths } from '@/services/navigation';
import pagesJson from '@/pages.json';
import {
  observeStationActions, refreshStationActionOnDenial, stationActionEnabled,
} from '@/services/capabilities';
import { isH5Runtime, isWechatMiniProgram } from '@/services/platform';
import { notifySuccess } from '@/services/feedback';
import { heritage, signedIn } from '@/services/heritage';
import { readAppSession } from '@/services/session';
import { request } from '@/utils/httpClient';
import { openCitySpeech } from '@/services/citySpeech';
import { HINGHWA_CREDIT } from '@/const/branding';
import { enabledLocalTools, LOCAL_TOOLS_ROUTE, productProfile } from '@/services/productProfile';

const hasLocalTools = registeredPagePaths(pagesJson).includes(LOCAL_TOOLS_ROUTE);

const sessionOwner = () => String(readAppSession().id || '');
const fields = () => ({
  q: '', initial: '', final: '', tone: '',
});
const emptySubmission = () => ({ title: '', content: '', description: '' });
export default {
  components: {
    PageShell,
    BaseButton,
    BaseForm,
    BaseField,
    BaseLoading,
    EmptyState,
    PronunciationForms,
    ProductHighlights,
  },
  data() {
    return {
      platformCredit: HINGHWA_CREDIT,
      section: 'articles',
      openGroup: '查词与日用',
      historyOwner: '',
      pageVisible: false,
      requestedSection: '',
      today: {},
      items: [],
      busy: false,
      posting: false,
      searched: false,
      page: 0,
      more: false,
      error: false,
      sequence: 0,
      entry: null,
      filter: fields(),
      suggestion: { writing: '', body: '', reason: '' },
      draft: emptySubmission(),
      draftOwner: sessionOwner(),
    };
  },
  computed: {
    sessionId() { return readAppSession().id; },
    isHinghwa() { return productProfile.key === 'pxm'; },
    canReadArticles() { return this.can('article_read'); },
    canWriteArticle() {
      return (isWechatMiniProgram() || isH5Runtime()) && this.can('article_write');
    },
    canList() {
      return !['write', 'tools', 'correct'].includes(this.section)
        && (this.section !== 'corrections' || Boolean(this.historyOwner))
        && (this.section !== 'articles' || this.canReadArticles);
    },
    toolGroups() {
      const local = this.isHinghwa && hasLocalTools ? enabledLocalTools() : [];
      const lookup = [
        { label: '查字音', section: 'readings' }, { label: '日常表达', section: 'expressions' },
      ];
      const sound = [{ label: '语音识别', route: 'translate', params: { mode: 'puxian' } }];
      const practice = [];
      if (this.isHinghwa) {
        lookup.unshift(
          { label: '各地说法', route: 'concepts' },
          { label: '按主题找词', route: 'concepts', params: { mode: 'topics' } },
        );
        lookup.push({ label: '方言地图', route: 'dialectAtlas' });
        sound.push({ label: '语音合成', route: 'citySpeech' }, { label: '口音对比', route: 'accents' });
        practice.push({ label: '测测我的口音', route: 'accents', params: { tab: 'quiz' } });
        local.forEach(({ id, label }) => {
          const group = { kinship: lookup, quiz: practice, pinyin: sound }[id];
          group?.push({
            label: id === 'kinship' ? '亲属称谓' : label,
            route: 'localTools',
            params: { dialect: productProfile.local_tools_dialect, tool: id },
          });
        });
      } else if (hasLocalTools) {
        lookup.push({ label: '地方工具', route: 'localTools' });
      }
      if (this.can('self_test')) practice.push({ label: '水平自测', route: 'exams' });
      // #ifdef H5
      practice.push({ label: 'PLPT 证书查验', route: 'examCertificate' });
      // #endif
      practice.push({ label: '积分兑换', route: 'rewards' });
      const articles = [];
      if (this.canReadArticles) articles.push({ label: '读乡土文章', section: 'articles' });
      if (this.canWriteArticle) articles.push({ label: '写文章', section: 'write' });
      return [
        { title: '查词与日用', items: lookup },
        { title: '听音与读音', items: sound },
        { title: '练习与自测', items: practice },
        { title: '乡土文章', items: articles },
      ].filter(({ items }) => items.length);
    },
    tabs() {
      const tabs = [{ key: 'readings', label: '查字音' }, { key: 'expressions', label: '日常表达' }];
      if (this.canReadArticles) tabs.unshift({ key: 'articles', label: '乡土文章' });
      if (this.entry || this.can('entry_create')) tabs.push({ key: 'correct', label: this.entry ? '纠错' : '补词' });
      if (this.canWriteArticle) tabs.push({ key: 'write', label: '投稿' });
      return tabs;
    },
    pageTitle() {
      return this.tabs.find(({ key }) => key === this.section)?.label
        || {
          tools: '更多工具', corrections: '我的补词与纠错', write: '投稿', articles: '乡土文章',
        }[this.section] || '兴化语记';
    },
    searchLabel() {
      if (this.section === 'readings') return '简繁字、拼音或 IPA';
      return this.section === 'expressions' ? '普通话、莆仙话或英语' : '搜索文章标题或摘要';
    },
  },
  watch: {
    sessionId: { flush: 'sync', handler() { this.syncHistory(); } },
    tabs(tabs) {
      if (this.requestedSection && tabs.some((item) => item.key === this.requestedSection)) {
        this.choose(this.requestedSection);
      }
    },
    canReadArticles(allowed) {
      if (this.section !== 'articles') return;
      this.resetList();
      if (allowed) this.load(1);
    },
  },
  onLoad(options = {}) {
    if (/^[1-9]\d*$/.test(options.entry_id)) this.entry = Number(options.entry_id);
    if (options.section === 'corrections') {
      this.section = 'corrections';
    } else if (options.section === 'tools' || this.tabs.some((item) => item.key === options.section)) {
      this.choose(options.section);
    } else if (options.section === 'write' || options.section === 'articles') {
      this.section = options.section;
      if (options.section === 'write') this.requestedSection = options.section;
    } else {
      this.choose(this.canReadArticles ? 'articles' : 'readings');
      if (options.section === 'correct') this.requestedSection = options.section;
    }
  },
  onShow() {
    this.pageVisible = true;
    syncContentShareMenu(this, ['articles', 'expressions', 'readings', 'tools'].includes(this.section));
    this.stopObservingActions?.();
    this.stopObservingActions = observeStationActions();
    this.restoreSubmissionDraft();
    this.syncHistory();
    // #ifdef H5
    window.addEventListener('storage', this.syncHistory);
    // #endif
  },
  onHide() { this.leave(); },
  onUnload() { this.leave(); },
  methods: {
    leave() {
      this.pageVisible = false;
      this.stopObserving();
      // #ifdef H5
      window.removeEventListener('storage', this.syncHistory);
      // #endif
      if (['corrections', 'correct'].includes(this.section)) {
        this.historyOwner = '';
        this.posting = false;
        this.resetList();
      }
    },
    syncHistory() {
      if (!this.pageVisible || !['corrections', 'correct'].includes(this.section)) return;
      const owner = sessionOwner();
      if (owner !== this.historyOwner) {
        this.posting = false;
        this.resetList();
        this.restoreSubmissionDraft();
        this.historyOwner = owner;
        if (owner && this.section === 'corrections') this.load(1);
      }
    },
    signInForHistory() {
      signedIn('corrections');
    },
    openTool(item) {
      if (item.section) this.openSection(item.section);
      else if (item.route === 'citySpeech') openCitySpeech();
      else this.go(item.route, item.params);
    },
    can: stationActionEnabled,
    restoreSubmissionDraft() {
      const owner = sessionOwner();
      if (owner !== this.draftOwner) {
        this.draft = emptySubmission();
        this.suggestion = { writing: '', body: '', reason: '' };
      }
      this.draftOwner = owner;
      if (!owner || (this.section !== 'write' && this.requestedSection !== 'write')) return;
      const context = takeResumedEditor('resume_page', { section: 'write' });
      if (context?.submission) this.draft = context.submission;
    },
    stopObserving() {
      this.stopObservingActions?.();
      this.stopObservingActions = null;
    },
    go(key, params = {}) {
      if (key === 'heritageArticle' && !this.canReadArticles) return;
      if (key === 'rewards' && !signedIn(key)) return;
      openPage(ROUTES[key], params);
    },
    openSection(section) {
      if (['correct', 'write'].includes(section) && !signedIn(section, this.entry)) return;
      openPage(ROUTES.heritage, { section, entry_id: ['correct', 'tools'].includes(section) ? this.entry : null });
    },
    resetList() {
      this.sequence += 1;
      this.items = [];
      this.busy = false;
      this.more = false;
      this.error = false;
      this.searched = false;
      this.page = 0;
    },
    choose(key) {
      this.requestedSection = '';
      if (key === 'write' && !this.canWriteArticle) return;
      if (['correct', 'write'].includes(key) && !signedIn(key, this.entry)) return;
      this.section = key;
      if (key === 'correct') this.syncHistory();
      this.filter = fields();
      this.resetList();
      if (key === 'expressions' && !this.today.character) {
        heritage('expressions', { today: 1 }).then((data) => { this.today = data; }).catch(() => {});
      }
      if (!['correct', 'write', 'tools'].includes(key)) this.load(1);
    },
    async load(page) {
      if (this.busy || !this.canList
        || (this.section === 'corrections' && this.historyOwner !== sessionOwner())) return;
      this.busy = true;
      this.error = false;
      this.sequence += 1;
      const { sequence, historyOwner } = this;
      const current = () => sequence === this.sequence
        && (!historyOwner || historyOwner === sessionOwner());
      try {
        const result = this.section === 'corrections'
          ? await request('GET', '/heritage/corrections/', { page }, {
            loading: false,
            canPresent: current,
            authIntent: { action: 'resume_page', context: { section: 'corrections' } },
          })
          : await heritage(this.section, { ...this.filter, page });
        if (!current() || !this.canList) return;
        this.items = page === 1 ? result.results : this.items.concat(result.results);
        this.searched = true;
        this.page = page;
        this.more = Boolean(result.next);
      } catch (error) {
        if (current()) {
          this.error = this.section !== 'articles' || !refreshStationActionOnDenial(error, 'article_read');
        }
      } finally {
        if (current()) this.busy = false;
      }
    },
    async correct() {
      if (this.posting || !signedIn(this.section, this.entry)) return;
      const owner = sessionOwner();
      const { sequence } = this;
      const current = () => sequence === this.sequence && owner === sessionOwner();
      if (!owner || this.historyOwner !== owner || !this.pageVisible) return;
      this.posting = true;
      try {
        await request('POST', '/heritage/corrections/', { ...this.suggestion, entry_id: this.entry }, {
          loading: false,
          canPresent: current,
          authIntent: { action: 'resume_page', context: { section: 'correct', entryId: this.entry } },
        });
        if (!current()) return;
        this.suggestion = { writing: '', body: '', reason: '' };
        notifySuccess('已提交，等待编辑复核');
        this.openSection('corrections');
      } catch { /* Retain the draft on failure. */ } finally {
        if (current()) this.posting = false;
      }
    },
    async publish() {
      if (this.posting || this.section !== 'write' || !this.can('article_write')
        || !this.canWriteArticle || !this.draft.title.trim() || !this.draft.content.trim()) return;
      const owner = this.draftOwner;
      if (owner !== sessionOwner()) {
        this.restoreSubmissionDraft();
        return;
      }
      if (!signedIn(this.section, this.entry)) return;
      const submission = { ...this.draft };
      this.posting = true;
      try {
        await heritage('articles', submission, 'POST', {
          action: 'resume_page', context: { section: 'write', submission },
        });
        if (owner !== sessionOwner()) return;
        this.draft = emptySubmission();
        notifySuccess('已提交审核');
        if (this.section === 'write') this.choose('articles');
      } catch (error) {
        refreshStationActionOnDenial(error, 'article_write');
      } finally { this.posting = false; }
    },
  },
};
</script>
<style scoped>
@import './shared.css';
.station-article {
  display: grid;
  gap: var(--space-2);
  cursor: pointer;
}
.station-article__heading {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: var(--space-3);
}
.station-article__heading > :last-child {
  color: var(--muted-color);
}
.tool-directory {
  border: 1px solid var(--border-color);
  background: var(--surface-color);
  border-radius: var(--radius-md);
  overflow: hidden;
}
.tool-directory__group + .tool-directory__group {
  border-top: 1px solid var(--border-color);
}
.tool-directory__heading {
  width: 100%;
  margin: 0;
  padding: 0 var(--space-3);
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  color: var(--text-color);
}
.tool-directory__heading :deep(.t-button__content) {
  display: flex;
  width: 100%;
  justify-content: space-between;
}
.tool-directory__items {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8rpx 14rpx;
}
.tool-directory__group .tool-directory__items {
  padding: 0 var(--space-3) var(--space-3);
}
.tool-directory__items :deep(.base-button) {
  width: 100%;
  min-width: 0;
  margin: 0;
  min-height: 74rpx;
  border-radius: var(--radius-sm);
}
.station-phonetics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12rpx;
}
.station-about {
  display: grid;
  gap: var(--space-1);
  padding: var(--space-3);
  border-top: 1rpx solid var(--border-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.station-about__title {
  color: var(--text-color);
  font-weight: 700;
}
</style>
