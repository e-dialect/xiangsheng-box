import { computed, reactive } from 'vue';
import { productProfile } from '@/services/productProfile';

// This is the browsing scope. A user's primary accent and listening filter have
// their own lifetimes and must never silently narrow the dictionary.
const browsing = reactive({ selected: null });
export const browsingDialect = computed(() => browsing.selected);
export const browsingCode = computed(() => (
  browsing.selected?.qualified_code || productProfile.default_dialect || 'all'
));

export function selectBrowsingDialect(dialect) {
  browsing.selected = dialect?.qualified_code ? {
    id: dialect.id,
    name: dialect.name,
    qualified_code: dialect.qualified_code,
    ...(dialect.common_name ? { common_name: dialect.common_name } : {}),
    ...(Array.isArray(dialect.region_name) ? { region_name: dialect.region_name.slice(0, 2) } : {}),
  } : null;
}
