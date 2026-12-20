import {
  computed, onBeforeUnmount, reactive, ref, watch,
} from 'vue';
import { heritage } from '@/services/heritage';
import { refreshStationActionOnDenial } from '@/services/capabilities';
import { browsingCode } from '@/services/dialectCapabilities';

export default function publicStream(path, props, enabled) {
  const filter = reactive({ q: '' });
  const articles = path === 'articles';
  const busy = ref(false);
  const error = ref(false);
  const items = ref([]);
  const more = ref(false);
  const today = ref(null);
  let version = 0;
  let page = 0;
  let query = '';
  async function load(append = false) {
    if (!enabled.value || (append && (busy.value || !more.value))) return;
    version += 1;
    const current = version;
    busy.value = true;
    error.value = false;
    if (!append) {
      query = filter.q.trim();
      items.value = [];
      page = 0;
      more.value = false;
    }
    try {
      const data = await heritage(path, {
        q: query, page: page + 1, ...(props.limit ? { page_size: props.limit } : {}),
      });
      if (version !== current || !enabled.value) return;
      items.value = [...items.value, ...data.results];
      if (props.limit) items.value = items.value.slice(0, props.limit);
      more.value = Boolean(data.next) && !props.limit;
      page += 1;
    } catch (issue) {
      if (version !== current) return;
      if (articles) refreshStationActionOnDenial(issue, 'article_read');
      error.value = true;
    } finally {
      if (version === current) busy.value = false;
    }
  }

  onBeforeUnmount(() => { version += 1; });
  watch([enabled, browsingCode, () => props.limit], () => {
    version += 1;
    items.value = [];
    today.value = null;
    more.value = false;
    error.value = false;
    busy.value = false;
    if (!enabled.value) return;
    load();
    if (articles || !props.showToday || props.limit) return;
    const current = version;
    heritage(path, { today: 1 }).then((row) => {
      if (current === version && row?.character) today.value = row;
    }).catch(() => {});
  }, { immediate: true });
  return {
    busy,
    error,
    items,
    more,
    filter,
    load,
    today,
    empty: computed(() => enabled.value && !busy.value && !error.value && !items.value.length),
  };
}
