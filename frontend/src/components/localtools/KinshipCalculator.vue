<template>
  <view class="kinship">
    <view
      v-if="conceptRoutes.length"
      class="kinship-buttons"
      role="group"
      aria-label="切换关系路径"
    >
      <text
        v-if="initialConceptChoices.length"
        class="kinship-label"
      >
        这个称谓有多个可计算路径，请选择一种关系路径。
      </text>
      <BaseButton
        v-for="choice in conceptRoutes"
        :key="choice.key"
        size="extra-small"
        :variant="choice.key === activeRoute ? 'primary' : 'ghost'"
        :aria-pressed="String(choice.key === activeRoute)"
        :text="choice.label"
        @click="selectInitialConceptPath(choice.steps)"
      />
    </view>
    <text
      v-if="pendingConceptRestore"
      class="kinship-note"
      aria-live="polite"
    >
      请选择对应的{{ pendingConceptRestore.label }}，继续恢复这个称谓的关系路径。
    </text>
    <view class="kinship-toolbar">
      <view
        class="kinship-buttons kinship-settings"
        role="group"
        aria-label="我的性别"
      >
        <text class="kinship-label">
          我的性别
        </text>
        <BaseButton
          v-for="option in sexOptions"
          :key="option.value"
          size="extra-small"
          :variant="session.context.sex === option.value ? 'primary' : 'ghost'"
          :aria-pressed="String(session.context.sex === option.value)"
          :text="option.label"
          @click="chooseSex(option.value)"
        />
      </view>
      <BaseButton
        class="kinship-help-toggle"
        size="extra-small"
        variant="ghost"
        text="计算说明"
        :aria-expanded="helpOpen"
        @click="helpOpen = !helpOpen"
      />
    </view>
    <view
      v-if="helpOpen"
      class="kinship-help"
    >
      <text>{{ modelNotice }}</text>
      <text>最多计算 15 步。改变性别会清空路径。灰色按钮表示当前条件下不可选。人物按首次出现的步骤区分。</text>
      <text>“待补录”表示词库关联待确认。“待核定”表示当地称谓尚未确认。</text>
    </view>
    <text class="kinship-path">
      我{{ path ? ` → ${path}` : '' }} · {{ session.path.length }} / {{ engine.maxDepth }}
    </text>
    <view
      class="kinship-buttons kinship-keys"
      role="group"
      aria-label="选择亲属关系"
    >
      <BaseButton
        v-for="relation in relations"
        :key="relation.key"
        block
        shape="rectangle"
        size="small"
        variant="ghost"
        :text="relation.keycap"
        :aria-label="relation.label"
        :disabled="!canAdvance(relation.key)"
        @click="update({type: 'advance', field: relation.key})"
      />
    </view>
    <view class="kinship-buttons kinship-edit">
      <BaseButton
        size="extra-small"
        variant="ghost"
        text="撤销一步"
        :disabled="!session.history.length"
        @click="update({type: 'back'})"
      />
      <BaseButton
        size="extra-small"
        variant="ghost"
        text="清空关系"
        :disabled="!session.path.length && !session.diagnostic"
        @click="update({type: 'clear'})"
      />
      <slot name="actions" />
    </view>
    <text
      v-if="session.diagnostic"
      class="kinship-note"
      aria-live="polite"
    >
      {{ diagnostic }}
    </text>
    <view
      v-if="session.path.length && (!current || session.candidates.length > 1)"
      :class="current ? 'kinship-buttons' : 'kinship-results'"
      role="group"
      aria-label="切换同一关系的人物"
    >
      <text
        v-if="!current"
        class="kinship-label"
      >
        关系条件可对应多个人，请选择你指的人。
      </text>
      <view
        v-for="candidate in session.candidates"
        :key="candidate.candidateId"
        class="kinship-candidate"
        @click.self="update({type: 'choose', candidateId: candidate.candidateId})"
      >
        <BaseButton
          :size="current ? 'extra-small' : 'small'"
          :variant="session.selectedCandidateId === candidate.candidateId ? 'primary' : 'ghost'"
          :aria-pressed="String(session.selectedCandidateId === candidate.candidateId)"
          :title="candidateHint(candidate)"
          :text="candidateLabel(candidate)"
          @click="update({type: 'choose', candidateId: candidate.candidateId})"
        />
        <text
          v-if="!current"
          class="kinship-note"
          @click="update({type: 'choose', candidateId: candidate.candidateId})"
        >
          {{ candidateHint(candidate) }}
        </text>
      </view>
    </view>
    <text
      v-if="session.hasUnlistedPossibilities || missingSex"
      class="kinship-note"
    >
      {{ missingSex ? '请先指定起点的性别条件再计算配偶关系；目前显示的是上一步。' : '现有资料可能漏掉其他亲属，候选范围不完整。' }}
    </text>
    <text
      v-if="inferenceNotice"
      class="kinship-note"
    >
      {{ inferenceNotice }}
    </text>
    <text
      v-if="session.path.length && session.path.length >= engine.maxDepth && current"
      class="kinship-note"
    >
      已满 15 步，可撤销或清空。
    </text>
    <view
      v-if="session.path.length && current"
      class="kinship-results"
    >
      <view
        class="kinship-buttons kinship-result-heading"
        @click.self="role?.concept_code && openConcept(null, role.concept_code)"
      >
        <text
          class="kinship-label"
          @click="role?.concept_code && openConcept(null, role.concept_code)"
        >
          {{ current.label }}
        </text>
        <BaseButton
          v-if="role?.concept_code"
          size="small"
          variant="ghost"
          text="查看概念及各地说法"
          @click="openConcept(null, role.concept_code)"
        />
      </view>
      <text
        v-if="role?.note"
        class="kinship-note"
        @click="role?.concept_code && openConcept(null, role.concept_code)"
      >
        {{ role.note }}
      </text>
      <text v-if="!terms.length">
        已核对关系角色，暂缺可发布的地方称谓。
      </text>
      <KinshipTermReading
        v-for="(term, index) in terms"
        ref="termReadings"
        :key="index"
        :term="term"
      />
      <view
        v-if="reciprocalRoles.length"
        class="kinship-reverse"
        aria-live="polite"
      >
        <text class="kinship-label">
          对方称呼我
        </text>
        <view class="kinship-reverse__roles">
          <view
            v-for="option in reciprocalRoles"
            :key="option.role.id"
            class="kinship-reverse__role"
          >
            <view>
              <text
                v-if="option.condition"
                class="kinship-note"
              >
                {{ option.condition }}：
              </text>
              <text class="kinship-label">
                {{ option.role.label }}
              </text>
            </view>
            <KinshipTermReading
              v-for="(term, index) in option.role.terms"
              ref="reciprocalReadings"
              :key="index"
              :term="term"
              compact
            />
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import { markRaw } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { openConcept } from '@/services/lexicon';
import { createKinshipEngine } from '@/utils/localtools/kinshipEngine.mjs';
import KinshipTermReading from './KinshipTermReading.vue';

const RELATIONS = Object.freeze([
  { key: 'fa', label: '父亲', keycap: '父' }, { key: 'mu', label: '母亲', keycap: '母' },
  { key: 'xiong', label: '哥哥', keycap: '兄' }, { key: 'di', label: '弟弟', keycap: '弟' },
  { key: 'jie', label: '姐姐', keycap: '姐' }, { key: 'mei', label: '妹妹', keycap: '妹' },
  { key: 'fu', label: '丈夫', keycap: '夫' }, { key: 'qi', label: '妻子', keycap: '妻' },
  { key: 'zi', label: '儿子', keycap: '子' }, { key: 'nv', label: '女儿', keycap: '女' },
]);
const SEX_OPTIONS = Object.freeze([
  { value: 'unknown', label: '未指定' },
  { value: 'male', label: '男性' },
  { value: 'female', label: '女性' },
]);
const MODEL_NOTICE = '当前仅按同父母同胞、父母分角色及已知配偶作为子女共同父母的有限模型计算。异父母同胞、义亲、继亲、婚姻变更和合称继续遍历不在推导范围；资料不全时会提示候选可能不完整。';
const CONCEPT_CODE = /^[A-Za-z0-9_-]{1,80}$/;

function relationTargets(node, field) {
  const value = node?.relations?.[field];
  if (value == null) return [];
  if (Array.isArray(value)) return value;
  return [value];
}

function conceptPaths(content, code, maxDepth) {
  const nodes = new Map((content.nodes || []).map((node) => [node.id, node]));
  const start = nodes.get(content.selfId);
  if (!start || start.concept_code === code) return [];
  const queue = [{ roleId: start.id, steps: [], visited: new Set([start.id]) }];
  let shortest = null;
  const found = [];

  while (queue.length) {
    const current = queue.shift();
    if (shortest !== null && current.steps.length >= shortest) break;
    const node = nodes.get(current.roleId);
    if (current.steps.length < maxDepth && node && (!node.kind || node.kind === 'person')) {
      for (let relationIndex = 0; relationIndex < RELATIONS.length; relationIndex += 1) {
        const field = RELATIONS[relationIndex].key;
        const targets = relationTargets(node, field);
        for (let targetIndex = 0; targetIndex < targets.length; targetIndex += 1) {
          const toId = targets[targetIndex];
          const target = nodes.get(toId);
          if (target && (!target.kind || target.kind === 'person')) {
            const steps = current.steps.concat([{ field, toId }]);
            if (target.concept_code === code) {
              shortest = steps.length;
              found.push(steps);
            } else if (steps.length < maxDepth && !current.visited.has(toId)) {
              queue.push({ roleId: toId, steps, visited: new Set([...current.visited, toId]) });
            }
          }
        }
      }
    }
  }
  const seen = new Set();
  return found.filter((steps) => {
    const key = steps.map(({ field, toId }) => `${field}:${toId}`).join('/');
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function restoreConceptPath(engine, content, initial, steps, code) {
  const roles = new Map((content.nodes || []).map((node) => [node.id, node]));
  let session = initial;
  for (let index = 0; index < steps.length; index += 1) {
    const { field, toId } = steps[index];
    let next = engine.reduce(session, { type: 'advance', field });
    if (next.status === 'unsupported' || next.status === 'limit') return null;

    if (next.status === 'needsChoice') {
      const matches = next.candidates.filter((candidate) => candidate.roleId === toId);
      if (!matches.length) return null;
      if (matches.length > 1) {
        return {
          session: next,
          pending: {
            expectedRoleId: toId,
            label: roles.get(toId)?.label || '目标人物',
            remainingSteps: steps.slice(index + 1),
            code,
          },
        };
      }
      next = engine.reduce(next, { type: 'choose', candidateId: matches[0].candidateId });
    }
    if (engine.selected(next)?.roleId !== toId) return null;
    session = next;
  }
  const selectedRoleId = engine.selected(session)?.roleId;
  if (selectedRoleId && roles.get(selectedRoleId)?.concept_code !== code) {
    return null;
  }
  return { session, pending: null };
}

function sessionForConcept(engine, content, code) {
  const empty = engine.createSession();
  if (!CONCEPT_CODE.test(code || '')) return { session: empty, choices: [] };
  const paths = conceptPaths(content, code, engine.maxDepth);
  const legal = paths.filter((steps) => restoreConceptPath(engine, content, empty, steps, code));
  if (legal.length === 1) {
    return {
      ...restoreConceptPath(engine, content, empty, legal[0], code),
      choices: [],
    };
  }
  return {
    session: empty,
    choices: legal.map((steps) => ({
      key: steps.map(({ field, toId }) => `${field}:${toId}`).join('/'),
      label: `我 → ${steps.map(({ field }) => (
        RELATIONS.find((item) => item.key === field)?.label
      )).join(' → ')}`,
      steps,
    })),
  };
}

// Follow only the chosen people already bound in the forward session. If the
// model cannot name the role when viewed from the other person, leave it open.
function reverseField(field, sex) {
  if (field === 'fu') return 'qi';
  if (field === 'qi') return 'fu';
  if (sex !== 'male' && sex !== 'female') return '';
  const male = sex === 'male';
  if (field === 'fa' || field === 'mu') return male ? 'zi' : 'nv';
  if (field === 'zi' || field === 'nv') return male ? 'fa' : 'mu';
  if (field === 'xiong' || field === 'jie') return male ? 'di' : 'mei';
  if (field === 'di' || field === 'mei') return male ? 'xiong' : 'jie';
  return '';
}

function reciprocalKinship(engine, session, person, nodes, egoSex) {
  const { people } = person.graph;
  let state = engine.createSession({ sex: person.sex });
  // Tokens are local to each traversal. Repeated steps must revisit the same
  // people in both directions, even when several people share a role.
  const pairs = [[person.personToken, 'p0']];
  for (let index = session.path.length - 1; index >= 0; index -= 1) {
    const source = engine.selected(session.history[index])?.personToken;
    const sex = source === 'p0' ? egoSex : people[source]?.sex;
    const field = reverseField(session.path[index].field, sex);
    if (!source || !field) return null;
    state = engine.reduce(state, { type: 'advance', field });
    const target = engine.selected(state)?.personToken;
    if (!target || state.diagnostic || state.hasUnlistedPossibilities) return null;
    if (pairs.some(([from, to]) => (from === source) !== (to === target))) return null;
    pairs.push([source, target]);
  }
  const { roleId } = engine.selected(state);
  return nodes.find(({ id, kind }) => id === roleId && (!kind || kind === 'person'));
}

export default {
  components: { BaseButton, KinshipTermReading },
  props: {
    content: { type: Object, required: true },
    version: { type: String, required: true },
    initialConcept: { type: String, default: '' },
  },
  emits: ['result-change'],
  data() {
    const engine = markRaw(createKinshipEngine({
      ...this.content,
      datasetVersion: this.version,
    }, { maxDepth: 15 }));
    const initial = sessionForConcept(engine, this.content, this.initialConcept);
    return {
      engine,
      session: initial.session,
      conceptRoutes: initial.choices,
      pendingConceptRestore: initial.pending || null,
      relations: RELATIONS,
      sexOptions: SEX_OPTIONS,
      missingSex: false,
      helpOpen: false,
      modelNotice: MODEL_NOTICE,
    };
  },
  computed: {
    initialConceptChoices() {
      return this.session.path.length ? [] : this.conceptRoutes;
    },
    activeRoute() {
      return this.conceptRoutes.find(({ steps }) => (
        steps.length === this.session.path.length && steps.every(({ field, toId }, index) => {
          const snapshot = this.session.history[index + 1] || this.session;
          return this.session.path[index].field === field
            && this.engine.selected(snapshot)?.roleId === toId;
        })
      ))?.key;
    },
    current() {
      return this.engine.selected(this.session);
    },
    reciprocalRoles() {
      const person = this.current;
      if (!person || person.personToken === 'p0' || (this.role?.kind && this.role.kind !== 'person')) {
        return [];
      }
      const options = person.egoSex === 'unknown'
        ? [{ sex: 'male', condition: '我是男性' }, { sex: 'female', condition: '我是女性' }]
        : [{ sex: person.egoSex, condition: '' }];
      const results = options.map(({ sex, condition }) => ({
        condition,
        role: reciprocalKinship(this.engine, this.session, person, this.content.nodes, sex),
      })).filter(({ role }) => role);
      if (results.length === 2 && results[0].role.id === results[1].role.id) {
        return [{ condition: '', role: results[0].role }];
      }
      return results;
    },
    role() {
      return this.content.nodes.find((node) => node.id === this.current?.roleId);
    },
    publicResult() {
      const code = this.role?.concept_code;
      if (!this.session.path.length || !CONCEPT_CODE.test(code || '')) return null;
      return { code, label: this.current.label };
    },
    terms() {
      return this.role?.terms || [];
    },
    path() {
      return this.session.path.map(
        ({ field }) => this.relations.find((relation) => relation.key === field)?.label,
      ).join(' → ');
    },
    diagnostic() {
      return this.session.status === 'limit'
        ? '已达到十五步关系上限。'
        : '目前的资料与条件无法确定这一步，仍显示上一步。';
    },
    inferenceNotice() {
      const sex = this.current?.egoSex;
      return sex && sex !== 'unknown' && this.session.context.sex === 'unknown'
        ? `根据这段关系，暂按你是${sex === 'male' ? '男性' : '女性'}来计算。`
        : '';
    },
  },
  watch: {
    publicResult: {
      immediate: true,
      handler(value) { this.$emit('result-change', value); },
    },
  },
  beforeUnmount() {
    this.stopPlayback();
  },
  methods: {
    openConcept,
    stopPlayback() {
      [this.$refs.termReadings, this.$refs.reciprocalReadings].flat(2).forEach((term) => {
        term?.stopPlayback();
      });
    },
    candidateLabel(candidate) {
      const known = this.session.history.findIndex(({ candidates, selectedCandidateId }) => (
        candidates.some((item) => item.candidateId === selectedCandidateId
          && item.personToken === candidate.personToken)
      ));
      if (known === 0) return `${candidate.label}（我）`;
      if (known > 0) return `${candidate.label}（第 ${known} 步的人）`;
      return `${candidate.label}（另一位）`;
    },
    candidateHint(candidate) {
      const { reason } = candidate;
      if (reason === 'known-person' || reason === 'known-parent-with-sex-constraint') return '此前路径已确定的人物';
      if (reason === 'known-child' || reason === 'known-sibling' || reason === 'known-coparent') return '路径中已有相关人物，完整候选可能未收录';
      return '按当前关系条件推演的人物';
    },
    chooseSex(sex) {
      if (this.session.context.sex !== sex) this.update({ type: 'setContext', context: { sex } });
    },
    selectInitialConceptPath(steps) {
      const restored = restoreConceptPath(
        this.engine,
        this.content,
        this.engine.createSession(this.session.context),
        steps,
        this.initialConcept,
      );
      if (!restored) return;
      this.stopPlayback();
      this.missingSex = false;
      this.session = restored.session;
      this.pendingConceptRestore = restored.pending;
    },
    canAdvance(field) {
      if (!this.current || this.session.path.length >= this.engine.maxDepth) return false;
      const preview = this.engine.reduce(this.session, { type: 'advance', field });
      return preview.status !== 'unsupported' && preview.status !== 'limit';
    },
    update(action) {
      if (action.type === 'choose' && action.candidateId === this.session.selectedCandidateId) return;
      this.missingSex = action.type === 'advance'
        && this.current?.sex === 'unknown'
        && this.current.personToken === 'p0'
        && ['fu', 'qi'].includes(action.field);
      if (this.missingSex) return;
      this.stopPlayback();
      if (action.type === 'choose' && this.pendingConceptRestore) {
        const chosen = this.session.candidates.find(
          (item) => item.candidateId === action.candidateId,
        );
        this.session = this.engine.reduce(this.session, action);
        const pending = this.pendingConceptRestore;
        if (chosen?.roleId === pending.expectedRoleId) {
          if (pending.remainingSteps.length) {
            const restored = restoreConceptPath(
              this.engine,
              this.content,
              this.session,
              pending.remainingSteps,
              pending.code,
            );
            if (restored) {
              this.session = restored.session;
              this.pendingConceptRestore = restored.pending;
              return;
            }
          }
          this.pendingConceptRestore = null;
        } else {
          this.pendingConceptRestore = null;
        }
        return;
      }
      this.pendingConceptRestore = null;
      this.session = this.engine.reduce(this.session, action);
    },
  },
};
</script>

<style scoped>
.kinship,
.kinship-results,
.kinship-reverse {
  display: grid;
  gap: 10px;
  line-height: 1.6;
}
.kinship-results {
  grid-template-columns: minmax(0, 1fr);
  padding: 12px;
  border-radius: var(--radius-md);
  background-color: var(--accent-subtle-color);
  justify-items: start;
}
.kinship-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.kinship-help-toggle { margin-inline-start: auto; }
.kinship-help,
.kinship-candidate {
  display: grid;
  gap: 6px;
}
.kinship-help {
  padding: 12px;
  border-radius: var(--radius-md);
  background-color: var(--accent-subtle-color);
  color: var(--text-secondary-color);
}
.kinship-buttons {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.kinship-toolbar :deep(.base-button),
.kinship-edit :deep(.base-button) {
  margin-inline-end: 0;
}
.kinship-edit :deep(.base-button:first-child),
.kinship-settings :deep(.base-button) {
  margin-inline-start: 0;
}
.kinship-keys {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.kinship-keys :deep(.base-button) {
  padding-inline: 2px;
  min-height: 44px;
  font-size: var(--font-size-lg);
}
@media (max-width: 340px) {
  .kinship-keys { gap: 4px; }
}
.kinship-reverse {
  width: 100%;
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
}
.kinship-reverse__roles {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: var(--space-2);
}
.kinship-reverse__role {
  display: grid;
  flex: 1 1 8em;
  min-width: 0;
  gap: var(--space-1);
  overflow-wrap: anywhere;
}
.kinship-path {
  padding: var(--space-2);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  color: var(--accent-color);
}
.kinship-result-heading { align-items: center; }
.kinship-path, .kinship-label { font-weight: 700; }
.kinship-note {
  color: var(--text-secondary-color);
  font-size: 14px;
}
</style>
