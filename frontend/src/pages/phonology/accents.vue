<template>
  <PageShell
    title="两地口音对比"
    :back-fallback="routes.search"
    :scroll-into-view="scrollTarget"
  >
    <view
      id="accent-top"
      class="accent-page"
    >
      <view
        class="tab-track"
        role="group"
        aria-label="口音工具"
      >
        <BaseButton
          v-for="item in tabs"
          :key="item.key"
          class="mode"
          size="small"
          :text="item.label"
          :variant="tab === item.key ? 'primary' : 'ghost'"
          :aria-pressed="tab === item.key"
          @click="show(item.key)"
        />
      </view>
      <view
        v-if="recordingPoint"
        id="point-recordings"
        class="panel"
      >
        <view class="section-head">
          <text class="section-title">
            {{ recordingPointLabel }} · 公开录音
          </text>
          <BaseButton
            size="small"
            variant="ghost"
            text="收起"
            @click="closeRecordings"
          />
        </view>
        <view
          v-if="canSwitchRecordings"
          class="actions"
          role="group"
          aria-label="切换两地录音"
        >
          <BaseButton
            v-for="side in sides"
            :key="side.id"
            size="extra-small"
            :text="side.name"
            :variant="recordingPoint.id === side.point.id ? 'primary' : 'ghost'"
            :aria-pressed="String(recordingPoint.id === side.point.id)"
            @click="listenAt(side.point)"
          />
        </view>
        <BaseLoading
          v-if="recordingsBusy && !recordings.length"
          text="正在读取这里的录音"
        />
        <text
          v-else-if="!recordings.length"
          class="caption"
        >
          {{ recordingsError ? '暂时读不到这处口音的录音。' : '本次查询暂无可听的公开录音。' }}
        </text>
        <BaseButton
          v-for="item in recordings"
          :key="item.id"
          variant="ghost"
          block
          :text="item.original_gloss || '听这段录音'"
          @click="openRecording(item.id)"
        />
        <BaseButton
          v-if="recordingsMore || recordingsError"
          variant="ghost"
          size="small"
          :loading="recordingsBusy"
          :text="recordingsError ? '重试' : '更多录音'"
          @click="loadRecordings"
        />
      </view>
      <BaseLoading
        v-if="loading"
        text="正在找各地的口音…"
      />
      <EmptyState
        v-else-if="loadError || !profiles.length"
        title="口音目录暂不可用"
        description="当前范围还没有可供对照的口音。"
        action-text="重新加载"
        @action="load"
      />
      <template v-else>
        <view
          v-show="tab === 'compare'"
          class="stack"
        >
          <view class="panel">
            <view class="section-head">
              <text class="title">
                两地怎么说
              </text>
              <BaseButton
                text="按地名找"
                variant="ghost"
                size="small"
                @click="choose('left', 'place')"
              />
            </view>
            <view class="pair">
              <view
                v-for="side in sides"
                :key="side.id"
                class="point"
                :class="{ 'point--right': side.id === 'right' }"
              >
                <view
                  role="button"
                  tabindex="0"
                  class="point-pick"
                  :aria-label="'更换' + (side.microzone || side.name) + '口音'"
                  @tap="choose(side.id)"
                  @keydown.enter.prevent="choose(side.id)"
                >
                  <text
                    v-if="side.branch"
                    class="branch"
                  >
                    {{ side.branch }}
                  </text>
                  <text class="point-name">
                    {{ side.microzone || side.point?.label || '选个地方' }} ›
                  </text>
                  <text
                    v-if="side.region || side.area"
                    class="caption"
                  >
                    {{ side.region || side.area }}
                  </text>
                </view>
                <view
                  v-if="side.zone && side.choices.length"
                  class="actions"
                  role="group"
                  :aria-label="`选择${side.zoneLabel}的实际地点`"
                >
                  <BaseButton
                    v-for="point in side.choices"
                    :key="point.id"
                    size="small"
                    :text="pointName(point)"
                    :variant="side.point?.id === point.id ? 'primary' : 'ghost'"
                    :aria-pressed="side.point?.id === point.id"
                    @click="selectComparisonPoint(side.id, point)"
                  />
                </view>
                <text
                  v-else-if="side.zone && !side.point"
                  class="caption"
                >
                  暂无可比较的实际地点
                </text>
                <BaseButton
                  v-if="side.point?.id"
                  size="small"
                  variant="ghost"
                  :text="infoCode === side.point.code ? '收起介绍' : '口音介绍'"
                  :aria-label="side.name + '口音介绍'"
                  :aria-expanded="infoCode === side.point.code"
                  @click="infoCode = infoCode === side.point.code ? '' : side.point.code"
                />
                <BaseButton
                  v-if="side.point?.recording_count"
                  size="small"
                  variant="ghost"
                  :text="'听录音 · ' + side.point.recording_count"
                  @click="listenAt(side.point)"
                />
                <text
                  v-else-if="side.point"
                  class="caption"
                >
                  暂缺本点录音
                </text>
              </view>
            </view>
            <DialectProfile
              v-if="inspectedDialect"
              :dialect="inspectedDialect"
              :catalog="catalog"
            />
            <text
              v-if="missingSharedPoint"
              class="caption"
            >
              链接中的口音点在本站暂无资料，请选择其他口音继续比较。
            </text>
            <AccentToneFlow
              v-if="left && right && left.id !== right.id"
              ref="toneFlow"
              :key="'flows-' + left.code + '|' + right.code + '|' + identity"
              :catalog="catalog"
              :left="left"
              :right="right"
              :names="[sides[0].name, sides[1].name]"
              :rows="characterRows"
              :active="visible && tab === 'compare' && !picking"
            />
            <AccentEvidence
              v-if="left && right && catalog.phonology?.pairs?.length"
              :key="left.code + '|' + right.code"
              :catalog="catalog"
              :left="left.code"
              :right="right.code"
              @compare="compareMeasured"
            />
            <view
              v-else
              class="actions"
            >
              <BaseButton
                v-if="quizAvailable"
                text="不知道自己的口音？测一测"
                variant="ghost"
                size="small"
                @click="show('quiz')"
              />
            </view>
          </view>
          <EmptyState
            v-if="left && right && !rows.length && !catalog.phonology?.pairs?.length"
            title="本站暂无口音对照资料"
          />
          <template v-if="left && right && rows.length">
            <view class="section-head">
              <text class="section-title">
                {{ differenceCount }} 条线索显示读法不同
              </text>
              <BaseButton
                size="small"
                variant="ghost"
                :text="onlyDiff ? '看全部' : '只看差异'"
                :disabled="!differenceCount"
                @click="onlyDiff = !onlyDiff"
              />
            </view>
            <text
              v-if="!differenceCount"
              class="caption"
            >
              已有线索还不能把这两个点区分开。可以查看已知读法，或换一个地方对照。
            </text>
            <view
              v-for="row in shownRows"
              :key="row.key"
              class="panel contrast"
            >
              <view class="section-head">
                <text class="contrast-title">
                  {{ row.title }}
                </text>
                <text
                  class="badge"
                  :class="{ 'badge--diff': row.relation === 'different' }"
                >
                  {{ relation[row.relation] }}
                </text>
              </view>
              <view class="pair">
                <view
                  v-for="cell in row.cells"
                  :key="cell.side"
                  class="contrast-cell"
                >
                  <text class="point-label">
                    {{ cell.name }}{{ cell.basis ? ' · ' + cell.basis : '' }}
                  </text>
                  <template v-if="cell.sound">
                    <text class="example-glyph">
                      {{ row.sample }}
                    </text>
                    <InlinePhonetic
                      ref="contrastPlayers"
                      :romanization="cell.sound.spelling"
                      :ipa="!cell.sound.spelling || expanded === row.key ? cell.sound.ipa : ''"
                      :tts-payload="cell.ttsPayload"
                      size="sm"
                    />
                    <text
                      v-if="expanded === row.key && cell.sound.note"
                      class="caption"
                    >
                      {{ cell.sound.note }}
                    </text>
                  </template>
                  <text class="reading">
                    {{ cell.label }}
                  </text>
                </view>
              </view>

              <view class="actions">
                <BaseButton
                  size="small"
                  variant="ghost"
                  :text="expanded === row.key ? '收起' : '怎么看这个差别'"
                  @click="expanded = expanded === row.key ? '' : row.key"
                />
              </view>
              <view
                v-if="expanded === row.key"
                class="annotation"
              >
                <text>{{ row.question.prompt }}</text>
                <text
                  v-for="line in row.notes"
                  :key="line"
                >
                  {{ line }}
                </text>
                <text class="caption">
                  {{ row.question.sources.join('、') }}
                </text>
              </view>
            </view>
            <text class="caption">
              合成试听是书面记音的近似示范。片区读法只能作参考，同一个镇也可能有几种读法。
            </text>
          </template>
        </view>
        <AccentQuiz
          v-if="beganQuiz && quizAvailable"
          v-show="tab === 'quiz'"
          :key="identity"
          :profiles="profiles"
          :profile="account"
          :preference="preference"
          :example-options="quizExamples"
          :active="tab === 'quiz' && visible"
          :signed-in="identity !== 'guest'"
          @compare="compareWith"
          @prefer="prefer"
        />
        <EmptyState
          v-if="tab === 'quiz' && !quizAvailable"
          title="本站暂无口音自测题"
        />
        <view
          v-if="tab === 'mine'"
          class="stack"
        >
          <view class="panel">
            <text class="caption">
              查词时优先显示
            </text>
            <text class="title">
              {{ personalLabel }}
            </text>
            <text
              v-if="personalBranch || personal"
              class="body"
            >
              {{ personalBranch || personal.dialect_slice }}
            </text>
            <view class="actions">
              <BaseButton
                size="small"
                text="按地名找"
                @click="choose('mine', 'place')"
              />
              <BaseButton
                size="small"
                variant="ghost"
                text="按口音找"
                @click="choose('mine')"
              />
              <BaseButton
                v-if="overridden"
                text="恢复默认"
                size="small"
                variant="ghost"
                @click="clear"
              />
            </view>
            <text class="caption">
              偏好只记在本机，不改变账号主方言、投稿口音和录音地点。
            </text>
          </view>
          <view
            v-if="personalZone"
            class="panel"
          >
            <text class="section-title">
              片内已有资料的地点
            </text>
            <view
              v-if="personalPoints.length"
              class="actions"
              role="group"
              aria-label="选择要查看资料的地点"
            >
              <BaseButton
                v-for="point in personalPoints"
                :key="point.id"
                size="small"
                :text="pointName(point)"
                :variant="personalPointCode === point.code ? 'primary' : 'ghost'"
                :aria-pressed="personalPointCode === point.code"
                @click="selectPersonalPoint(point)"
              />
            </view>
            <text
              v-else
              class="caption"
            >
              这个片区暂缺实际地点的资料。
            </text>
          </view>
          <view
            v-if="personalEvidence"
            class="panel"
          >
            <text class="section-title">
              {{ pointName(personalEvidence) }} · 地点资料
            </text>
            <DialectProfile
              v-if="tab === 'mine' && personalDialect"
              :dialect="personalDialect"
              :catalog="catalog"
            />
            <text class="body">
              {{ personalEvidenceSummary }}
            </text>
            <view class="actions">
              <BaseButton
                text="和别处比"
                size="small"
                variant="ghost"
                @click="compareWith(personalEvidence)"
              />
              <BaseButton
                v-if="personalEvidence.recording_count"
                icon="sound"
                shape="circle"
                title="听录音"
                aria-label="听录音"
                size="small"
                variant="ghost"
                @click="listenAt(personalEvidence)"
              />
              <BaseButton
                v-if="hasTrial"
                icon="voice-synthetic"
                text="合成"
                title="合成试听"
                aria-label="合成试听"
                size="small"
                variant="ghost"
                @click="openCitySpeech('', personalEvidence.code)"
              />
              <BaseButton
                v-if="personalEvidence.character_count && caps.hasVoiceLookup"
                text="语音查词"
                size="small"
                variant="ghost"
                @click="openPersonalLookup"
              />
            </view>
          </view>
          <view class="panel">
            <text class="body">
              {{ account ? '账号主方言 · ' + accountName : '还没选择主方言。' }}
            </text>
            <view class="actions">
              <BaseButton
                v-if="account"
                size="small"
                variant="ghost"
                text="去个人资料"
                @click="openPage(routes.userInformation)"
              />
              <BaseButton
                v-if="quizAvailable"
                text="测测我的口音"
                size="small"
                variant="ghost"
                @click="show('quiz')"
              />
            </view>
          </view>
        </view>
      </template>
      <DialectSelector
        v-model:visible="picking"
        :initial-mode="pickerMode"
        :title="pickerTitle"
        :owner-scope="identity"
        :dialects="choices"
        :value="pickerValue"
        @change="picked"
      />
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectProfile from '@/components/DialectProfile.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { accentByCode, asDialect, loadAccentCatalog } from '@/services/accentCatalog';
import {
  CITY_DIALECT, getAccentVoices, openCitySpeech,
} from '@/services/citySpeech';
import { listRecordings, lookupCharacterReadings, pageResults } from '@/services/entryRecording';
import { listAllDialects } from '@/services/guantou';
import { notifyError, notifySuccess } from '@/services/feedback';
import { goRecordingDetail, openPage, ROUTES } from '@/services/navigation';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { resolveSessionUserId } from '@/services/session';
import { ACCENT_QUESTIONS, accentPoints, buildAccentProfiles } from '@/utils/accentClues';
import { readingLocation } from '@/utils/dialectTree';
import { readAccentCode } from '@/utils/accentCode';
import { inZone, isZone } from '@/utils/puxianTaxonomy';
import { clearReadingAccent, primaryAccent, setReadingAccent } from '@/utils/readingPreference';
import {
  attestedExample, comparisonRows, initialComparison, microzoneName, pointName,
  quizExampleSpecs, samples, subzoneName, zoneName,
} from './services/accentExperience';
import AccentToneFlow from './components/AccentToneFlow.vue';
import AccentQuiz from './components/AccentQuiz.vue';
import AccentEvidence from './components/AccentEvidence.vue';

const tabs = [
  { key: 'compare', label: '比口音' },
  { key: 'quiz', label: '测一测' },
  { key: 'mine', label: '选口音' },
];

export default {
  components: {
    AccentEvidence,
    AccentToneFlow,
    AccentQuiz,
    BaseButton,
    BaseLoading,
    DialectProfile,
    DialectSelector,
    EmptyState,
    InlinePhonetic,
    PageShell,
  },
  setup() { return { caps: useDialectCapabilities() }; },
  data: () => ({
    tab: 'compare',
    tabs: tabs.filter((item) => item.key !== 'quiz' || ACCENT_QUESTIONS.length),
    quizAvailable: Boolean(ACCENT_QUESTIONS.length),
    routes: ROUTES,
    request: {},
    loading: false,
    loadError: false,
    catalog: null,
    all: [],
    infoCode: '',
    leftCode: '',
    rightCode: '',
    leftZone: '',
    rightZone: '',
    personalPointCode: '',
    picking: false,
    pickingFor: '',
    pickerMode: 'accent',
    identity: 'guest',
    preference: null,
    account: null,
    beganQuiz: false,
    visible: true,
    scrollTarget: '',
    voices: [],
    evidence: {},
    characterRows: [],
    relation: { same: '相近', different: '有差别', unknown: '待补资料' },
    expanded: '',
    onlyDiff: false,
    generation: 0,
    recordingPoint: null,
    recordings: [],
    recordingsBusy: false,
    recordingsError: false,
    recordingsMore: false,
    recordingsPage: 0,
    recordingsVersion: 0,
  }),
  computed: {
    profiles() { return this.catalog ? buildAccentProfiles(this.catalog) : []; },
    left() { return this.profiles.find((point) => point.code === this.leftCode); },
    right() { return this.profiles.find((point) => point.code === this.rightCode); },
    personalDialect() { return asDialect(this.personalEvidence); },
    inspectedDialect() {
      return asDialect([this.left, this.right].find((point) => point?.code === this.infoCode));
    },
    missingSharedPoint() {
      return Boolean((this.request.left && !this.leftCode && !this.leftZone)
        || (this.request.right && !this.rightCode && !this.rightZone));
    },
    recordingPointLabel() { return pointName(this.recordingPoint); },
    personal() { return accentByCode(this.catalog, this.preference?.qualified_code); },
    personalZone() { return isZone(this.preference) ? this.preference : null; },
    personalPoints() {
      if (!this.personalZone) return [];
      return this.profiles.filter((point) => inZone(point, this.personalZone));
    },
    personalEvidence() {
      const chosen = this.personalPoints.find(({ code }) => code === this.personalPointCode);
      return this.personal || chosen;
    },
    personalEvidenceSummary() {
      const { recording_count: recordings, character_count: characters } = this.personalEvidence;
      return [
        recordings ? `${recordings} 段公开录音` : '暂缺本点录音',
        characters ? `${characters} 条单字读音` : '',
      ].filter(Boolean).join(' · ');
    },
    personalLabel() {
      if (this.personalZone) return zoneName(this.personalZone);
      if (this.personal) return microzoneName(this.personal) || pointName(this.personal);
      return this.preference ? readingLocation(this.preference) : '暂未指定口音';
    },
    personalBranch() {
      if (this.personalZone) return subzoneName(this.personalZone);
      const branch = subzoneName(this.personal);
      return branch ? `${branch} / ${pointName(this.personal)}` : '';
    },
    accountName() {
      return isZone(this.account) ? zoneName(this.account) : readingLocation(this.account);
    },
    overridden() { return this.preference && this.preference.id !== this.account?.id; },
    hasTrial() {
      const point = this.personalEvidence;
      if (!point) return false;
      if (point.code === CITY_DIALECT) return this.caps.hasCityTts;
      return this.voices.some((voice) => voice.dialect_code === point.code);
    },
    choices() {
      const valid = new Set(this.profiles.map((point) => point.code));
      return this.all.filter((dialect) => {
        const { qualified_code: code } = dialect;
        if (isZone(dialect)) {
          return this.pickingFor === 'mine' || this.profiles.some((point) => inZone(point, dialect));
        }
        return valid.has(code) || this.profiles.some((point) => point.code.startsWith(`${code}.`));
      });
    },
    pickerTitle() {
      return { left: '选择左边口音', right: '选择右边口音', mine: '查词时优先看哪个口音' }[this.pickingFor]
        || '选择口音';
    },
    pickerValue() {
      if (this.pickingFor === 'mine') return this.preference?.id || '';
      const side = this.sides.find(({ id }) => id === this.pickingFor);
      return side?.point?.id || this.all.find(({ qualified_code: code }) => (
        code === side?.zone
      ))?.id || '';
    },
    canSwitchRecordings() {
      return this.tab === 'compare' && this.left?.id !== this.right?.id
        && this.sides.every(({ point }) => point?.id && point.recording_count > 0);
    },
    sides() {
      return [this.left, this.right].map((point, index) => {
        const id = index ? 'right' : 'left';
        const zone = index ? this.rightZone : this.leftZone;
        const classification = point || zone;
        const zoneLabel = zoneName(zone);
        const microzone = microzoneName(point) || zoneLabel;
        const localClues = Object.values(point?.clues || {}).some(({ basis }) => basis === 'point');
        const survey = this.catalog?.phonology?.points?.some(({ code }) => code === point?.code);
        const measured = localClues || survey || point?.character_count;
        const locationLabel = measured ? '实测地点' : '实际地点';
        return {
          id,
          point,
          zone,
          zoneLabel,
          name: pointName(point),
          microzone,
          branch: subzoneName(classification) || point?.code.split('.').slice(2, -1).join(' · '),
          region: microzone && point ? `${locationLabel} · ${pointName(point)}` : '',
          area: !microzone && !point?.is_unsplit ? point?.dialect_slice?.split(' › ').pop() : '',
          choices: zone ? this.profiles.filter((item) => inZone(item, zone)) : [],
        };
      });
    },
    quizExamples() {
      if (!this.caps.hasTtsVoices) return {};
      return Object.fromEntries(ACCENT_QUESTIONS.map((question) => ([
        question.key, quizExampleSpecs(question, this.profiles, this.evidence, this.voices)
          .filter(({ examples }) => examples.every(({ city }) => !city || this.caps.hasCityTts)),
      ])));
    },
    rows() {
      if (!this.left || !this.right) return [];
      return comparisonRows(this.left, this.right).map((row) => {
        const notes = [...new Set(row.cells.map((cell) => cell.note).filter(Boolean))];
        const question = ACCENT_QUESTIONS.find(({ key }) => key === row.key);
        const cells = row.cells.map((cell, index) => {
          const { id, name, point } = this.sides[index];
          const example = attestedExample(row.key, point, this.evidence, this.voices);
          const ttsPayload = this.exampleSpeech(example);
          return {
            ...cell,
            ...example,
            side: id,
            point,
            name,
            ttsPayload,
            key: `${row.key}-${id}`,
            clue: row.key,
          };
        });
        return {
          ...row, notes, question, cells,
        };
      });
    },
    differenceCount() { return this.rows.filter((row) => row.relation === 'different').length; },
    shownRows() {
      return this.onlyDiff && this.differenceCount
        ? this.rows.filter((row) => row.relation === 'different') : this.rows;
    },
  },
  watch: {
    'caps.hasAccentTts': 'loadVoices',
  },
  onLoad(options = {}) {
    this.request = options;
    this.syncProfile();
    this.show(options.tab);
    this.load();
  },
  onShow() {
    this.visible = true;
    this.syncProfile();
  },
  onHide() {
    this.visible = false;
    this.stop();
  },
  onUnload() {
    this.generation += 1;
    this.stop();
    this.closeRecordings();
  },
  beforeUnmount() {
    this.generation += 1;
    this.stop();
    this.closeRecordings();
  },
  methods: {
    openPage,
    openCitySpeech,
    microzoneName,
    pointName,
    async loadVoices() {
      if (!this.caps.hasAccentTts || !this.catalog) {
        this.voices = [];
        return;
      }
      const { generation } = this;
      try {
        const result = await getAccentVoices();
        if (generation === this.generation && this.caps.hasAccentTts) {
          this.voices = result.sites || [];
        }
      } catch {
        if (generation === this.generation) this.voices = [];
      }
    },
    syncProfile() {
      const owner = resolveSessionUserId();
      const user = typeof getApp === 'function' ? getApp()?.globalData?.userInfo : null;
      const next = owner ? String(owner) : 'guest';
      this.account = owner && String(user?.id) === next ? user.primary_dialect || null : null;
      const preference = primaryAccent();
      if (preference?.qualified_code !== this.preference?.qualified_code) this.personalPointCode = '';
      this.preference = preference;
      if (next !== this.identity && this.catalog) {
        this.picking = false;
        this.closeRecordings();
        this.request = {};
        this.resetPair({});
      }
      this.identity = next;
    },
    resetPair(options) {
      this.infoCode = '';
      const left = readAccentCode(options.left);
      const right = readAccentCode(options.right);
      this.leftZone = isZone(left) ? left : '';
      if (!options.left && isZone(this.preference)) this.leftZone = this.preference.qualified_code;
      this.rightZone = isZone(right) ? right : '';
      [this.leftCode, this.rightCode] = initialComparison(this.catalog, options, this.preference);
    },
    async load() {
      this.generation += 1;
      const { generation } = this;
      this.loading = true;
      this.loadError = false;
      try {
        const [catalog, all] = await Promise.all([loadAccentCatalog(), listAllDialects()]);
        if (generation !== this.generation) return;
        this.catalog = { ...catalog, dialects: accentPoints(catalog) };
        this.all = all;
        if (!this.catalog.dialects.length) return;
        this.resetPair(this.request);
        this.loadVoices();
        const characters = [...new Set(Object.values(samples))].join('');
        if (!characters) return;
        lookupCharacterReadings(characters).then((rows) => {
          if (this.generation !== generation) return;
          this.characterRows = rows;
          this.evidence = Object.fromEntries(rows.map((row) => [
            row.character, row.character_readings || [],
          ]));
        }).catch(() => {});
      } catch {
        if (generation === this.generation) this.loadError = true;
      } finally {
        if (generation === this.generation) this.loading = false;
      }
    },
    show(tab) {
      this.infoCode = '';
      this.stop();
      this.closeRecordings();
      this.tab = tabs.some((item) => item.key === tab) ? tab : 'compare';
      if (this.tab === 'quiz') this.beganQuiz = true;
      this.scrollTarget = '';
      this.$nextTick(() => { this.scrollTarget = 'accent-top'; });
    },
    publicShareOptions() {
      if (this.tab === 'quiz') return { tab: 'quiz' };
      return this.tab === 'compare' && this.left && this.right && this.left.code !== this.right.code
        ? { left: this.left.code, right: this.right.code } : {};
    },
    choose(side, mode = 'accent') {
      this.stop();
      this.closeRecordings();
      this.pickingFor = side;
      this.pickerMode = mode;
      this.picking = true;
    },
    picked({ dialect }) {
      if (isZone(dialect)) {
        if (this.pickingFor === 'mine') this.savePreference(dialect);
        else {
          const side = this.pickingFor === 'right' ? 'right' : 'left';
          this[`${side}Zone`] = dialect.qualified_code;
          this[`${side}Code`] = '';
          this.expanded = '';
          this.onlyDiff = false;
        }
        return;
      }
      const point = accentByCode(this.catalog, dialect?.qualified_code);
      if (!point) {
        notifyError('请再选到具体口音点。');
        return;
      }
      if (this.pickingFor === 'mine') this.prefer(point);
      else this.selectComparisonPoint(this.pickingFor, point);
    },
    selectComparisonPoint(side, point) {
      const other = side === 'right' ? 'left' : 'right';
      const code = `${side}Code`;
      const otherCode = `${other}Code`;
      if (point.code === this[code]) return;
      if (point.code === this[otherCode] && !this[code]) {
        notifyError('两边请选择不同口音点。');
        return;
      }
      this.stop();
      this.closeRecordings();
      if (point.code === this[otherCode]) {
        this[otherCode] = this[code];
        if (!inZone(this[otherCode], this[`${other}Zone`])) this[`${other}Zone`] = '';
      }
      this[code] = point.code;
      if (!inZone(point, this[`${side}Zone`])) this[`${side}Zone`] = '';
      this.infoCode = '';
      this.expanded = '';
      this.onlyDiff = false;
    },
    openPersonalLookup() {
      if (this.personalEvidence?.character_count && this.caps.hasVoiceLookup) {
        openPage(ROUTES.voiceLookup, { accent: this.personalEvidence.code });
      }
    },
    selectPersonalPoint(point) {
      this.stop();
      this.closeRecordings();
      this.personalPointCode = point.code;
    },
    compareMeasured({ left, right }) {
      if (left === right || ![left, right].every(
        (code) => accentByCode(this.catalog, code),
      )) return;
      this.resetPair({ left, right });
      this.expanded = '';
      this.onlyDiff = false;
      this.show('compare');
    },
    compareWith(point) {
      const right = [this.personal?.code, this.rightCode, this.leftCode]
        .find((code) => code && code !== point.code);
      this.resetPair({ left: point.code, right });
      this.expanded = '';
      this.onlyDiff = false;
      this.show('compare');
    },
    prefer(point) { this.savePreference(asDialect(point)); },
    savePreference(dialect) {
      const value = setReadingAccent(dialect);
      if (!value) {
        notifyError('还没有取得当前身份，请稍后再选。');
        return;
      }
      this.preference = value;
      this.personalPointCode = '';
      this.show('mine');
      notifySuccess('已更新查词口音');
    },
    clear() {
      clearReadingAccent();
      this.preference = primaryAccent();
      this.personalPointCode = '';
      notifySuccess('已恢复默认读音排序');
    },
    listenAt(point) {
      if (!point?.id || this.recordingPoint?.id === point.id) return undefined;
      this.stop();
      this.closeRecordings();
      this.recordingPoint = point;
      this.scrollTarget = '';
      this.$nextTick(() => { this.scrollTarget = 'point-recordings'; });
      return this.loadRecordings();
    },
    closeRecordings() {
      this.recordingsVersion += 1;
      this.recordingPoint = null;
      this.recordings = [];
      this.recordingsPage = 0;
      this.recordingsBusy = false;
      this.recordingsMore = false;
      this.recordingsError = false;
    },
    async loadRecordings() {
      if (!this.recordingPoint || this.recordingsBusy) return;
      const { id } = this.recordingPoint;
      this.recordingsVersion += 1;
      const token = this.recordingsVersion;
      this.recordingsBusy = true;
      this.recordingsError = false;
      try {
        const result = await listRecordings({
          dialect_id: id, dialect_scope: 'exact', status: 'published', page: this.recordingsPage + 1, page_size: 20,
        });
        if (this.recordingsVersion !== token) return;
        const seen = new Set(this.recordings.map((item) => item.id));
        pageResults(result).forEach((item) => {
          if (!item.id || !item.visibility || item.status !== 'published' || !item.audio_url?.trim()
            || String(item.usage_dialect?.id) !== String(id) || seen.has(item.id)) return;
          seen.add(item.id);
          this.recordings.push(item);
        });
        this.recordingsMore = Boolean(result?.next);
        this.recordingsPage += 1;
      } catch {
        if (this.recordingsVersion === token) this.recordingsError = true;
      } finally {
        if (this.recordingsVersion === token) this.recordingsBusy = false;
      }
    },
    openRecording(id) {
      if (this.recordings.some((item) => item.id === id)) goRecordingDetail(id);
    },
    stop() {
      this.$refs.toneFlow?.stop();
      (this.$refs.contrastPlayers || []).forEach((player) => player.stopPlayback());
    },
    exampleSpeech(example) {
      if (!example) return null;
      const {
        point, sound, sample, city, voice,
      } = example;
      if (city ? !this.caps.hasCityTts : !voice) return null;
      return {
        text: city ? sound.ipa : sample,
        expectedIpa: sound.ipa,
        normalizeLegacyIpa: true,
        style: 'citation',
        notation: city ? 'ipa' : 'text',
        dialect: point.code,
        site: voice,
      };
    },
  },
};
</script>

<style scoped>
.accent-page {
  width: 100%;
  max-width: 1060rpx;
  box-sizing: border-box;
  margin: 0 auto;
  padding: 18rpx 26rpx calc(80rpx + env(safe-area-inset-bottom));
  color: var(--text-color);
  line-height: 1.55;
}
.accent-page, .stack, .panel, .point, .contrast-cell, .point-pick, .annotation {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}
.tab-track, .actions, .section-head, .pair { display: flex; align-items: center; gap: 14rpx; }
.tab-track {
  position: sticky;
  top: 0;
  z-index: 4;
  background: var(--page-color);
  padding: 8rpx 0;
  /* Fill the scroll container's top inset when the tabs stick. */
  box-shadow: 0 -28rpx 0 var(--page-color);
}
.mode { flex: 1; min-width: 0; }
.actions { flex-wrap: wrap; }
.section-head { justify-content: space-between; }
.panel {
  background: var(--surface-color);
  padding: 26rpx;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-color);
}
.title { font-size: 38rpx; line-height: 1.3; font-weight: 750; }
.section-title { font-weight: 700; font-size: 31rpx; }
.caption, .point-label { color: var(--muted-color); font-size: 24rpx; line-height: 1.5; }
.body { font-size: 28rpx; }
.pair { align-items: stretch; }
.point, .contrast-cell { flex: 1; min-width: 0; overflow-wrap: anywhere; align-items: flex-start; }
.point {
  gap: 8rpx;
  border-radius: var(--radius-lg);
  background: var(--accent-subtle-color);
  padding: 19rpx 16rpx;
  justify-content: space-between;
}
.point--right { background: var(--surface-subtle-color); }
.point-pick { width: 100%; gap: 4rpx; cursor: pointer; }
.branch, .point-label, .spelling { font-size: 24rpx; color: var(--accent-color); font-weight: 650; }
.point-name {
  font-size: 39rpx;
  font-family: 'Songti SC', SimSun, serif;
  font-weight: 750;
  line-height: 1.28;
  padding: 8rpx 0;
}
.point .caption { font-size: 22rpx; }
.contrast { gap: 20rpx; }
.contrast-title { font-size: 30rpx; font-weight: 700; }
.contrast-cell { gap: 8rpx; }
.contrast-cell + .contrast-cell { padding-left: 18rpx; border-left: 1px solid var(--border-color); }
.point-label { font-size: 22rpx; }
.example-glyph { font-size: 42rpx; font-weight: 700; line-height: 1.2; }
.example-ipa { font-size: 24rpx; color: var(--muted-color); overflow-wrap: anywhere; }
.reading, .annotation { font-size: 27rpx; }
.badge {
  color: var(--muted-color);
  background: var(--surface-subtle-color);
  font-size: 22rpx;
  padding: 5rpx 12rpx;
  border-radius: var(--radius-sm);
  flex-shrink: 0;
}
.badge--diff { background: var(--accent-subtle-color); color: var(--accent-color); }
.annotation {
  color: var(--text-secondary-color);
  border-top: 1px solid var(--border-color);
  padding-top: 15rpx;
}
</style>
