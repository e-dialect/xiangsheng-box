<template>
  <view
    v-if="eligible"
    class="register"
  >
    <text
      v-if="sent"
      role="status"
    >
      文白建议已提交，待审核
    </text>
    <BaseButton
      v-else-if="!open"
      icon="edit"
      size="small"
      variant="ghost"
      toolbar
      :title="label"
      :aria-label="label"
      :loading="posting"
      @click="open = true"
    />
    <view
      v-else
      class="register__editor"
      role="group"
      :aria-label="label"
    >
      <view class="register__word">
        <view
          v-for="(unit, index) in units"
          :key="index"
          class="register__unit"
        >
          <text v-if="syllables[index]">
            {{ syllables[index] }}
          </text>
          <text class="register__character">
            {{ unit.character }}
          </text>
          <ReadingStratumBadge
            v-if="marks[index]"
            :stratum="marks[index]"
          />
          <view
            v-else
            class="register__options"
          >
            <view
              v-for="kind in kinds"
              :key="kind.id"
              class="register__choice"
              role="button"
              tabindex="0"
              :class="{ selected: unit.stratum === kind.id }"
              :aria-disabled="String(posting)"
              :aria-pressed="String(unit.stratum === kind.id)"
              :aria-label="`第${index + 1}字${unit.character}，${kind.label}读`"
              :title="kind.label + '读'"
              @click="choose(index, kind.id)"
              @keydown.enter.space.stop.prevent="choose(index, kind.id)"
            >
              <ReadingStratumBadge :stratum="kind.id" />
            </view>
          </view>
        </view>
      </view>
      <BaseField
        v-model="reason"
        name="reason"
        label="理由（选填）"
        :disabled="posting"
        :maxlength="400"
        type="textarea"
      />
      <view class="register__actions">
        <BaseButton
          size="small"
          variant="ghost"
          text="取消"
          :disabled="posting"
          @click="discard"
        />
        <BaseButton
          size="small"
          text="提交审核"
          :loading="posting"
          :disabled="!valid"
          @click="send"
        />
      </view>
    </view>
  </view>
</template>

<script>
import { reactive } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import { hanCharacters } from '@/utils/pronunciationAlignment';
import { readingMarks } from '@/utils/wordRegister';
import { readAppSession } from '@/services/session';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import {
  observeStationActions, refreshStationActionOnDenial, stationActionEnabled,
} from '@/services/capabilities';
import { request } from '@/utils/httpClient';
import { notify } from '@/services/feedback';

// Keep a second instance of the same reading from posting while navigating
// between accents. Only the session, reading identifiers and state are kept.
const pending = reactive(new Map());
const owner = () => String(readAppSession().id || '');
const kinds = [{ id: 'literary', label: '文' }, { id: 'colloquial', label: '白' }];

export default {
  components: { BaseButton, BaseField, ReadingStratumBadge },
  props: {
    group: { type: Object, required: true },
    drafts: { type: Map, default: null },
  },
  data: () => ({
    kinds, open: false, reason: '', picks: [], revision: 0,
  }),
  computed: {
    variant() { return this.group.variant; },
    writing() { return this.group.writing; },
    characters() { return hanCharacters(this.writing); },
    dialectId() { return this.group.dialect?.id; },
    regions() {
      return [...new Set([this.dialectId, this.group.entryDialectId].filter(Boolean))];
    },
    syllables() {
      const forms = (this.group.layout?.blocks || []).flatMap((b) => b.rows || [b.form]);
      const aligned = forms.find((item) => item?.syllables?.length === this.characters.length);
      return aligned?.syllables || [];
    },
    label() {
      const v = this.variant;
      const sound = v.plan_romanization || v.base_romanization || v.ipa || v.surface_romanization;
      return [this.writing, sound, this.group.dialect?.name, '建议文白读'].filter(Boolean).join('，');
    },
    marks() { return readingMarks(this.writing, this.variant, this.group.stratum); },
    eligible() {
      const v = this.variant;
      return v?.status === 'reviewed' && [v.id, this.group.entryId, this.dialectId]
        .every((id) => /^[1-9]\d{0,18}$/u.test(id))
        && !v.inferred && !v.questionable && !this.group.inferred && !this.group.stratumConflict
        && !/推导|推测|拟音|待核|未核/u.test(v.plan_note || '')
        && (v.plan_romanization || v.base_romanization || v.ipa || v.surface_romanization)
        && this.characters.length <= 160 && this.characters.join('') === this.writing
        && this.characters.some((_, i) => !this.marks[i])
        && this.regions.every((id) => stationActionEnabled('correction', id));
    },
    units() {
      return this.characters.map((character, i) => ({
        character, stratum: this.marks[i] ? null : this.picks[i] || null,
      }));
    },
    account() { return owner(); },
    identity() {
      return [this.account, this.group.entryId, this.variant?.id, this.dialectId].join('/');
    },
    sent() { return pending.get(this.identity) === 'sent'; },
    posting() { return pending.get(this.identity) === 'sending'; },
    valid() {
      return this.eligible && !this.sent && !this.posting
        && this.units.some((item) => item.stratum) && Array.from(this.reason).length <= 400;
    },
    scope() {
      return this.eligible ? [this.identity, this.label, this.marks.join(',')].join('/') : '';
    },
  },
  watch: {
    regions: {
      immediate: true,
      handler(regions) {
        this.stopObserving?.();
        const stops = regions.map((id) => observeStationActions(id));
        this.stopObserving = () => stops.forEach((stop) => stop?.());
      },
    },
    scope: { immediate: true, handler: 'restore' },
  },
  beforeUnmount() {
    if (this.open && this.scope && this.scope === this.activeScope && !this.sent) {
      this.drafts?.set(this.scope, {
        picks: [...this.picks], reason: this.reason, label: this.label,
      });
    }
    this.revision += 1;
    this.stopObserving?.();
  },
  methods: {
    reset() {
      this.revision += 1;
      this.reason = '';
      this.picks = [];
      this.open = false;
    },
    discard() {
      this.drafts?.delete(this.scope);
      this.reset();
    },
    context() {
      return {
        section: 'register',
        writing: this.writing,
        entryId: this.group.entryId,
        reading: this.variant.id,
        dialectId: this.dialectId,
      };
    },
    restore() {
      this.reset();
      this.activeScope = this.scope;
      if (!this.eligible || this.sent) return;
      const resumed = this.account && takeResumedEditor('resume_page', this.context())?.editor;
      const editor = resumed || this.drafts?.get(this.scope);
      if (!editor || editor.label !== this.label || !Array.isArray(editor.picks)) return;
      this.picks = this.characters.map((_, i) => (
        !this.marks[i] && kinds.some((k) => k.id === editor.picks[i]) ? editor.picks[i] : null
      ));
      this.reason = typeof editor.reason === 'string' ? editor.reason : '';
      this.open = true;
    },
    choose(index, value) {
      if (!this.open || this.posting || this.marks[index]) return;
      this.picks[index] = this.picks[index] === value ? null : value;
    },
    async send() {
      if (!this.open || !this.valid
        || !this.regions.every((id) => stationActionEnabled('correction', id))) return;
      const context = {
        ...this.context(),
        editor: { label: this.label, picks: [...this.picks], reason: this.reason },
      };
      if (!requireAuth('resume_page', context)) return;
      if (!this.account || this.account !== owner()) { this.reset(); return; }
      const {
        identity, revision, account, activeScope,
      } = this;
      const current = () => revision === this.revision && owner() === account
        && identity === this.identity;
      pending.set(identity, 'sending');
      try {
        const result = await request('POST', `/pronunciation-variants/${context.reading}/register-suggestions/`, {
          writing: context.writing, units: this.units, reason: this.reason.trim(),
        }, {
          loading: false, canPresent: current, authIntent: { action: 'resume_page', context },
        });
        if (result?.id && result.status === 'pending') {
          pending.set(identity, 'sent');
          this.drafts?.delete(activeScope);
          if (current()) this.reset();
        } else if (current()) notify({ title: '未收到审核回执，请稍后确认' });
      } catch (error) {
        if (current()) {
          this.regions.forEach((id) => refreshStationActionOnDenial(error, 'correction', id));
        }
      } finally {
        if (pending.get(identity) === 'sending') pending.delete(identity);
      }
    },
  },
};
</script>

<style scoped>
.register { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.register__editor {
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.register__word, .register__actions, .register__options {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.register__unit { display: grid; justify-items: center; gap: 3px; align-self: flex-start; }
.register__character { font-size: var(--font-size-xl); color: var(--text-color); }
.register__options { gap: 1px; }
.register__choice {
  display: grid;
  min-width: 36px;
  min-height: 38px;
  place-items: center;
  border-radius: var(--radius-sm);
  cursor: pointer;
}
.register__choice.selected, .register__choice:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
.register__choice.selected { background: var(--surface-color); }
.register__actions { justify-content: flex-end; }
</style>
