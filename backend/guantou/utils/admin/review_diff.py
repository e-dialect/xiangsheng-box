"""Display changes to comparable text in existing, authorized audit snapshots."""

from difflib import SequenceMatcher

from django.utils.html import format_html, format_html_join

TEXT_FIELDS = {
    "summary": "词条释义",
    "gloss": "义项",
    "original_gloss": "录音大意",
    "writing": "写法",
    "base_romanization": "逐字音",
    "surface_romanization": "连读音",
    "plan_romanization": "拼音",
    "ipa": "音标",
}


def changed_text(before, after):
    # Avoid quadratic comparisons on unusually long text. The full snapshots
    # remain available below the summary on the detail page.
    if max(len(before), len(after)) > 512:
        return "长文本有改动，请打开记录查看完整快照。"
    parts = []
    for op, i, j, k, end in SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        if op == "equal":
            parts.append((before[i:j],))
        if op in {"delete", "replace"}:
            parts.append((format_html("<del>{}</del>", before[i:j]),))
        if op in {"insert", "replace"}:
            parts.append((format_html("<ins>{}</ins>", after[k:end]),))
    return format_html_join("", "{}", parts)


def review_diff(before, after):
    if not isinstance(before, dict) or not isinstance(after, dict):
        return "—"
    return (
        format_html_join(
            "",
            '<div class="review-diff"><b>{}</b> {}</div>',
            (
                (label, changed_text(before[key], after[key]))
                for key, label in TEXT_FIELDS.items()
                if isinstance(before.get(key), str)
                and isinstance(after.get(key), str)
                and before[key] != after[key]
            ),
        )
        or "—"
    )
