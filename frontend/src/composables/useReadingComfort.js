import {
  computed, onBeforeUnmount, onMounted, ref,
} from 'vue';
import { getFontSizePreference } from '@/services/theme';

export function isLargeFontSize(size) {
  return size === 'large' || size === 'xlarge';
}

export function useReadingComfort() {
  const fontSize = ref(getFontSizePreference());
  const isLargeReading = computed(() => isLargeFontSize(fontSize.value));

  const sync = (theme) => {
    fontSize.value = theme?.fontSize || getFontSizePreference();
  };

  onMounted(() => {
    sync();
    if (typeof uni !== 'undefined' && typeof uni.$on === 'function') {
      uni.$on('theme-change', sync);
    }
  });

  onBeforeUnmount(() => {
    if (typeof uni !== 'undefined' && typeof uni.$off === 'function') {
      uni.$off('theme-change', sync);
    }
  });

  return {
    fontSize,
    isLargeReading,
    syncReadingComfort: sync,
  };
}
