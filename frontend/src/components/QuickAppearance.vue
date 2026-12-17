<template>
  <view
    class="appearance"
    :class="{ 'appearance--compact': compact }"
  >
    <view class="appearance__heading">
      <text
        role="heading"
        aria-level="2"
      >
        {{ compact ? '外观与颜色主题' : '配色' }}
      </text>
      <slot
        v-if="compact"
        name="action"
      />
      <text
        v-else
        class="appearance__value"
      >
        {{ accentName }}
      </text>
    </view>
    <view
      class="appearance__palette"
      role="group"
      aria-label="主题配色"
    >
      <view
        v-for="item in accents"
        :key="item.value"
        class="appearance__swatch"
        :class="{ selected: accent === item.value }"
        role="button"
        tabindex="0"
        :aria-label="`配色，${item.label}`"
        :aria-pressed="accent === item.value"
        :title="item.label"
        @click="chooseAccent(item.value)"
        @keydown.enter.space.prevent="chooseAccent(item.value)"
      >
        <view
          class="appearance__ink"
          :style="{ background: `var(--accent-preview-${item.value})` }"
        />
        <text v-if="!compact">
          {{ item.label }}
        </text>
      </view>
    </view>
    <view
      v-if="!compact"
      class="appearance__custom"
      role="button"
      tabindex="0"
      :aria-label="editing ? '取消自定义主色' : '自定义主色'"
      :aria-expanded="editing"
      @click="editColor"
      @keydown.enter.space.prevent="editColor"
    >
      <text>自定义主色</text>
      <text>{{ editing ? '取消' : '调色' }}</text>
    </view>
    <view
      v-if="!compact && editing"
      class="picker"
    >
      <BaseField
        v-model="draft"
        name="customColor"
        label="十六进制主色"
        aria-label="十六进制主色"
        :maxlength="7"
        placeholder="#1f5c43"
        :error="color ? '' : '请输入六位十六进制色值'"
        @confirm="saveColor"
      />
      <view
        v-for="(channel, i) in channels"
        :key="channel"
        class="appearance__row"
      >
        <text>{{ channel }}</text>
        <slider
          :aria-label="channel + '色分量'"
          :value="values[i]"
          :max="255"
          :block-size="18"
          :active-color="color"
          @changing="adjust(i, $event)"
          @change="adjust(i, $event)"
        />
        <text>{{ values[i] }}</text>
      </view>
      <view
        v-if="color"
        class="preview"
        :style="preview"
      >
        <text class="preview__main">
          主色
        </text>
        <text class="preview__literary">
          文
        </text>
        <text class="preview__colloquial">
          白
        </text>
        <text class="preview__inferred">
          推
        </text>
      </view>
      <BaseButton
        text="保存配色"
        aria-label="保存自定义主色"
        block
        :disabled="!color"
        @click="saveColor"
      />
    </view>
    <view
      v-for="group in controls"
      :key="group.key"
      class="appearance__row"
    >
      <text class="appearance__label">
        {{ group.label }}
      </text>
      <view
        class="appearance__segments"
        role="group"
        :aria-label="group.label"
      >
        <view
          v-for="item in group.options"
          :key="item.value"
          role="button"
          tabindex="0"
          class="appearance__option"
          :class="{ selected: item.value === group.value }"
          :aria-label="`${group.label}，${item.label}`"
          :aria-pressed="group.value === item.value"
          @click="choose(group.key, item.value)"
          @keydown.enter.space.prevent="choose(group.key, item.value)"
        >
          {{ item.label }}
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import {
  ACCENT_OPTIONS, THEME_OPTIONS, FONT_SIZE_OPTIONS,
  colorPalette, customColor, getAccentChrome, normalizeColor, resolveTheme, setCustomColor,
  getAccentPreference, getThemePreference, getFontSizePreference,
  setAccentPreference, setThemePreference, setFontSizePreference,
} from '@/services/theme';

export default {
  name: 'QuickAppearance',
  components: { BaseButton, BaseField },
  props: { compact: Boolean },
  data() {
    return {
      accents: ACCENT_OPTIONS,
      channels: ['红', '绿', '蓝'],
      editing: false,
      draft: '',
      savedColor: customColor(),
      mode: resolveTheme(),
      accent: getAccentPreference(),
      preference: getThemePreference(),
      fontSize: getFontSizePreference(),
    };
  },
  computed: {
    color() { return normalizeColor(this.draft); },
    values() {
      const hex = this.color || getAccentChrome(this.accent).nav;
      return hex.slice(1).match(/../gu).map((s) => Number.parseInt(s, 16));
    },
    preview() { return colorPalette(this.color, this.mode); },
    accentName() {
      if (this.accent === 'custom') return `自定义 ${this.savedColor}`;
      return this.accents.find((item) => item.value === this.accent)?.label;
    },
    controls() {
      return [
        {
          key: 'theme', label: '明暗', value: this.preference, options: THEME_OPTIONS,
        },
        {
          key: 'size', label: '字号', value: this.fontSize, options: FONT_SIZE_OPTIONS,
        },
      ];
    },
  },
  mounted() { uni.$on('theme-change', this.sync); },
  beforeUnmount() { uni.$off('theme-change', this.sync); },
  methods: {
    editColor() {
      this.draft = this.savedColor || getAccentChrome(this.accent).nav;
      this.editing = !this.editing;
    },
    adjust(index, event) {
      const values = [...this.values];
      values[index] = Number(event.detail.value);
      this.draft = `#${values.map((v) => v.toString(16).padStart(2, '0')).join('')}`;
    },
    saveColor() {
      if (!this.color) return;
      this.sync(setCustomColor(this.color));
      this.editing = false;
    },
    sync(theme) {
      this.mode = theme?.resolved || resolveTheme();
      this.savedColor = customColor();
      this.accent = theme?.accent || getAccentPreference();
      this.preference = theme?.preference || getThemePreference();
      this.fontSize = theme?.fontSize || getFontSizePreference();
    },
    chooseAccent(value) {
      this.editing = false;
      this.sync(setAccentPreference(value));
    },
    choose(key, value) {
      this.sync(key === 'theme' ? setThemePreference(value) : setFontSizePreference(value));
    },
  },
};
</script>

<style scoped>
.appearance {
  display: grid;
  min-width: 0;
  gap: 8px;
  padding: 14px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  color: var(--text-color);
  font-size: var(--font-size-sm);
  line-height: 1.35;
}
.appearance__heading,
.appearance__custom,
.appearance__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.appearance__custom {
  min-height: 40px;
  color: var(--accent-color);
  cursor: pointer;
}
.picker { display: grid; gap: 5px; }
.picker slider { flex: 1; min-width: 0; }
.appearance__custom:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}
.preview {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 9px;
  padding: 12px 4px;
  background: var(--page-color);
  border-radius: var(--radius-md);
}
.preview text { padding: 5px 8px; border-radius: var(--radius-sm); }
.preview__main { background: var(--accent-color); color: var(--on-accent-color); }
.preview__literary { background: var(--reading-literary-bg); color: var(--reading-literary-color); }
.preview__colloquial {
  background: var(--reading-colloquial-bg);
  color: var(--reading-colloquial-color);
}
.preview__inferred { background: var(--reading-inferred-bg); color: var(--reading-inferred-color); }
.appearance__heading { font-size: var(--font-size-base); font-weight: 700; }
.appearance__value { color: var(--accent-color); font-size: var(--font-size-sm); }
.appearance__label { color: var(--text-secondary-color); }
.appearance__palette, .appearance__segments { display: grid; min-width: 0; }
.appearance__palette { grid-template-columns: repeat(6, minmax(0, 1fr)); }
.appearance__segments {
  flex: 1;
  grid-template-columns: minmax(4.4em, 1fr) repeat(2, minmax(0, 1fr));
  padding: 3px;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.appearance__option, .appearance__swatch {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-secondary-color);
  min-height: 44px;
  border-radius: var(--radius-sm);
  cursor: pointer;
}
.appearance__swatch {
  flex-direction: column;
  gap: 5px;
  padding: 6px 0;
  font-size: var(--font-size-xs);
}
.appearance__ink { width: 21px; height: 21px; border-radius: 50%; }
.selected { color: var(--accent-color); font-weight: 700; }
.selected .appearance__ink {
  box-shadow: 0 0 0 2px var(--surface-color), 0 0 0 4px var(--accent-color);
}
.appearance__option.selected {
  background: var(--surface-color);
  box-shadow: 0 1px 3px var(--border-color);
}
.appearance__option:focus-visible, .appearance__swatch:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
@media (max-width: 375px) {
  .appearance__palette { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

.appearance--compact {
  gap: 5px;
  padding: 10px 14px 14px;
  grid-template-columns: minmax(0, 1fr);
}
.appearance--compact .appearance__heading {
  flex-wrap: wrap;
  gap: 2px 8px;
}
.appearance--compact .appearance__palette { grid-template-columns: repeat(6, minmax(0, 1fr)); }
.appearance--compact .appearance__swatch { padding: 0; }
.appearance--compact .appearance__ink { width: 23px; height: 23px; }
.appearance--compact .appearance__option {
  min-height: 36px;
  text-align: center;
  overflow-wrap: anywhere;
}
.appearance--compact .appearance__row { gap: 8px; }
.appearance--compact .appearance__segments {
  grid-template-columns: minmax(0, 1.45fr) repeat(2, minmax(0, 1fr));
}
</style>
