<template>
  <PageShell
    title="编辑资料"
    :back-fallback="ROUTES.mine"
  >
    <template #before>
      <view
        v-if="avatarSheetOpen"
        class="avatar-mask"
        @tap="closeAvatarSheet"
      >
        <view class="avatar-mask-dim" />
        <view
          class="avatar-sheet"
          @tap.stop
        >
          <view class="sheet-title">
            更换头像
          </view>
          <view class="sheet-copy">
            {{ avatarSheetCopy }}
          </view>
          <view
            v-if="avatarBusy"
            class="sheet-copy"
          >
            正在上传头像…
          </view>
          <view
            class="sheet-item pressable"
            @tap="pickFromAlbum"
          >
            从相册选择
          </view>
          <view
            class="sheet-item pressable"
            @tap="pickFromCamera"
          >
            拍照
          </view>
          <!-- 微信头像必须用原生 button open-type="chooseAvatar"。 -->
          <!--  #ifdef  MP-WEIXIN -->
          <view
            v-if="canUseWechatAuth"
            class="sheet-item pressable"
            @tap="pickFromChat"
          >
            从聊天记录选择
          </view>
          <button
            v-if="canUseWechatAuth"
            class="sheet-item sheet-button pressable"
            open-type="chooseAvatar"
            :disabled="saving || avatarBusy"
            @chooseavatar="onChooseWechatAvatar"
          >
            使用微信头像
          </button>
          <!--  #endif -->
          <view
            class="sheet-item sheet-cancel pressable"
            @tap="closeAvatarSheet"
          >
            取消
          </view>
        </view>
      </view>
    </template>

    <view
      v-if="loading"
      class="state-card"
    >
      正在读取资料…
    </view>
    <view
      v-else-if="loadError"
      class="state-card"
    >
      <view>{{ loadError }}</view>
      <BaseButton
        class="state-action"
        block
        @click="getInfo"
      >
        重试
      </BaseButton>
    </view>
    <view
      v-else
      class="profile-form"
    >
      <view
        v-if="saveError"
        class="form-error"
      >
        {{ saveError }}
      </view>
      <view
        v-if="saving"
        role="status"
      >
        正在保存资料…
      </view>
      <view class="edit-hero">
        <view
          class="avatar-hit pressable"
          @tap="openAvatarSheet"
          @click="openAvatarSheet"
        >
          <image
            v-if="avatarSrc"
            class="hero-avatar"
            :src="avatarSrc"
            mode="aspectFill"
          />
          <view
            v-else
            class="hero-avatar hero-avatar--fallback"
            aria-hidden="true"
          >
            {{ avatarFallback }}
          </view>
          <view class="avatar-edit-mark">
            更换
          </view>
        </view>
        <view class="edit-hero-copy">
          <view class="edit-hero-eyebrow">
            你的公开身份
          </view>
          <view class="edit-hero-name">
            {{ profileDisplayName }}
          </view>
          <view class="edit-hero-hint">
            {{ avatarHint }}
          </view>
        </view>
      </view>

      <SectionBlock title="公开档案">
        <t-cell
          v-if="!originalAccount"
          title="用户名"
          :note="displayUsername || '未填写'"
          arrow
          hover
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          :aria-label="`修改用户名，当前为${displayUsername || '未填写'}`"
          role="button"
          tabindex="0"
          @click="goUserUsername"
          @keydown.enter="goUserUsername"
          @keydown.space.prevent="goUserUsername"
        />
        <t-cell
          title="昵称"
          :note="displayNickname || '未填写'"
          arrow
          hover
          :bordered="false"
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          :aria-label="`修改昵称，当前为${displayNickname || '未填写'}`"
          role="button"
          tabindex="0"
          @click="goUserNickname"
          @keydown.enter="goUserNickname"
          @keydown.space.prevent="goUserNickname"
        />
      </SectionBlock>

      <SectionBlock title="账号与安全（仅自己可见）">
        <view
          v-if="privatePhoneLogin"
          class="private-login-name"
        >
          <view>登录用户名</view>
          <text
            selectable
            user-select
          >
            {{ privatePhoneLogin }}
          </text>
          <view>请妥善保存。更换手机号后，仍可用这个用户名和密码登录原账号。</view>
        </view>
        <t-cell
          v-if="originalContact"
          title="预留联系方式"
          :description="originalContact"
          :custom-style="profileCellStyle"
        />
        <t-cell
          v-if="originalAccount && user.has_password === true"
          title="登录用户名"
          :note="displayUsername || '未设置'"
          arrow
          hover
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          aria-label="修改登录用户名"
          role="button"
          tabindex="0"
          @click="goUserUsername"
          @keydown.enter="goUserUsername"
          @keydown.space.prevent="goUserUsername"
        />
        <t-cell
          title="邮箱"
          :note="user.email || '未填写'"
          arrow
          hover
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          :aria-label="`修改邮箱，当前为${user.email || '未填写'}`"
          role="button"
          tabindex="0"
          @click="goUserEmail"
          @keydown.enter="goUserEmail"
          @keydown.space.prevent="goUserEmail"
        />
        <t-cell
          title="手机"
          :note="user.telephone || '未填写'"
          arrow
          hover
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          :aria-label="`修改手机，当前为${user.telephone || '未填写'}`"
          role="button"
          tabindex="0"
          @click="goUserPhone"
          @keydown.enter="goUserPhone"
          @keydown.space.prevent="goUserPhone"
        />
        <t-cell
          title="生日"
          :note="date"
          arrow
          hover
          :bordered="false"
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          :aria-label="`修改生日，当前为${date}`"
          role="button"
          tabindex="0"
          @click="openBirthdayPicker"
          @keydown.enter="openBirthdayPicker"
          @keydown.space.prevent="openBirthdayPicker"
        />
      </SectionBlock>

      <SectionBlock title="发音偏好">
        <t-cell
          :title="dialectFieldTitle"
          :note="selectedDialectLabel"
          :description="dialectPreferenceHelp"
          arrow
          hover
          :bordered="false"
          :custom-style="profileCellStyle"
          :note-style="profileCellNoteStyle"
          :aria-label="`修改${dialectFieldTitle}，当前为${selectedDialectLabel}`"
          role="button"
          tabindex="0"
          @click="openDialectPicker"
          @keydown.enter="openDialectPicker"
          @keydown.space.prevent="openDialectPicker"
        />
      </SectionBlock>

      <t-date-time-picker
        v-if="birthdayPickerOpen"
        :visible="birthdayPickerOpen"
        title="生日"
        mode="date"
        format="YYYY-MM-DD"
        start="1960-09-01"
        end="2020-09-01"
        cancel-btn="取消"
        confirm-btn="确定"
        :value="birthdayPickerValue"
        @confirm="onBirthdayConfirm"
        @cancel="closeBirthdayPicker"
        @close="closeBirthdayPicker"
      />
      <DialectSelector
        v-model:visible="dialectPickerOpen"
        :value="selectedDialect?.id || ''"
        :dialects="dialectOptions"
        :default-dialect="user.primary_dialect"
        :owner-scope="user.id || 'guest'"
        :title="dialectFieldTitle"
        @change="onDialectChange"
      />
    </view>
  </PageShell>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import TDateTimePicker from '@tdesign/uniapp/date-time-picker/date-time-picker.vue';
import BaseButton from '@/components/BaseButton.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import PageShell from '@/components/PageShell.vue';
import SectionBlock from '@/components/SectionBlock.vue';
import { notify, notifySuccess } from '@/services/feedback';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { uploadFile } from '@/services/file';
import { listAllDialects } from '@/services/guantou';
import {
  goLogin,
  goUserEmail,
  goUserNickname,
  goUserPhone,
  goUserUsername,
  ROUTES,
} from '@/services/navigation';
import { readAppSession, resolveSessionUserId } from '@/services/session';
import { changeUserInfo, getUserInfo } from '@/services/user';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import visibleProfileName, { isPhoneLoginName } from '@/services/users/profileIdentity';

const app = getApp();
// 微信头像只能写在原生 button[open-type=chooseAvatar] 上，因此保留小程序条件编译。
// H5 没有这项开放能力，只保留相册/拍照。微信昵称改在修改昵称页授权填入。
const BIRTHDAY_START = '1960-09-01';
const BIRTHDAY_END = '2020-09-01';
const BIRTHDAY_FALLBACK = '1990-01-01';
const PROFILE_CELL_STYLE = 'padding: var(--space-3) 0;';
const PROFILE_CELL_NOTE_STYLE = [
  'max-width: 64%',
  'min-width: 0',
  'text-align: right',
  'white-space: normal',
  'word-break: break-word',
  'overflow-wrap: anywhere',
].join('; ');

function fieldErrorMessage(error, field) {
  const item = error?.data?.[field] || error?.data?.user?.[field];
  if (typeof item === 'string') return item;
  if (item?.message) return item.message;
  return '';
}

function pickerEventValue(event) {
  if (event == null) return undefined;
  if (Object.prototype.hasOwnProperty.call(event, 'detail')) {
    return event.detail?.value ?? event.detail;
  }
  return event.value;
}

function isDateValue(value) {
  return /^\d{4}-\d{2}-\d{2}$/.test(String(value || ''));
}

export default {
  name: 'EditProfile',
  components: {
    BaseButton,
    DialectSelector,
    PageShell,
    SectionBlock,
    TCell,
    TDateTimePicker,
  },
  data() {
    return {
      ROUTES,
      user: {},
      visible: false,
      requestVersion: 0,
      chooseDialectOnLoad: false,
      date: '未知',
      dialectIndex: -1,
      dialectOptions: [],
      loading: true,
      loadError: '',
      saveError: '',
      saving: false,
      avatarSheetOpen: false,
      avatarBusy: false,
      pickingAvatar: false,
      avatarPreview: '',
      birthdayPickerOpen: false,
      dialectPickerOpen: false,
      canUseWechatAuth: isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH),
      profileCellStyle: PROFILE_CELL_STYLE,
      profileCellNoteStyle: PROFILE_CELL_NOTE_STYLE,
    };
  },
  computed: {
    owner() {
      return String(readAppSession().id);
    },
    originalAccount() {
      return this.user.original_account === true;
    },
    privatePhoneLogin() {
      const { id, username } = this.user;
      if (!id || String(id) !== this.owner || this.user.has_password !== true) return '';
      return isPhoneLoginName(username) ? username : '';
    },
    displayUsername() {
      return visibleProfileName(this.user.username);
    },
    displayNickname() {
      return visibleProfileName(this.user.nickname);
    },
    dialectFieldTitle() {
      return '常用口音';
    },
    originalContact() {
      const hint = this.user.original_contact_hint;
      return [hint?.mail, hint?.phone].filter(Boolean).join(' · ');
    },
    dialectPreferenceHelp() {
      const original = this.user.original_pronunciation_area;
      return !this.selectedDialect && original ? `原发音地点为${original}，可另选常用口音。`
        : '作为新录音的默认口音。未设置本机首选口音时，也用于优先展示读音。';
    },
    selectedDialect() {
      return this.dialectOptions[this.dialectIndex] || null;
    },
    selectedDialectLabel() {
      return this.selectedDialect
        ? dialectBreadcrumb(this.selectedDialect, this.dialectOptions)
        : '未填写方言点';
    },
    birthdayPickerValue() {
      return isDateValue(this.date) ? this.date : BIRTHDAY_FALLBACK;
    },
    avatarSrc() {
      return this.avatarPreview || this.user.avatar;
    },
    profileDisplayName() {
      if (this.displayNickname) return this.displayNickname;
      return (!this.originalAccount && this.displayUsername) || '未命名乡友';
    },
    avatarFallback() {
      return String(this.profileDisplayName).trim().slice(0, 1) || '乡';
    },
    avatarHint() {
      if (this.canUseWechatAuth) {
        return '点击头像更换。可用相册、拍照、聊天图片，或授权微信头像。';
      }
      return '点击头像更换，可用相册或相机选取。';
    },
    avatarSheetCopy() {
      if (this.canUseWechatAuth) {
        return '选好后立刻上传并保存。使用微信头像需要点选授权。';
      }
      return '选好照片后立刻上传并保存。';
    },
  },
  watch: {
    owner(id) {
      this.requestVersion += 1;
      this.user = {};
      this.dialectIndex = -1;
      this.date = '未知';
      this.saving = false;
      this.loading = true;
      this.saveError = '';
      this.loadError = '';
      this.avatarPreview = '';
      this.avatarBusy = false;
      this.pickingAvatar = false;
      this.avatarSheetOpen = false;
      this.birthdayPickerOpen = false;
      this.dialectPickerOpen = false;
      if (id && this.visible) this.getInfo();
    },
  },
  onLoad(query = {}) {
    this.chooseDialectOnLoad = String(query.choose_dialect) === '1';
  },
  onShow() {
    this.visible = true;
    this.canUseWechatAuth = isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH);
    if (!resolveSessionUserId()) {
      goLogin({}, { reset: true });
      return;
    }
    if (this.pickingAvatar || this.avatarBusy || this.saving) return;
    this.getInfo();
  },
  onHide() { this.visible = false; },
  onUnload() {
    this.visible = false;
    this.requestVersion += 1;
  },
  methods: {
    currentOwner(version) {
      return version === this.requestVersion && this.user.id
        && String(this.user.id) === String(readAppSession().id);
    },
    goUserNickname,
    goUserEmail,
    goUserPhone,
    goUserUsername,
    openAvatarSheet() {
      if (this.saving || this.avatarBusy) return;
      this.avatarSheetOpen = true;
    },
    closeAvatarSheet() {
      if (this.saving || this.avatarBusy) return;
      this.avatarSheetOpen = false;
    },
    openBirthdayPicker() {
      if (this.saving || this.avatarBusy) return;
      this.birthdayPickerOpen = true;
    },
    closeBirthdayPicker() {
      this.birthdayPickerOpen = false;
    },
    openDialectPicker() {
      if (this.saving || this.avatarBusy) return;
      if (!this.dialectOptions.length) {
        notify({ title: '暂时没有方言点可选' });
        return;
      }
      this.dialectPickerOpen = true;
    },
    closeDialectPicker() {
      this.dialectPickerOpen = false;
    },
    isUserCancel(error) {
      const message = error?.errMsg || error?.message || '';
      return /cancel/i.test(message);
    },
    chooseImagePath(sourceType) {
      return new Promise((resolve, reject) => {
        uni.chooseImage({
          count: 1,
          sizeType: ['compressed'],
          sourceType,
          success: (res) => {
            const path = res.tempFilePaths?.[0]
              || res.tempFiles?.[0]?.path
              || res.tempFiles?.[0]?.tempFilePath
              || '';
            if (!path) {
              reject(new Error('未选择图片'));
              return;
            }
            resolve(path);
          },
          fail: reject,
        });
      });
    },
    async saveAvatarFromPath(path, { closeSheet = true } = {}) {
      const version = this.requestVersion;
      if (!path || this.saving || this.avatarBusy || !this.currentOwner(version)) return;
      this.avatarBusy = true;
      this.saveError = '';
      this.avatarPreview = path;
      try {
        const uploaded = await uploadFile(path, { formData: { purpose: 'avatar' } });
        if (!this.currentOwner(version)) return;
        const url = uploaded?.url;
        if (!url) {
          throw new Error('头像上传失败，请检查网络后重试');
        }
        await this.persistUser({ avatar: url });
        if (!this.currentOwner(version)) return;
        this.avatarPreview = '';
        if (closeSheet) this.avatarSheetOpen = false;
      } catch (error) {
        if (!this.currentOwner(version)) return;
        this.avatarPreview = '';
        this.saveError = fieldErrorMessage(error, 'avatar')
          || error?.message
          || '头像上传失败，请检查网络后重试';
        notify({ title: this.saveError });
      } finally {
        if (version === this.requestVersion) this.avatarBusy = false;
      }
    },
    async withAvatarPicker(run, failMessage) {
      const version = this.requestVersion;
      this.pickingAvatar = true;
      try {
        const path = await run();
        if (this.currentOwner(version)) await this.saveAvatarFromPath(path);
      } catch (error) {
        if (!this.currentOwner(version) || this.isUserCancel(error)) return;
        this.saveError = failMessage;
        notify({ title: this.saveError });
      } finally {
        if (version === this.requestVersion) this.pickingAvatar = false;
      }
    },
    async pickFromAlbum() {
      await this.withAvatarPicker(() => this.chooseImagePath(['album']), '选择相册图片失败');
    },
    async pickFromCamera() {
      await this.withAvatarPicker(() => this.chooseImagePath(['camera']), '拍照失败');
    },
    async pickFromChat() {
      await this.withAvatarPicker(async () => {
        const path = await new Promise((resolve, reject) => {
          uni.chooseMessageFile({
            count: 1,
            type: 'image',
            success: (res) => {
              const file = res.tempFiles?.[0] || {};
              const nextPath = file.path || file.tempFilePath || '';
              if (!nextPath) {
                reject(new Error('未选择图片'));
                return;
              }
              resolve(nextPath);
            },
            fail: reject,
          });
        });
        return path;
      }, '选择聊天记录图片失败');
    },
    async onChooseWechatAvatar(event) {
      const path = event?.detail?.avatarUrl || '';
      await this.saveAvatarFromPath(path);
    },
    async getInfo() {
      const id = resolveSessionUserId();
      if (!id) return;
      this.requestVersion += 1;
      const version = this.requestVersion;
      const current = () => version === this.requestVersion
        && String(id) === String(readAppSession().id);
      this.loading = true;
      this.loadError = '';
      try {
        const [options, userInfo] = await Promise.all([listAllDialects(), getUserInfo(id, true)]);
        if (!current()) return;
        if (String(userInfo.user.id) !== String(id)) throw new Error('账户已更换，请重新查看');
        this.dialectOptions = options;
        this.user = { ...userInfo.user };
        this.date = userInfo.user.birthday || '未知';
        this.dialectIndex = userInfo.user.primary_dialect
          ? this.dialectOptions.findIndex(
            (dialect) => dialect.id === userInfo.user.primary_dialect.id,
          )
          : -1;
      } catch (error) {
        if (!current()) return;
        this.loadError = error?.message || '资料加载失败，请检查网络后重试';
      } finally {
        if (current()) this.loading = false;
      }
      if (this.chooseDialectOnLoad && !this.loadError) {
        this.chooseDialectOnLoad = false;
        this.openDialectPicker();
      }
    },
    async persistUser(changes) {
      const version = this.requestVersion;
      if (this.saving || !this.currentOwner(version)) return false;
      const nextUser = { ...this.user, ...changes };
      this.saving = true;
      this.saveError = '';
      try {
        const fields = this.originalAccount ? changes : nextUser;
        const res = await changeUserInfo(this.user.id, fields);
        if (!this.currentOwner(version)) return false;
        this.user = { ...(res.user || nextUser) };
        app.globalData.userInfo = this.user;
        notifySuccess('修改成功');
        return true;
      } catch (error) {
        if (!this.currentOwner(version)) return false;
        this.saveError = fieldErrorMessage(error, 'primary_dialect')
          || fieldErrorMessage(error, 'birthday')
          || fieldErrorMessage(error, 'telephone')
          || fieldErrorMessage(error, 'avatar')
          || fieldErrorMessage(error, 'nickname')
          || error?.message
          || '保存失败，请检查网络后重试';
        notify({ title: this.saveError });
        return false;
      } finally {
        if (version === this.requestVersion) this.saving = false;
      }
    },
    async onBirthdayConfirm(event) {
      const value = pickerEventValue(event);
      this.closeBirthdayPicker();
      if (!isDateValue(value) || value < BIRTHDAY_START || value > BIRTHDAY_END) return;
      if (value === this.date) return;
      if (await this.persistUser({ birthday: value })) this.date = value;
    },
    async onDialectChange({ value }) {
      const dialectId = Number(value);
      const nextIndex = this.dialectOptions.findIndex((dialect) => dialect.id === dialectId);
      if (nextIndex < 0) return;
      if (nextIndex === this.dialectIndex) return;
      const dialect = this.dialectOptions[nextIndex];
      if (await this.persistUser({ primary_dialect_id: dialect.id })) {
        this.dialectIndex = nextIndex;
      }
    },
  },
};
</script>

<style scoped>
.state-card {
  padding: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  color: var(--text-secondary-color);
}

.state-action {
  margin-top: var(--space-3);
}

.profile-form {
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
}

.form-error {
  margin-bottom: var(--space-3);
  color: var(--danger-color);
  font-size: var(--font-size-sm);
}

.edit-hero {
  margin-bottom: var(--space-4);
  padding: 28rpx;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: linear-gradient(145deg, var(--accent-subtle-color), var(--surface-color));
  display: flex;
  align-items: center;
  gap: 26rpx;
}

.edit-hero-copy {
  min-width: 0;
  flex: 1;
}

.edit-hero-eyebrow {
  color: var(--accent-color);
  font-size: 20rpx;
  font-weight: 800;
  letter-spacing: 4rpx;
}

.edit-hero-name {
  margin-top: 8rpx;
  color: var(--text-color);
  font-family: STSong, SimSun, serif;
  font-size: 36rpx;
  font-weight: 900;
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.edit-hero-hint {
  margin-top: 6rpx;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
}

.hero-avatar {
  width: 132rpx;
  height: 132rpx;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
}

.hero-avatar--fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--accent-color);
  color: var(--on-accent-color);
  font-family: STSong, SimSun, serif;
  font-size: 52rpx;
  font-weight: 900;
}

.avatar-hit {
  position: relative;
  display: block;
  flex: 0 0 auto;
}

.avatar-edit-mark {
  position: absolute;
  right: -6rpx;
  bottom: -4rpx;
  padding: 4rpx 10rpx;
  border: 2rpx solid var(--accent-color);
  border-radius: var(--radius-pill);
  background: var(--surface-color);
  color: var(--accent-color);
  font-size: 18rpx;
  font-weight: 700;
}

.avatar-mask {
  position: fixed;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 100;
  display: flex;
  align-items: flex-end;
}

.avatar-mask-dim {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  left: 0;
  background: var(--text-color);
  opacity: 0.4;
}

.avatar-sheet {
  position: relative;
  z-index: 1;
  width: 100%;
  padding-bottom: var(--space-4);
  border-radius: var(--radius-lg) var(--radius-lg) 0 0;
  background: var(--surface-color);
  overflow: hidden;
}

.sheet-title {
  padding: var(--space-4) var(--space-4) var(--space-1);
  font-size: var(--font-size-lg);
  font-weight: 700;
  text-align: center;
}

.sheet-copy {
  padding: 0 var(--space-4) var(--space-3);
  color: var(--muted-color);
  font-size: var(--font-size-sm);
  line-height: 1.6;
  text-align: center;
}

.sheet-item {
  width: 100%;
  margin: 0;
  padding: var(--space-4);
  background: var(--surface-color);
  color: var(--text-color);
  font-size: var(--font-size-base);
  line-height: 1.6;
  text-align: center;
  border: 0;
  border-top: 1px solid var(--border-color);
  border-radius: 0;
  box-sizing: border-box;
}

.sheet-button {
  display: block;
}

.sheet-button::after {
  border: 0;
}

.private-login-name {
  padding: 24rpx 32rpx;
  line-height: 1.6;
}

.private-login-name text {
  display: block;
  word-break: break-all;
  user-select: text;
  font-weight: 600;
}

.sheet-cancel {
  color: var(--muted-color);
}

.pressable {
  transition: opacity 200ms ease, transform 200ms ease;
}

.pressable:active {
  opacity: 0.72;
  transform: scale(0.98);
}

@media (prefers-reduced-motion: reduce) {
  .pressable {
    transition: none;
  }

  .pressable:active {
    transform: none;
  }
}
</style>
