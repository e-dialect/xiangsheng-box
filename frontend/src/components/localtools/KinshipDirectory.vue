<template>
  <view class="kinship-directory">
    <view
      v-for="group in sections"
      :key="group.label"
      class="kinship-directory__section"
    >
      <text class="kinship-directory__heading">
        {{ group.label }}
      </text>
      <view class="kinship-directory__roles">
        <view
          v-for="role in group.roles"
          :key="role.id"
          class="kinship-directory__card"
          :class="{ 'kinship-directory__card--linked': role.concept_code }"
          @click.self="role.concept_code && openConcept(null, role.concept_code)"
        >
          <view
            class="kinship-directory__head"
            @click.self="role.concept_code && openConcept(null, role.concept_code)"
          >
            <text
              class="kinship-directory__label"
              @click="role.concept_code && openConcept(null, role.concept_code)"
            >
              {{ role.label }}
            </text>
            <BaseButton
              v-if="role.concept_code"
              size="extra-small"
              variant="ghost"
              text="各地叫法"
              @click="openConcept(null, role.concept_code)"
            />
          </view>
          <text
            v-if="role.note"
            class="kinship-directory__note"
            @click="role.concept_code && openConcept(null, role.concept_code)"
          >
            {{ role.note }}
          </text>
          <KinshipTermReading
            v-for="(term, index) in role.terms"
            ref="terms"
            :key="index"
            :term="term"
            compact
          />
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { openConcept } from '@/services/lexicon';
import KinshipTermReading from './KinshipTermReading.vue';

const BRANCHES = [
  ['父系', ['fa']],
  ['母系', ['mu']],
  ['夫系', ['fu']],
  ['妻系', ['qi']],
  ['晚辈', ['zi', 'nv']],
];

function related(node, fields) {
  const relations = node?.relations || {};
  return fields.flatMap((field) => relations[field] || []);
}

function distances(root, fields, nodes) {
  const queue = related(root, fields).map((id) => [id, 1]);
  const seen = new Map([[root.id, 0]]);
  for (let index = 0; index < queue.length; index += 1) {
    const [id, distance] = queue[index];
    const node = nodes.get(id);
    if (!seen.has(id) && node) {
      seen.set(id, distance);
      // Follow recorded links, retaining ambiguous root branches separately.
      related(node, Object.keys(node.relations || {})).forEach((child) => {
        if (!seen.has(child)) queue.push([child, distance + 1]);
      });
    }
  }
  return seen;
}

export default {
  components: { BaseButton, KinshipTermReading },
  props: { content: { type: Object, required: true } },
  computed: {
    sections() {
      const nodes = new Map(this.content.nodes.map((node) => [node.id, node]));
      const root = nodes.get(this.content.selfId);
      if (!root) return [];
      const branches = BRANCHES.map(([label, fields]) => ({
        label, roles: [], distance: distances(root, fields, nodes),
      }));
      const other = { label: '其他称谓', roles: [] };
      const immediateOther = new Set(related(root, ['xiong', 'di', 'jie', 'mei']));
      nodes.forEach((node) => {
        if (node === root || (!node.terms?.length && !node.concept_code)) return;
        const choices = branches.filter(({ distance }) => distance.has(node.id));
        const shortest = Math.min(...choices.map(({ distance }) => distance.get(node.id)));
        const closest = choices.filter(({ distance }) => distance.get(node.id) === shortest);
        const section = closest.length === 1 && !immediateOther.has(node.id) ? closest[0] : other;
        section.roles.push(node);
      });
      return [...branches, other].filter(({ roles }) => roles.length);
    },
  },
  methods: {
    openConcept,
    stopPlayback() {
      (this.$refs.terms || []).forEach((term) => term.stopPlayback());
    },
  },
};
</script>

<style scoped>
.kinship-directory,
.kinship-directory__section,
.kinship-directory__roles,
.kinship-directory__card {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
}

.kinship-directory {
  margin-top: var(--space-2);
  gap: var(--space-4);
}

.kinship-directory__heading {
  padding-inline-start: var(--space-2);
  border-inline-start: 2px solid var(--accent-color);
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 750;
}
.kinship-directory__roles {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
  align-items: start;
}
.kinship-directory__card {
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}

.kinship-directory__card--linked { cursor: pointer; }
.kinship-directory__head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
}

.kinship-directory__label { font-weight: 650; }
.kinship-directory__head :deep(.base-button) { margin-inline: 0; }
.kinship-directory__note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
</style>
