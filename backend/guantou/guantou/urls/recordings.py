from ..v2_views import (
    EvidenceRecordViewSet,
    RecordingEntryLinkViewSet,
    RecordingViewSet,
    UsageAttestationViewSet,
)


def register(router):
    router.register("recordings", RecordingViewSet, basename="recording")
    router.register(
        "recording-entry-links",
        RecordingEntryLinkViewSet,
        basename="recording-entry-link",
    )
    router.register(
        "usage-attestations",
        UsageAttestationViewSet,
        basename="usage-attestation",
    )
    router.register(
        "evidence-records", EvidenceRecordViewSet, basename="evidence-record"
    )
