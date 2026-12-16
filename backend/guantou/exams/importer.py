from guantou.legacy_import import safe_legacy_list
from .models import Certificate, Question


def import_questions(importer):
    from heritage.importer import timestamp

    def question(r):
        options = safe_legacy_list(r["options"])
        item = Question(
            source_id=r["id"],
            question=r["question"],
            options=options,
            answer=r["answer"],
            explanation=r["explanation"] or "",
            visible=bool(r["visibility"]),
            audio_url=r["voice_source"] or "",
            author_id=importer.user_map.get(r["author_id"]),
        )
        item.clean()
        item.save()
        return item

    importer._entity("quiz_quiz", Question, question)
    importer._entity(
        "quiz_cert",
        Certificate,
        lambda r: Certificate.objects.create(
            number=r["id"],
            name=r["name"],
            place=r["place"],
            sequence=r["sequence"],
            level=r["level"],
            grade=r["grade"],
            scores=safe_legacy_list(r["scores"]),
            issued_at=timestamp(r["time"]),
            user_id=importer.user_map.get(r["user_id"]),
        ),
    )
    if "quiz_quiz" in importer.tables:
        allowed = [
            row["id"] for row in importer._rows("quiz_quiz") if row["visibility"]
        ]
        Question.objects.filter(source_id__isnull=False).exclude(
            source_id__in=allowed
        ).update(visible=False)
