<template>
  <view class="sound-lookup">
    <view v-if="searchResults">
      <text class="sound-lookup__count">
        按读音筛选
      </text>
      <scroll-view
        scroll-x
        class="sound-lookup__strip"
      >
        <view class="sound-lookup__chips">
          <BaseButton
            class="sound-lookup__chip"
            size="small"
            :variant="hasSelection ? 'light' : 'primary'"
            text="全部结果"
            @click="select({})"
          />
          <BaseButton
            v-for="row in choices"
            :key="row.key"
            class="sound-lookup__chip"
            size="small"
            :variant="row.selected ? 'primary' : 'light'"
            :text="row.form + ' · ' + row.label"
            @click="select(row.selection)"
          />
        </view>
      </scroll-view>
    </view>
    <text v-else>
      从这份资料的例字里按本调找字。请选择至少一项。
    </text>
    <view
      v-if="!searchResults || hasSelection"
      class="sound-lookup__controls"
    >
      <BaseButton
        v-for="field in fields"
        :key="field.key"
        size="small"
        :variant="selection[field.key] ? 'primary' : 'light'"
        :text="`${field.label} · ${selectedLabel(field)}`"
        aria-haspopup="dialog"
        @click="openPicker(field)"
      />
      <BaseButton
        v-if="hasSelection && (!searchResults || dialect)"
        size="small"
        variant="ghost"
        :text="searchResults ? '按声韵调找字' : '清空条件'"
        @click="searchResults ? $emit('lookup', selection) : select({})"
      />
    </view>

    <t-picker
      :visible="pickerVisible"
      :value="[selection[activeField?.key] || '']"
      :title="activeField ? `选择${activeField.label}` : ''"
      @confirm="choose"
      @close="pickerVisible = false"
    >
      <t-picker-item :options="activeField?.options || []" />
    </t-picker>

    <view
      v-if="!searchResults && hasSelection"
      aria-live="polite"
    >
      <EmptyState
        v-if="!results.length"
        title="这份资料里没有符合条件的例字"
        description="可以放宽一项条件，或清空后重新选择。"
        action-text="清空条件"
        @action="select({})"
      />
      <view v-else>
        <text class="sound-lookup__count">
          找到 {{ results.length }} 条字音
        </text>
        <UniversalLexiconRow
          v-for="(row, index) in results"
          :key="index"
          class="sound-lookup__row"
        >
          <view class="sound-lookup__reading">
            <text class="sound-lookup__character">
              {{ row.character }}
            </text>
            <InlinePhonetic
              ref="readingPlayers"
              :romanization="row.form"
              :recording-id="row.recording_id || null"
              size="sm"
            />
          </view>
          <template #actions>
            <view class="sound-lookup__controls">
              <BaseButton
                v-if="row.entry_id"
                size="small"
                variant="ghost"
                text="查看关联词条"
                @click="goEntryDetail(row.entry_id)"
              />
              <BaseButton
                v-else
                size="small"
                variant="ghost"
                text="按字查词"
                @click="searchByCharacter(row.character)"
              />
            </view>
          </template>
        </UniversalLexiconRow>
      </view>
    </view>
  </view>
</template>

<script>
import UniversalLexiconRow from '@/components/lexicon/UniversalLexiconRow.vue';
import TPicker from '@tdesign/uniapp/picker/picker.vue';
import TPickerItem from '@tdesign/uniapp/picker-item/picker-item.vue';
import BaseButton from '@/components/BaseButton.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import EmptyState from '@/components/EmptyState.vue';
import {
  goEntryDetail, openPage, ROUTES,
} from '@/services/navigation';

import { matchesSound, soundFields } from '@/services/localTools';

export default {
  components: {
    UniversalLexiconRow,
    BaseButton,
    EmptyState,
    InlinePhonetic,
    TPicker,
    TPickerItem,
  },
  props: {
    searchResults: Boolean,
    initialSelection: { type: Object, default: () => ({}) },
    rows: { type: Array, required: true },
    dialect: { type: String, required: true },
  },
  emits: ['filter', 'lookup'],
  data() {
    return { activeField: null, pickerVisible: false, selection: { ...this.initialSelection } };
  },
  computed: {
    choices() {
      const forms = new Map();
      this.rows.forEach((row) => {
        const region = row.dialect.id;
        const key = [row.profile, region, row.form].join('|');
        if (forms.has(key)) return;
        const selection = { region };
        soundFields.forEach(({ key: field }) => { selection[field] = `:${row[field]}`; });
        const selected = Object.keys(selection).every((field) => (
          selection[field] === this.selection[field]
        ));
        forms.set(key, {
          key,
          form: row.form,
          label: `${row.kind === 'plan' ? '精确匹配' : row.label} · ${row.dialect.name}`,
          selected,
          selection,
        });
      });
      return [...forms.values()];
    },
    fields() {
      const rows = this.searchResults
        ? this.rows.filter((row) => row.dialect.id === this.selection.region) : this.rows;
      return soundFields.map((field) => {
        const values = [...new Set(rows.map((row) => row[field.key]))].sort();
        return {
          ...field,
          options: [
            { label: '不限', value: '' },
            ...values.map((value) => ({ label: value || '零声母', value: `:${value}` })),
          ],
        };
      });
    },
    hasSelection() {
      return soundFields.some(({ key }) => this.selection[key]);
    },
    results() {
      return this.rows.filter((row) => matchesSound(row, this.selection));
    },
  },
  methods: {
    goEntryDetail,
    stopPlayback() {
      (this.$refs.readingPlayers || []).forEach((player) => player.stopPlayback());
    },
    openPicker(field) {
      this.activeField = field;
      this.pickerVisible = true;
    },
    selectedLabel(field) {
      const chosen = this.selection[field.key];
      if (!chosen) return '不限';
      return chosen.slice(1) || '零声母';
    },
    select(selection) {
      this.selection = soundFields.some(({ key }) => selection[key]) ? { ...selection } : {};
      this.$emit('filter', this.hasSelection ? this.selection : null);
    },
    choose({ value }) {
      if (!this.activeField) return;
      const [chosen] = value;
      this.select({ ...this.selection, [this.activeField.key]: chosen });
      this.pickerVisible = false;
    },
    searchByCharacter(character) {
      openPage(ROUTES.search, {
        sound_lookup: JSON.stringify({ keywords: character, dialect: this.dialect }),
      });
    },
  },
};
</script>

<style scoped>
.sound-lookup__strip {
  width: 100%;
  margin-top: var(--space-1);
}

.sound-lookup__chips {
  display: inline-flex;
  width: max-content;
  gap: var(--space-2);
  white-space: nowrap;
}

.sound-lookup__chip {
  flex: none;
  white-space: nowrap;
}

.sound-lookup {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.sound-lookup__controls,
.sound-lookup__reading,
.sound-lookup__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.sound-lookup__count {
  font-weight: 600;
}

.sound-lookup__row {
  justify-content: space-between;
  padding: var(--space-2) 0;
  border-bottom: 1px solid var(--border-color);
}

.sound-lookup__character {
  font-size: var(--font-size-lg);
  font-weight: 700;
}
</style>
