<template>
  <view
    v-if="groups.length"
    class="clip-switch"
  >
    <view
      v-for="group in groups"
      :key="group.key"
      class="clip-switch__group"
    >
      <text class="clip-switch__label">
        {{ group.label }}
      </text>
      <scroll-view
        scroll-x
        class="clip-switch__scroll"
        :scroll-into-view="group.key + recording.id"
      >
        <view
          class="clip-switch__strip"
          role="tablist"
          :aria-label="group.label"
        >
          <view
            v-for="item in group.rows"
            :id="group.key + item.id"
            :key="item.id"
            class="clip-switch__tab"
            :class="{ 'clip-switch__tab--active': item.active }"
            role="tab"
            :aria-selected="String(item.active)"
            :aria-label="item.label"
            :title="item.label"
            tabindex="0"
            @click="choose(item)"
            @keydown.enter.space.prevent="choose(item)"
          >
            <text class="clip-switch__caption">
              {{ item.main }}
            </text>
            <view
              v-if="item.sub || item.mark"
              class="clip-switch__hint"
            >
              <text v-if="item.sub">
                {{ item.sub }}
              </text>
              <ReadingStratumBadge
                v-if="item.mark"
                :stratum="item.mark"
              />
            </view>
          </view>
        </view>
      </scroll-view>
    </view>
  </view>
</template>
<script>
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import { listRecordings, pageResults } from '@/services/entryRecording';
import { canPlayRecording } from '@/services/playbackAvailability';
import { recordingCaption } from '@/services/recordingTabs';

function tabGroup(key, label, rows, selected) {
  if (rows.length < 2) return null;
  const tabs = rows.map((row) => {
    const main = (key === 'word' ? row.place : row.title) || row.place || '录音';
    const showSound = key === 'word' || !row.title;
    return {
      id: row.id,
      main,
      sub: showSound ? row.sound : row.place,
      mark: showSound ? row.readingLabel : '',
      active: selected === row.id,
    };
  });
  const labels = tabs.map((tab) => [tab.main, tab.sub, tab.mark].filter(Boolean).join(' · '));
  const counts = new Map();
  const items = tabs.map((tab, i) => {
    let { main } = tab;
    const name = labels[i];
    if (labels.indexOf(name) !== labels.lastIndexOf(name)) {
      counts.set(name, (counts.get(name) || 0) + 1);
      main += ` ${counts.get(name)}`;
    }
    return { ...tab, main, label: [main, tab.sub, tab.mark].filter(Boolean).join(' · ') };
  });
  return { key, label, rows: items };
}

export default {
  components: { ReadingStratumBadge },
  props: {
    recording: { type: Object, required: true },
    feed: { type: Array, default: () => [] },
  },
  emits: ['choose'],
  data: () => ({ groups: [], version: 0 }),
  watch: {
    recording: { immediate: true, handler: 'load' },
  },
  beforeUnmount() { this.version += 1; },
  methods: {
    choose(item) {
      if (!item.active) this.$emit('choose', item.id);
    },
    async load() {
      this.groups = [];
      this.version += 1;
      const { version } = this;
      const current = recordingCaption(this.recording);
      if (!current) return;
      const words = new Map([[current.id, current]]);
      if (current.entry) {
        try {
          const result = await listRecordings({
            entry_id: current.entry,
            recording_type: 'word',
            public: true,
            role: 'primary',
            status: 'published',
            page_size: 40,
          });
          if (version !== this.version) return;
          pageResults(result).map(recordingCaption).forEach((row) => {
            if (row?.entry === current.entry && row.id !== current.id) words.set(row.id, row);
          });
        } catch { /* The listen feed can still be switched independently. */ }
      }
      const feed = new Map(this.feed.map((item) => [item.id, item]));
      feed.set(current.id, current);
      const ids = [...new Set([...words.keys(), ...feed.keys()])];
      if (ids.length < 2) return;
      const allowed = new Set(await Promise.all(ids.map(async (id) => (
        await canPlayRecording(id) ? id : null
      ))));
      if (version !== this.version || !allowed.has(current.id)) return;
      const playable = ({ id }) => allowed.has(id);
      const same = [...words.values()].filter(playable).sort((a, b) => a.id - b.id);
      const related = [...feed.values()].filter(playable);
      this.groups = [
        tabGroup('word', '同词', same, current.id),
        related.some((row) => !words.has(row.id)) && tabGroup('feed', '列表', related, current.id),
      ].filter(Boolean);
    },
  },
};
</script>
<style scoped>
.clip-switch, .clip-switch__group, .clip-switch__strip, .clip-switch__tab {
  display: flex;
  gap: var(--space-2);
  min-width: 0;
}
.clip-switch { flex-direction: column; max-width: 100%; }
.clip-switch__group { align-items: center; }
.clip-switch__label, .clip-switch__hint { font-size: var(--font-size-xs); }
.clip-switch__label { flex-shrink: 0; color: var(--muted-color); }
.clip-switch__scroll { flex: 1; min-width: 0; width: 0; white-space: nowrap; }
.clip-switch__strip { padding: 4px; }
.clip-switch__tab {
  flex: none;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
  min-height: 40px;
  max-width: 11em;
  padding: 5px 12px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  color: var(--text-color);
  font-size: var(--font-size-sm);
  cursor: pointer;
}
.clip-switch__caption, .clip-switch__hint {
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}
.clip-switch__hint {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}
.clip-switch__hint :deep(.reading-stratum) { background: var(--surface-color); }
.clip-switch__tab--active {
  background: var(--accent-color);
  border-color: var(--accent-color);
  color: var(--on-accent-color);
}
.clip-switch__tab:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 2px; }
</style>
