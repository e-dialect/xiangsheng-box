from django.utils.html import format_html


def audio_player(src, label):
    """Render a source already approved by the calling admin, without fetching it."""
    return format_html(
        '<audio controls preload="none" class="review-audio" aria-label="{}" '
        'src="{}">浏览器不支持音频播放</audio>',
        label,
        src,
    )
