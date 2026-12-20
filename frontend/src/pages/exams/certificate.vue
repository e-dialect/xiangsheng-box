<template>
  <PageShell
    class="certificate-shell"
    title="PLPT 证书查验"
    :scroll="false"
  >
    <view class="certificate-page">
      <BaseLoading
        v-if="loading"
        text="正在查验证书…"
      />
      <BaseForm
        v-else-if="!certificate"
        :data="form"
        class="certificate-lookup"
      >
        <view class="certificate-lookup-copy">
          输入证书编号，查看公开签发状态。
        </view>
        <BaseField
          v-model="form.id"
          name="id"
          label="证书编号"
          placeholder="输入 PLPT 证书编号"
          help="PLPT 后接 10 位数字或 20 位十六进制字符。"
          :maxlength="48"
          confirm-type="search"
          @enter="lookup"
        />
        <BaseButton
          text="查验证书"
          :disabled="!form.id.trim()"
          :loading="loading"
          @click="lookup"
        />
        <text
          v-if="error"
          class="certificate-error"
        >
          {{ error }}
        </text>
      </BaseForm>
      <template v-else-if="certificate">
        <view
          class="certificate-paper"
          :class="{ 'certificate-paper--revoked': certificate.status === 'revoked' }"
        >
          <view class="certificate-brand">
            PLPT · PU XIAN LANGUAGE PROFICIENCY TEST
          </view>
          <view class="certificate-heading">
            {{ fullCertificate ? '莆仙话能力证书' : '莆仙话能力证书查验' }}
          </view>
          <view
            class="certificate-status"
            :class="`status-${certificate.status}`"
          >
            {{ certificate.status === 'revoked' ? '已撤销' : '有效证书' }}
          </view>
          <view class="certificate-name">
            {{ certificate.name || certificate.name_masked || '持证人' }}
          </view>
          <view class="certificate-line">
            证书编号：{{ certificate.id }}
          </view>
          <view class="certificate-line">
            认证级别：{{ certificate.level }}
          </view>
          <view
            v-if="certificate.place"
            class="certificate-line"
          >
            考点：{{ certificate.place }}
          </view>
          <view
            v-if="certificate.grade"
            class="certificate-line"
          >
            等第：{{ certificate.grade }}
          </view>
          <view
            v-if="certificate.sequence"
            class="certificate-line"
          >
            认证次数：{{ certificate.sequence }}
          </view>
          <view
            v-if="certificate.scores?.length"
            class="certificate-scores"
          >
            <view class="scores-title">
              成绩记录
            </view>
            <view
              v-for="(score, index) in certificate.scores"
              :key="index"
              class="score-row"
            >
              <text>{{ scoreLabels[index] || `项目 ${index + 1}` }}</text>
              <text>{{ score }} / 100</text>
            </view>
          </view>
          <view class="certificate-line">
            签发时间：{{ dateLabel }}
          </view>
          <view
            v-if="verificationUrl"
            class="certificate-verification"
          >
            <view class="certificate-qr">
              <TQrcode
                ref="verificationCode"
                :value="verificationUrl"
                :size="132"
                level="Q"
                color="#111111"
                bg-color="#ffffff"
                aria-label="证书查验二维码"
              />
            </view>
            <text class="certificate-line">
              扫码查看证书当前状态
            </text>
          </view>
          <view class="certificate-footnote">
            {{ certificate.name ? '证书有效状态以查验页面为准。' : '公开查验记录，持证人姓名已脱敏。' }}
          </view>
        </view>
        <view class="certificate-actions no-print">
          <BaseButton
            v-if="verificationUrl"
            :text="fullCertificate ? '打印或保存为 PDF' : '打印查验记录'"
            @click="print"
          />
          <text
            v-if="error"
            class="certificate-error"
            role="status"
          >
            {{ error }}
          </text>
          <BaseButton
            variant="ghost"
            text="参加莆仙话自测"
            @click="openExam"
          />
          <BaseButton
            variant="ghost"
            text="查另一证书"
            @click="newLookup"
          />
        </view>
      </template>
    </view>
  </PageShell>
</template>

<script>
import TQrcode from '@tdesign/uniapp/qrcode/qrcode.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import PageShell from '@/components/PageShell.vue';
import { examCertificateVerificationUrl, loadExamCertificate } from '@/services/exams';
import { openPage, ROUTES } from '@/services/navigation';
import { isH5Runtime } from '@/services/platform';
import { captureSessionCheck, readAppSession } from '@/services/session';

const activeLookups = new WeakMap();

export default {
  components: {
    BaseButton, BaseField, BaseForm, BaseLoading, PageShell, TQrcode,
  },
  data() {
    return {
      id: '',
      form: { id: '' },
      certificate: null,
      loading: true,
      error: '',
      printable: isH5Runtime(),
      scoreLabels: ['听力', '选择', '判断', '简答'],
    };
  },
  computed: {
    viewerId() {
      return readAppSession().id;
    },
    fullCertificate() {
      return Boolean(this.certificate?.name && this.certificate.status === 'valid');
    },
    verificationUrl() {
      if (!this.printable || !this.certificate || typeof window === 'undefined') return '';
      const { origin } = window.location;
      return examCertificateVerificationUrl(this.certificate.id, origin, import.meta.env.BASE_URL);
    },
    dateLabel() {
      if (!this.certificate?.issued_at) return '—';
      const date = new Date(this.certificate.issued_at);
      return Number.isNaN(date.getTime()) ? this.certificate.issued_at : date.toLocaleDateString();
    },
  },
  watch: {
    viewerId() { this.checkSession(); },
  },
  mounted() {
    // #ifdef H5
    window.addEventListener('storage', this.checkSession);
    window.addEventListener('pageshow', this.checkSession);
    window.addEventListener('focus', this.checkSession);
    window.addEventListener('beforeprint', this.checkSession);
    document.addEventListener('visibilitychange', this.checkSession);
    // #endif
  },
  beforeUnmount() {
    activeLookups.delete(this);
    // #ifdef H5
    window.removeEventListener('storage', this.checkSession);
    window.removeEventListener('pageshow', this.checkSession);
    window.removeEventListener('focus', this.checkSession);
    window.removeEventListener('beforeprint', this.checkSession);
    document.removeEventListener('visibilitychange', this.checkSession);
    // #endif
  },
  onShow() { this.checkSession(); },
  onUnload() { activeLookups.delete(this); },
  onLoad(query = {}) {
    this.id = query.id || query.number || '';
    this.form.id = this.id;
    if (this.id) this.load(this.id);
    else this.loading = false;
  },
  methods: {
    checkSession() {
      const current = activeLookups.get(this);
      if (!current || current()) return true;
      this.newLookup();
      this.error = '登录状态已变化，请重新查验。';
      return false;
    },
    lookup() {
      this.id = this.form.id.trim();
      if (!this.id) {
        this.error = '请输入证书编号。';
        return;
      }
      this.load(this.id);
    },
    newLookup() {
      activeLookups.delete(this);
      this.loading = false;
      this.id = '';
      this.form.id = '';
      this.certificate = null;
      this.error = '';
    },
    async load(id) {
      const lookup = captureSessionCheck();
      activeLookups.set(this, lookup);
      const current = () => activeLookups.get(this) === lookup && this.checkSession();
      this.certificate = null;
      this.loading = true;
      this.error = '';
      try {
        const result = await loadExamCertificate(id);
        if (current()) this.certificate = result;
      } catch (error) {
        if (current()) this.error = error.message || '请核对证书编号后重试。';
      } finally {
        if (current()) this.loading = false;
      }
    },
    print() {
      if (!this.checkSession() || !this.verificationUrl) return;
      if (!this.$refs.verificationCode?.canvasReady) {
        this.error = '查验码正在生成，请稍后重试。';
        return;
      }
      this.error = '';
      window.print();
    },
    openExam() { openPage(ROUTES.exams); },
  },
};
</script>

<style scoped>
.certificate-page {
  display: grid;
  gap: var(--space-4);
}
.certificate-lookup {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.certificate-lookup-copy,
.certificate-error {
  color: var(--text-secondary-color);
  line-height: 1.6;
}
.certificate-error {
  color: var(--danger-color);
}
.certificate-paper {
  position: relative;
  display: grid;
  justify-items: center;
  gap: var(--space-3);
  overflow: hidden;
  padding: var(--space-5);
  border: 2px solid var(--accent-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  text-align: center;
}
.certificate-paper--revoked {
  border-color: var(--danger-color);
}
.certificate-brand {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  letter-spacing: .12em;
}
.certificate-heading {
  color: var(--accent-color);
  font-family: STSong, SimSun, serif;
  font-size: 32rpx;
  font-weight: 900;
}
.certificate-status {
  padding: 4px 12px;
  border-radius: 999px;
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
}
.status-revoked {
  background: var(--danger-subtle-color);
  color: var(--danger-color);
}
.certificate-name {
  font-size: var(--font-size-lg);
  font-weight: 800;
}
.certificate-line {
  color: var(--text-secondary-color);
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.certificate-scores {
  width: 100%;
  max-width: 420px;
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}
.scores-title {
  margin-bottom: var(--space-2);
  font-weight: 700;
}
.score-row {
  display: flex;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 3px 0;
}
.certificate-footnote {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.6;
}
.certificate-actions {
  display: grid;
  gap: var(--space-2);
}
.certificate-verification {
  display: grid;
  justify-items: center;
  gap: var(--space-1);
}
.certificate-qr {
  padding: 12px;
  background: #fff;
}
@page plpt-certificate {
  size: A4 portrait;
  margin: 16mm;
}
@media print {
  :global(html:has(.certificate-shell)),
  :global(body:has(.certificate-shell)),
  :global(uni-app:has(.certificate-shell)),
  :global(uni-page:has(.certificate-shell)),
  :global(uni-page-wrapper:has(.certificate-shell)),
  :global(uni-page-body:has(.certificate-shell)),
  .certificate-shell {
    background: #fff !important;
    color-scheme: light !important;
    height: auto !important;
    min-height: 0 !important;
    overflow: visible !important;
  }
  :global(html:has(.certificate-shell)) {
    page: plpt-certificate;
  }
  .certificate-shell :deep(.shell-topbar),
  .certificate-shell :deep(.shell-grain),
  .certificate-shell :deep(.feedback-host),
  .no-print {
    display: none !important;
  }
  .certificate-shell :deep(.shell-content) {
    padding: 0 !important;
  }
  .certificate-paper {
    max-width: 166mm;
    box-sizing: border-box;
    width: 100%;
    margin: 0 auto;
    padding: 10mm 12mm;
    gap: 4mm;
    border: 2px solid #1d5743;
    border-radius: 0;
    background: #fff;
    color: #111;
    box-shadow: none;
    break-inside: avoid;
    print-color-adjust: exact;
  }
  .certificate-heading {
    color: #1d5743;
    font-size: 26pt;
  }
  .certificate-name {
    color: #111;
    font-size: 20pt;
  }
  .certificate-scores {
    background: #eef5f1;
  }
  .certificate-status {
    color: #1d5743;
    background: #eef5f1;
  }
  .status-revoked {
    color: #822018;
    background: #fff1ef;
  }
  .certificate-brand,
  .certificate-line,
  .certificate-footnote {
    color: #333 !important;
  }
}
</style>
