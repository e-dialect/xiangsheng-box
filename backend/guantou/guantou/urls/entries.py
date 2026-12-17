from ..v2_views import (
    ConceptViewSet,
    EntrySenseViewSet,
    EntryViewSet,
    PronunciationVariantViewSet,
    WritingFormViewSet,
)


def register(router):
    router.register("entries", EntryViewSet, basename="entry")
    router.register("entry-senses", EntrySenseViewSet, basename="entry-sense")
    router.register("writing-forms", WritingFormViewSet, basename="writing-form")
    router.register("concepts", ConceptViewSet, basename="concept")
    router.register(
        "pronunciation-variants",
        PronunciationVariantViewSet,
        basename="pronunciation-variant",
    )
