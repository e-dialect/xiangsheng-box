<template>
  <view
    v-if="candidates.length || closedWithClips"
    class="family-atlas"
  >
    <BaseButton
      v-if="!expanded || failed"
      class="family-atlas__toggle"
      icon="location"
      size="small"
      :variant="opened ? 'primary' : 'ghost'"
      :aria-expanded="String(opened)"
      :loading="loading"
      :text="failed ? '重试口音地图' : '口音地图'"
      @click="toggle"
    />
    <template v-if="opened && atlas">
      <text class="family-atlas__note">
        <text v-if="family.selection?.speech">
          {{ family.selection.dialect.name }} · 规则推导 {{ family.selection.spelling }} ·
        </text>
        {{ selectedReading || '口音代表点' }}{{ family.selection?.inferred ? ' · 仅标原读，推读未标点' : '' }}
      </text>
      <DialectMap
        preview
        layer="dialect"
        :points="locations.mapPoints"
        :bounds="atlas.bounds"
        :basemap="atlas.basemap"
        :administrative="atlas.administrative"
        :attribution="atlas.attribution"
        :attribution-url="atlas.attributionUrl"
        :previews="locations.previews"
        :marker-labels="locations.labels"
        :selected-id="selectedId"
        :active-id="playingId"
        @select="select"
      >
        <template #tour>
          <BaseButton
            v-if="queue.length"
            size="small"
            :text="tour ? '停止巡音' : '巡音连播'"
            @click="toggleTour"
          />
        </template>
      </DialectMap>
      <text
        v-if="failure"
        class="family-atlas__note"
        role="status"
      >
        录音暂时无法播放
      </text>
      <view
        v-if="choices.length > 1"
        class="family-atlas__choices"
        role="group"
        aria-label="选择这个地点的口音"
      >
        <BaseButton
          v-for="item in choices"
          :key="item.sound.key"
          size="small"
          :text="accentLocation(item) + ' · ' + item.label"
          :variant="activeKey === item.sound.key ? 'primary' : 'ghost'"
          :aria-pressed="String(activeKey === item.sound.key)"
          @click="choose(item)"
        />
      </view>
    </template>
  </view>
</template>

<script>
import { markRaw } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { getDialectAtlas } from '@/services/lexicon';
import audioPlayer from '@/services/audioPlayer';
import { canPlayRecording, forgetUnavailable } from '@/services/playbackAvailability';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { productProfile } from '@/services/productProfile';
import { atlasPointId, projectAtlasPoints } from '@/utils/dialectAtlas';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import { atlasAccentLabel, canonicalDialectCode } from '@/utils/dialectTree';
import { isPublicWordRecording, recordedDraft, sameRecordingDialect } from '@/utils/entryPhoneticGrouper';
import { readingRoot } from '@/utils/regionalReadings';
import readingLabels from '@/utils/readingLabels';
import DialectMap from './DialectMap.vue';
import readingTab from './readingTab';

function isPoint(dialect) {
  const code = canonicalDialectCode(dialect?.qualified_code);
  if (!code) return Number(dialect?.id) > 0;
  return code !== readingRoot(dialect)
    && code !== canonicalDialectCode(productProfile.default_dialect);
}

// The word adapter attaches only an unambiguous matching recording. An old
// recording variant may still be a draft even after the audio was reviewed.
function clipIds({
  variant, dialect, recordings, forms,
}) {
  if (forms?.length > 1) return [];
  return (recordings || []).filter((clip) => (
    isPublicWordRecording(clip)
      && (clip.link_role === 'primary' || clip.entry_links?.some((link) => (
        link.role === 'primary' && link.is_current && link.status === 'accepted'
      )))
      && sameRecordingDialect(dialect, clip.usage_dialect || clip.region)
      && (!clip.region || sameRecordingDialect(dialect, clip.region))
      && (variant.status === 'reviewed' || recordedDraft(variant, clip))
  )).map(({ id }) => id);
}

function documented(sound) {
  const { variant, dialect } = sound;
  if (!variant || !isPoint(dialect) || sound.inferred || sound.questionable || sound.disputed
    || variant.inferred || variant.questionable || sound.stratumConflict
    || (sound.entry?.status && sound.entry.status !== 'reviewed')
    || sound.senses?.some((sense) => sense.revision?.questionable)
    || !['reviewed', 'draft'].includes(variant.status)
    || /推导|推测|拟音|待核|未核/u.test(variant.plan_note || '')) return false;
  return [variant.region, variant.dialect].every((source) => (
    !source || sameRecordingDialect(dialect, source)
  ));
}

// Retain administrative reference points only. An unrelated word, clip or
// recording address must never become a marker or be used to locate a reading.
function background(data) {
  const { bounds, basemap, administrative } = data || {};
  const points = projectAtlasPoints(data.points || [], bounds).flatMap(({ point }) => {
    if (!atlasPointId(point) || (point.kind && point.kind !== 'dialect')) return [];
    const {
      id, code, name, full_name: fullName, longitude, latitude, dialects,
    } = point;
    return [{
      id,
      code,
      name,
      full_name: fullName,
      longitude,
      latitude,
      dialects: (dialects || []).filter(isPoint),
    }];
  });
  return {
    points,
    bounds,
    basemap,
    administrative,
    attribution: data.attribution || basemap?.attribution || '',
    attributionUrl: data.attribution_url || '',
  };
}

let instance = 0;

export default {
  components: { BaseButton, DialectMap },
  props: {
    family: { type: Object, default: null },
    expanded: Boolean,
    active: { type: Boolean, default: true },
    activeKey: { type: String, default: '' },
    activePrefix: { type: String, default: '' },
  },
  emits: ['choose', 'request-record', 'select-dialect'],
  data() {
    instance += 1;
    return {
      opened: this.expanded,
      loading: false,
      failed: false,
      atlas: null,
      focus: '',
      prefix: `atlas-${instance}-`,
      available: {},
      playing: '',
      tour: false,
      failure: false,
    };
  },
  computed: {
    closedWithClips() { return !this.opened && this.originals.some((row) => row.ids.length); },
    originals() {
      const sounds = (this.family?.members || []).filter(documented);
      const unique = new Map(sounds.map((sound) => [sound.key, sound]));
      return [...unique.values()].map((sound) => ({
        sound, ids: clipIds(sound), uid: this.prefix + sound.key,
      }));
    },
    visible() { return this.opened && this.active && Boolean(this.originals.length); },
    probeKey() {
      return this.visible ? JSON.stringify(this.originals.map(({ uid, ids }) => [uid, ids])) : '';
    },
    allCandidates() {
      const result = [];
      this.originals.forEach(({ sound, ids, uid }) => {
        const recordingId = ids.find((id) => this.available[id]);
        if (!recordingId && sound.variant.status !== 'reviewed') return;
        const tab = readingTab({ ...sound, projection: null });
        const label = tab.units.map((unit) => unit.text).filter(Boolean).join(' ');
        if ((!label || label === '读音待核') && !recordingId) return;
        const location = atlasAccentLabel(sound.dialect, sound.region);
        result.push({
          sound, label: label || '实录', location, recordingId, uid, silent: !ids.length,
        });
      });
      return result;
    },
    candidates() {
      return this.allCandidates
        .filter(({ sound }) => matchesDialect(sound.dialect, this.activePrefix));
    },
    queue() { return this.candidates.filter((row) => row.recordingId); },
    playingId() {
      return [...this.locations.matches].find(([, rows]) => (
        rows.some(({ uid }) => uid === this.playing)
      ))?.[0] || '';
    },
    locations() {
      const mapPoints = [];
      const matches = new Map();
      const captions = [];
      const mapped = new Set();
      const shades = new Map();
      const add = (point, rows) => {
        const id = atlasPointId(point);
        if (matches.has(id) || !rows.length) return;
        rows.forEach(({ uid }) => mapped.add(uid));
        matches.set(id, rows);
        const accentLabels = rows.map(this.accentLocation);
        const { dialects, ...place } = point;
        // This layer compares pronunciations, so the legend names the accent.
        const name = accentLabels.filter(Boolean).join('、') || place.name;
        mapPoints.push({ ...place, accentLabels });
        const readings = [...new Set(rows.map((item) => item.label))];
        const silent = rows.every((row) => row.silent);
        const writing = readings.join('、');
        if (!shades.has(writing)) shades.set(writing, shades.size % 3);
        const shade = shades.get(writing);
        captions.push([id, {
          pointId: id,
          location: name,
          accentTitle: name,
          writing: [...writing].length <= 7 ? writing : name,
          reading: writing,
          silent,
          shape: ['round', 'square', 'ring'][shade],
          writings: readings,
          color: ['var(--accent-color)', 'var(--gilt-color)', 'var(--text-color)'][shade],
        }]);
      };
      (this.atlas?.points || []).forEach((point) => {
        add(point, this.candidates.filter(({ sound }) => point.dialects.some((dialect) => (
          sameRecordingDialect(dialect, sound.dialect)
        ))));
      });
      this.allCandidates.forEach(({ sound, uid }, index) => {
        if (mapped.has(uid) || !matchesDialect(sound.dialect, this.activePrefix)) return;
        add({ code: `local:${index}` }, this.candidates.filter((item) => (
          !mapped.has(item.uid) && sameRecordingDialect(sound.dialect, item.sound.dialect)
        )));
      });
      return {
        mapPoints,
        matches,
        previews: Object.fromEntries(captions),
        labels: Object.fromEntries(captions.map(([key, row]) => [key, row.writing])),
      };
    },
    selectedReading() {
      const row = this.choices.find(({ sound }) => sound.key === this.activeKey);
      return row ? [row.location, row.label].filter(Boolean).join(' · ') : '';
    },
    selectedId() {
      if (this.locations.matches.has(this.focus)) return this.focus;
      return [...this.locations.matches].find(([, items]) => (
        items.some(({ sound }) => sound.key === this.activeKey)
      ))?.[0] || '';
    },
    choices() { return this.locations.matches.get(this.selectedId) || []; },
    accentLocation() {
      const point = ({ sound }) => (sound.variant?.status === 'reviewed' ? sound.dialect : null);
      const label = readingLabels(this.candidates.map(point));
      return (item) => label(point(item)) || item.location;
    },
  },
  watch: {
    'family.key': function resetMap() {
      this.stopPlayback();
      this.opened = this.expanded;
      this.focus = '';
    },
    activePrefix() {
      this.focus = '';
      if (this.tour || !this.queue.some(({ uid }) => uid === this.playing)) this.stopPlayback();
    },
    activeKey(key) {
      if (!this.choices.some(({ sound }) => sound.key === key)) this.focus = '';
      if (this.playing && this.playing !== this.prefix + key) this.stopPlayback();
    },
    probeKey: {
      immediate: true,
      async handler(key) {
        this.stopPlayback();
        const token = {};
        this.pending = token;
        this.available = {};
        if (!key) return;
        this.load();
        const ids = [...new Set(this.originals.flatMap((row) => row.ids))];
        const checks = await Promise.all(ids.map(async (id) => [id, await canPlayRecording(id)]));
        if (this.pending === token) this.available = Object.fromEntries(checks);
      },
    },
  },
  mounted() {
    this.unsubscribe = audioPlayer.subscribe(({ uid, queue, phase }) => {
      this.playing = uid.startsWith(this.prefix) ? uid : '';
      this.tour = Boolean(this.playing && queue);
      const item = this.queue.find((row) => row.uid === uid);
      if (this.tour && item && phase === 'playing') this.$emit('choose', item.sound);
    });
  },
  beforeUnmount() {
    this.pending = null;
    this.unsubscribe?.();
    this.stopPlayback();
  },
  methods: {
    stopPlayback() { if (this.playing) audioPlayer.stop(this.playing); },
    toggle() {
      if (this.failed) this.load();
      else this.opened = !this.opened;
    },
    async load() {
      if (this.loading || (this.atlas && !this.failed)) return;
      this.loading = true;
      this.failed = false;
      try {
        this.atlas = markRaw(background(await getDialectAtlas({ reference: true })));
      } catch {
        this.atlas = { points: [] };
        this.failed = true;
      } finally { this.loading = false; }
    },
    unavailable(recordingId) {
      forgetUnavailable({ recordingId });
      this.failure = true;
      this.available[recordingId] = false;
    },
    toggleTour() {
      if (!this.active) return;
      if (this.tour) { this.stopPlayback(); return; }
      this.failure = false;
      const ids = new Map(this.queue.map((row) => [row.uid, row.recordingId]));
      audioPlayer.playQueue(this.queue, (_error, uid) => this.unavailable(ids.get(uid)), {
        shared: true,
      });
    },
    choose({
      uid, sound, recordingId, silent,
    }) {
      if (!this.active) return;
      this.failure = false;
      this.$emit('choose', sound);
      if (sound.dialect?.qualified_code) this.$emit('select-dialect', sound.dialect.qualified_code);
      if (recordingId) {
        audioPlayer.togglePlay(uid, { recordingId }, () => this.unavailable(recordingId), {
          shared: true,
        });
      } else {
        this.stopPlayback();
        if (silent && isCapabilityEnabled(CAPABILITIES.RECORDING)) {
          this.$emit('request-record', sound);
        }
      }
    },
    select(point) {
      const id = atlasPointId(point);
      const rows = this.locations.matches.get(id);
      if (!rows) return;
      this.focus = id;
      if (rows.length === 1) this.choose(rows[0]);
    },
  },
};
</script>

<style scoped>
.family-atlas {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  min-width: 0;
}
.family-atlas__toggle { justify-self: start; margin-inline: 0; }
.family-atlas__note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.family-atlas__choices { display: flex; flex-wrap: wrap; gap: var(--space-2); }
</style>
