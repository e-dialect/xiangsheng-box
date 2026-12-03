export default function entryStatusLabel(status) {
  return {
    draft: '初稿',
    reviewed: '已整理',
    disputed: '有分歧',
    redirected: '已合并跳转',
  }[status] || '待整理';
}
