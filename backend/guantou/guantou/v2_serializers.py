from django.db import transaction
from django.core.exceptions import ValidationError
from rest_framework import serializers

from files.recording_media import submission_asset

from .recording_locations import (
    ObservationInput,
    PlaceSerializer,
    resolve_local_observation,
    store_observation,
)
from .models import (
    AdministrativePlace,
    Concept,
    CurationAction,
    CuratorApplication,
    CuratorGrant,
    Dialect,
    DialectCircle,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    LegacyReviewCandidate,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    UsageAttestation,
    WritingForm,
)
from .orthography import display_writings, matching_writing, shared_form, neutral_type
from .v2_scope import has_scope_decisions
from .reading_scheme import display_plan_note, has_shared_contour
from .pronunciation_register import (
    REGISTER_KEY,
    reading_register_annotations,
    store_reading_register,
)
from .shared_serializers import DialectRefSerializer, UserLiteSerializer
from .v2_permissions import (
    is_lexical_curator,
    is_regional_curator,
    can_curate_entry,
    can_curate_recording,
)


def _display_writing(entry):
    rows = display_writings(entry)
    return rows[0]["text"] if rows else ""


class WritingFormSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        # A shared glyph alone never carries a reviewed etymology.
        data["form_type"] = neutral_type(instance.text)
        return data

    class Meta:
        model = WritingForm
        fields = [
            "id",
            "text",
            "normalized_text",
            "form_type",
            "language_tag",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class DialectCircleSerializer(serializers.ModelSerializer):
    dialect = DialectRefSerializer(read_only=True)
    member_count = serializers.IntegerField(read_only=True)
    recording_count = serializers.SerializerMethodField()
    is_member = serializers.BooleanField(read_only=True)

    class Meta:
        model = DialectCircle
        fields = [
            "id",
            "name",
            "description",
            "dialect",
            "member_count",
            "recording_count",
            "is_member",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        view = self.context.get("view")
        if getattr(view, "action", None) == "retrieve":
            navigation = view.directory.navigation(instance)
            if navigation:
                data["navigation"] = navigation
        return data

    def get_recording_count(self, obj):
        view = self.context.get("view")
        if view is not None:
            return view.circle_audio(obj).count()
        return Recording.objects.filter(
            visibility=True,
            usage_dialect_id__in=obj.dialect.descendant_ids(),
        ).count()


class EntryWritingSerializer(serializers.ModelSerializer):
    writing = WritingFormSerializer(read_only=True)

    class Meta:
        model = EntryWriting
        fields = [
            "id",
            "writing",
            "relation_type",
            "status",
            "is_current",
            "note",
            "created_at",
        ]
        read_only_fields = fields


class ConceptSerializer(serializers.ModelSerializer):
    class Meta:
        model = Concept
        fields = ["id", "code", "label", "definition", "external_refs"]
        read_only_fields = fields


class ConceptLinkSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="concept.id", read_only=True)
    code = serializers.CharField(source="concept.code", read_only=True)
    label = serializers.CharField(source="concept.label", read_only=True)
    note = serializers.SerializerMethodField()

    def get_note(self, obj):
        from lexicon.sources import public_concept_note

        return public_concept_note(obj.note)

    class Meta:
        model = EntrySenseConcept
        fields = ["id", "code", "label", "relation_type", "note"]
        read_only_fields = fields


class EntryRefSerializer(serializers.ModelSerializer):
    display_writing = serializers.SerializerMethodField()

    class Meta:
        model = Entry
        fields = ["id", "display_writing", "summary", "identity_note", "status"]
        read_only_fields = fields

    def get_display_writing(self, obj):
        return _display_writing(obj)

    def to_representation(self, instance):
        from lexicon.credits import public_note

        data = super().to_representation(instance)
        for field in ("summary", "identity_note"):
            data[field] = public_note(data[field])
        return data


class EntrySenseSerializer(serializers.ModelSerializer):
    entry = EntryRefSerializer(read_only=True)
    entry_id = serializers.PrimaryKeyRelatedField(
        source="entry", queryset=Entry.objects.all(), write_only=True
    )
    concepts = ConceptLinkSerializer(source="concept_links", many=True, read_only=True)
    concept_ids = serializers.PrimaryKeyRelatedField(
        source="new_concepts",
        queryset=Concept.objects.exclude(lexicon_profile__public=False),
        many=True,
        required=False,
        write_only=True,
    )
    created_by = UserLiteSerializer(read_only=True)

    class Meta:
        model = EntrySense
        fields = [
            "id",
            "entry",
            "entry_id",
            "sense_number",
            "gloss",
            "usage_note",
            "examples",
            "status",
            "concepts",
            "concept_ids",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "status", "created_by", "created_at", "updated_at"]

    def to_representation(self, instance):
        from lexicon.credits import public_fields

        data = super().to_representation(instance)
        for field in ("gloss", "usage_note", "examples"):
            data[field] = public_fields(data[field])
        return data

    def create(self, validated_data):
        concepts = validated_data.pop("new_concepts", [])
        request = self.context["request"]
        with transaction.atomic():
            sense = EntrySense.objects.create(created_by=request.user, **validated_data)
            for concept in concepts:
                EntrySenseConcept.objects.get_or_create(
                    sense=sense,
                    concept=concept,
                    relation_type=EntrySenseConcept.RelationType.EXACT,
                    defaults={"created_by": request.user},
                )
        return sense

    def update(self, instance, validated_data):
        if (
            instance.bound_pronunciation_id
            and "entry" in validated_data
            and validated_data["entry"].pk != instance.entry_id
        ):
            raise serializers.ValidationError({"entry_id": "请先解除义项的读音限定"})
        concepts = validated_data.pop("new_concepts", [])
        instance = super().update(instance, validated_data)
        for concept in concepts:
            EntrySenseConcept.objects.get_or_create(
                sense=instance,
                concept=concept,
                relation_type=EntrySenseConcept.RelationType.EXACT,
                defaults={"created_by": self.context["request"].user},
            )
        return instance


class ProtectedScopeUpdateMixin:
    """Only uncurated drafts may edit scope outside the semantic service."""

    def update(self, instance, validated_data):
        with transaction.atomic():
            instance = type(instance).objects.select_for_update().get(pk=instance.pk)
            scope = validated_data.get(self.scope_field, serializers.empty)
            if scope is not serializers.empty:
                new_id = scope.pk if scope is not None else None
                old_id = getattr(instance, f"{self.scope_field}_id")
                if new_id != old_id and (
                    instance.status != "draft"
                    or has_scope_decisions(instance, self.scope_target_type)
                ):
                    raise serializers.ValidationError(
                        {
                            f"{self.scope_field}_id": "已整理对象的地区变更须通过整理操作并提供依据与理由"
                        }
                    )
            return super().update(instance, validated_data)


def page_register_annotations(entries):
    """Resolve a page of prefetched, scoped variants in one evidence batch."""
    return reading_register_annotations(
        variant
        for entry in entries
        for variant in (
            entry.card_variants
            if hasattr(entry, "card_variants")
            else entry.pronunciation_variants.all()
        )
    )


class PronunciationVariantListSerializer(serializers.ListSerializer):
    def get_attribute(self, instance):
        if hasattr(instance, "card_variants"):
            return instance.card_variants
        return super().get_attribute(instance)

    def to_representation(self, data):
        instances = list(data.all() if hasattr(data, "all") else data)
        annotations = self.context.get("page_register_annotations")
        self.child.register_annotations = (
            reading_register_annotations(instances)
            if annotations is None
            else annotations
        )
        return super().to_representation(instances)


class PronunciationVariantSerializer(
    ProtectedScopeUpdateMixin, serializers.ModelSerializer
):
    scope_field = "dialect"
    scope_target_type = "pronunciation"
    entry = EntryRefSerializer(read_only=True)
    entry_id = serializers.PrimaryKeyRelatedField(
        source="entry", queryset=Entry.objects.all(), write_only=True
    )
    dialect = DialectRefSerializer(read_only=True)
    dialect_id = serializers.PrimaryKeyRelatedField(
        source="dialect", queryset=Dialect.objects.all(), write_only=True
    )
    created_by = UserLiteSerializer(read_only=True)
    register_annotation = serializers.JSONField(
        required=False, allow_null=True, write_only=True
    )

    class Meta:
        model = PronunciationVariant
        list_serializer_class = PronunciationVariantListSerializer
        fields = [
            "id",
            "entry",
            "entry_id",
            "dialect",
            "dialect_id",
            "ipa",
            "ipa_context",
            "plan_romanization",
            "plan_note",
            "plan_version",
            "base_romanization",
            "surface_romanization",
            "reading_type",
            "register_annotation",
            "usage_note",
            "status",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "ipa_context",
            "plan_version",
            "plan_romanization",
            "plan_note",
            "id",
            "status",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        from lexicon.credits import public_note

        data["usage_note"] = public_note(instance.display_note)
        data["plan_note"] = public_note(display_plan_note(instance))
        if has_shared_contour(instance) and instance.entry.visibility:
            data["shared_contour"] = True
        annotations = getattr(self, "register_annotations", None)
        if annotations is None:
            annotations = reading_register_annotations([instance])
        data["register_annotation"] = annotations.get(instance.pk)
        return data

    def validate(self, attrs):
        attrs = super().validate(attrs)
        values = [
            attrs.get("ipa", getattr(self.instance, "ipa", "")),
            attrs.get(
                "base_romanization",
                getattr(self.instance, "base_romanization", ""),
            ),
            attrs.get(
                "surface_romanization",
                getattr(self.instance, "surface_romanization", ""),
            ),
        ]
        if not any(str(value or "").strip() for value in values):
            raise serializers.ValidationError("地区读音至少需要 IPA 或一种罗马字")
        if (
            self.instance is not None
            and self.instance.status == "reviewed"
            and attrs.get("reading_type", self.instance.reading_type)
            != self.instance.reading_type
        ):
            actor = self.context["request"].user
            if not (
                is_lexical_curator(actor)
                or is_regional_curator(actor, self.instance.dialect)
            ):
                raise serializers.ValidationError(
                    {"reading_type": "已核定读音请提交文白建议"}
                )
        if (
            self.instance is not None
            and "entry" in attrs
            and attrs["entry"].pk != self.instance.entry_id
            and self.instance.bound_senses.exists()
        ):
            raise serializers.ValidationError({"entry_id": "请先解除义项的读音限定"})
        if self.instance is None and "register_annotation" in attrs:
            raise serializers.ValidationError(
                {"register_annotation": "请先建立并整理确认这条地区读音"}
            )
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        annotation = validated_data.pop("register_annotation", serializers.empty)
        instance = super().update(instance, validated_data)
        if annotation is not serializers.empty:
            try:
                store_reading_register(
                    instance, annotation, self.context["request"].user
                )
            except ValidationError as error:
                raise serializers.ValidationError(
                    {"register_annotation": error.messages}
                ) from error
        return instance

    def create(self, validated_data):
        return PronunciationVariant.objects.create(
            created_by=self.context["request"].user,
            **validated_data,
        )


class EntryCardSerializer(serializers.ModelSerializer):
    display_writings = serializers.SerializerMethodField()
    matched_writing = serializers.SerializerMethodField()

    def get_display_writings(self, obj):
        return self._forms

    def get_matched_writing(self, obj):
        request = self.context.get("request")
        if (
            request is not None
            and getattr(self.context.get("view"), "action", None) == "list"
        ):
            return matching_writing(obj, self._forms, request.query_params)
        return None

    publication_state = serializers.CharField(read_only=True)
    display_writing = serializers.SerializerMethodField()
    usage_dialect = DialectRefSerializer(read_only=True)
    pronunciation_variants = PronunciationVariantSerializer(many=True, read_only=True)
    concepts = serializers.SerializerMethodField()
    book_sources = serializers.SerializerMethodField()
    recording_count = serializers.SerializerMethodField()
    public_recordings = serializers.SerializerMethodField()
    needs_audio = serializers.SerializerMethodField()
    evidence_count = serializers.IntegerField(read_only=True, default=0)
    attestation_count = serializers.IntegerField(read_only=True, default=0)
    is_bookmarked = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = Entry
        fields = [
            "id",
            "display_writing",
            "display_writings",
            "matched_writing",
            "summary",
            "identity_note",
            "publication_state",
            "usage_dialect",
            "status",
            "pronunciation_variants",
            "concepts",
            "book_sources",
            "recording_count",
            "public_recordings",
            "needs_audio",
            "evidence_count",
            "attestation_count",
            "is_bookmarked",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_display_writing(self, obj):
        return self._forms[0]["text"] if self._forms else ""

    def to_representation(self, instance):
        from lexicon.credits import public_note
        from lexicon.presentation import public_evidenced_gloss

        self._forms = display_writings(instance)
        data = super().to_representation(instance)
        records = getattr(instance, "public_book_sources", ())
        if records:
            data["summary"] = public_evidenced_gloss(data["summary"], records)
            if data.get("senses"):
                originals = {row.pk: row.gloss for row in instance.senses.all()}
                for sense in data["senses"]:
                    sense["gloss"] = public_note(
                        public_evidenced_gloss(
                            originals[sense["id"]],
                            records,
                            sense_number=sense["sense_number"],
                        )
                    )
                    if sense.get("entry"):
                        sense["entry"]["summary"] = public_note(data["summary"])
            for variant in data["pronunciation_variants"]:
                if variant.get("entry"):
                    variant["entry"]["summary"] = public_note(data["summary"])
        for field in ("summary", "identity_note"):
            data[field] = public_note(data[field])
        return data

    def get_book_sources(self, obj):
        from lexicon.credits import public_record

        sources = {}
        for record in getattr(obj, "public_book_sources", ()):
            byline = public_record(record)
            sources[byline["title"], byline["locator"], byline.get("credit_note")] = (
                byline
            )
        return list(sources.values())

    def get_concepts(self, obj):
        values = {}
        senses = obj.card_senses if hasattr(obj, "card_senses") else obj.senses.all()
        for sense in senses:
            links = (
                sense.card_concepts
                if hasattr(sense, "card_concepts")
                else sense.concept_links.all()
            )
            for link in links:
                values[link.concept_id] = {
                    "id": link.concept_id,
                    "code": link.concept.code,
                    "label": link.concept.label,
                }
        return list(values.values())

    def get_public_recordings(self, obj):
        """Minimal clip references for inline playback. Never ship a media URL,
        recorder identity or coordinates with search results. Playback rechecks
        publication, including withdrawal after a page was opened.
        """
        rows = []
        for link in getattr(obj, "available_recording_links", ()):
            if (
                not getattr(link, "public_clip", False)
                or link.status != RecordingEntryLink.Status.ACCEPTED
                or link.role != RecordingEntryLink.Role.PRIMARY
                or not link.is_current
                or (
                    link.sense_id
                    and (
                        link.sense.entry_id != obj.pk
                        or link.sense.status != EntrySense.Status.REVIEWED
                    )
                )
            ):
                continue
            clip = link.recording
            if (
                not clip.visibility
                or clip.status != Recording.Status.PUBLISHED
                or clip.recording_type != Recording.RecordingType.WORD
                or not (
                    clip.media_id or (clip.audio_url or "").strip() not in ("", "null")
                )
            ):
                continue
            rows.append(
                {
                    "id": clip.pk,
                    "usage_dialect": {"id": clip.usage_dialect_id},
                    "reading_type": clip.reading_type,
                    "entry_links": [
                        {
                            "entry_id": obj.pk,
                            "sense_id": link.sense_id,
                            "role": link.role,
                            "status": link.status,
                            "is_current": True,
                        }
                    ],
                }
            )
        return sorted(rows, key=lambda row: row["id"])[:16]

    def get_recording_count(self, obj):
        return len(getattr(obj, "available_recording_links", []))

    def get_needs_audio(self, obj):
        return self.get_recording_count(obj) == 0


class PublicCreatorEntrySerializer(serializers.ModelSerializer):
    display_writing = serializers.SerializerMethodField()
    usage_dialect = DialectRefSerializer(read_only=True)

    class Meta:
        model = Entry
        fields = ("id", "display_writing", "summary", "usage_dialect")
        read_only_fields = fields

    def get_display_writing(self, obj):
        return _display_writing(obj)


class EntrySerializer(ProtectedScopeUpdateMixin, EntryCardSerializer):
    scope_field = "usage_dialect"
    scope_target_type = "entry"
    summary = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False
    )
    usage_dialect_id = serializers.PrimaryKeyRelatedField(
        source="usage_dialect",
        queryset=Dialect.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )
    initial_writing = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, write_only=True
    )
    writing_type = serializers.ChoiceField(
        choices=WritingForm.FormType.choices,
        default=WritingForm.FormType.UNCLASSIFIED,
        write_only=True,
    )
    evidence_text = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, write_only=True
    )
    citation = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, write_only=True
    )
    writings = EntryWritingSerializer(
        source="entry_writings", many=True, read_only=True
    )
    senses = EntrySenseSerializer(many=True, read_only=True)
    created_by = UserLiteSerializer(read_only=True)

    class Meta(EntryCardSerializer.Meta):
        fields = EntryCardSerializer.Meta.fields + [
            "usage_dialect_id",
            "initial_writing",
            "writing_type",
            "evidence_text",
            "citation",
            "writings",
            "senses",
            "created_by",
            "visibility",
        ]
        read_only_fields = [
            "id",
            "status",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None:
            summary = str(attrs.get("summary") or "").strip()
            writing = str(attrs.get("initial_writing") or "").strip()
            if not summary and not writing:
                raise serializers.ValidationError("新词条至少需要大意或一个待考写法")
        return attrs

    def to_representation(self, instance):
        from .sense_evidence import add_sense_details

        data = super().to_representation(instance)
        add_sense_details(instance, data)
        return data

    def _create_evidence(
        self, entry, raw_summary, raw_writing, evidence_text, citation
    ):
        if not any((raw_summary, raw_writing, evidence_text, citation)):
            return None
        request = self.context["request"]
        evidence = EvidenceRecord.objects.create(
            source_type=EvidenceRecord.SourceType.USER_STATEMENT,
            original_text=evidence_text or raw_summary,
            original_writing=raw_writing,
            original_gloss=raw_summary,
            citation=citation,
            contributor=request.user,
        )
        EvidenceLink.objects.create(
            evidence=evidence,
            entry=entry,
            relation_type=EvidenceLink.RelationType.SUBMITTED,
            created_by=request.user,
        )
        return evidence

    def create(self, validated_data):
        raw_summary = str(validated_data.pop("summary", "") or "")
        raw_writing = str(validated_data.pop("initial_writing", "") or "")
        # A public submission cannot certify the etymology of a new form.
        validated_data.pop("writing_type", None)
        evidence_text = str(validated_data.pop("evidence_text", "") or "")
        citation = str(validated_data.pop("citation", "") or "")
        request = self.context["request"]
        with transaction.atomic():
            entry = Entry.objects.create(
                summary=raw_summary.strip(),
                created_by=request.user,
                **validated_data,
            )
            if raw_summary.strip():
                EntrySense.objects.create(
                    entry=entry,
                    gloss=raw_summary.strip(),
                    created_by=request.user,
                )
            if raw_writing.strip():
                writing = shared_form(raw_writing.strip())
                EntryWriting.objects.create(
                    entry=entry,
                    writing=writing,
                    relation_type=EntryWriting.RelationType.PRIMARY,
                    created_by=request.user,
                )
            self._create_evidence(
                entry, raw_summary, raw_writing, evidence_text, citation
            )
        return entry

    def update(self, instance, validated_data):
        if "visibility" in validated_data and hasattr(instance, "submission_media"):
            raise serializers.ValidationError(
                {"visibility": "投稿生成的词条随录音审核和撤回更新"}
            )
        raw_summary = validated_data.pop("summary", None)
        raw_writing = str(validated_data.pop("initial_writing", "") or "")
        # A public submission cannot certify the etymology of a new form.
        validated_data.pop("writing_type", None)
        evidence_text = str(validated_data.pop("evidence_text", "") or "")
        citation = str(validated_data.pop("citation", "") or "")
        if raw_summary is not None:
            validated_data["summary"] = str(raw_summary).strip()
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if (
                raw_writing.strip()
                and not instance.entry_writings.filter(
                    is_current=True, writing__text=raw_writing.strip()
                ).exists()
            ):
                writing = shared_form(raw_writing.strip())
                relation = (
                    EntryWriting.RelationType.ALTERNATE
                    if instance.entry_writings.filter(
                        is_current=True,
                        relation_type=EntryWriting.RelationType.PRIMARY,
                    ).exists()
                    else EntryWriting.RelationType.PRIMARY
                )
                EntryWriting.objects.create(
                    entry=instance,
                    writing=writing,
                    relation_type=relation,
                    created_by=self.context["request"].user,
                )
            self._create_evidence(
                instance,
                "" if raw_summary is None else str(raw_summary),
                raw_writing,
                evidence_text,
                citation,
            )
        return instance


class RecordingEntryLinkRefSerializer(serializers.ModelSerializer):
    publication_state = serializers.CharField(read_only=True)
    entry = EntryRefSerializer(read_only=True)

    class Meta:
        model = RecordingEntryLink
        fields = [
            "id",
            "entry",
            "sense_id",
            "role",
            "status",
            "is_current",
            "publication_state",
            "created_at",
        ]
        read_only_fields = fields


def speaker_declaration(data):
    source = data.get("speaker_consent_source")
    if source not in Recording.SpeakerConsent.values:
        raise serializers.ValidationError(
            {"speaker_consent_source": "请选择发声人及其同意方式"}
        )
    label = data.get("speaker_label", "")
    if not isinstance(label, str) or len(label.strip()) > 40:
        raise serializers.ValidationError(
            {"speaker_label": "发声人称呼或关系限 40 字以内"}
        )
    if source == Recording.SpeakerConsent.SELF and label.strip():
        raise serializers.ValidationError({"speaker_label": "本人发声无需填写他人称呼"})
    return {"speaker_consent_source": source, "speaker_label": label.strip()}


def validate_recording_reading_type(value, recording_type):
    if value not in Recording.ReadingType.values:
        raise serializers.ValidationError({"reading_type": "请选择有效的文白读标注"})
    if (
        value != Recording.ReadingType.UNKNOWN
        and recording_type != Recording.RecordingType.WORD
    ):
        raise serializers.ValidationError(
            {"reading_type": "文白读适用于单字或词语录音"}
        )
    return value


class RecordingCardListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        instances = list(data.all() if hasattr(data, "all") else data)
        self.child.card_sources = {
            obj.pk: self.child.card_source(obj) for obj in instances
        }
        variants = {
            row.pk: row
            for row in self.child.card_sources.values()
            if isinstance(row, PronunciationVariant)
        }
        self.child.card_marks = (
            reading_register_annotations(variants.values()) if variants else {}
        )
        return super().to_representation(instances)


class RecordingSerializer(ProtectedScopeUpdateMixin, serializers.ModelSerializer):
    publication_state = serializers.CharField(read_only=True)
    recorded_place_id = serializers.PrimaryKeyRelatedField(
        queryset=AdministrativePlace.objects.filter(
            is_active=True,
            coverage__isnull=False,
            level__in=AdministrativePlace.Level.values,
        ),
        required=False,
        allow_null=True,
        source="recorded_place",
        write_only=True,
    )
    recorded_place = serializers.SerializerMethodField()
    has_recorded_place = serializers.SerializerMethodField()
    private_location = ObservationInput(required=False, write_only=True)
    publication_consent = serializers.ChoiceField(
        choices=["public-display-v1"], write_only=True, required=False
    )
    media_id = serializers.UUIDField(read_only=True, allow_null=True)
    scope_field = "usage_dialect"
    scope_target_type = "recording"
    usage_dialect = DialectRefSerializer(read_only=True)
    usage_dialect_id = serializers.PrimaryKeyRelatedField(
        source="usage_dialect", queryset=Dialect.objects.all(), write_only=True
    )
    recorder = UserLiteSerializer(read_only=True)
    entry_links = RecordingEntryLinkRefSerializer(many=True, read_only=True)
    pronunciation = serializers.SerializerMethodField()
    evidence_count = serializers.IntegerField(read_only=True, default=0)
    primary_entry_id = serializers.PrimaryKeyRelatedField(
        source="primary_entry",
        queryset=Entry.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )
    primary_sense_id = serializers.PrimaryKeyRelatedField(
        source="primary_sense",
        queryset=EntrySense.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )
    original_writing = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, write_only=True
    )
    original_pronunciation = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, write_only=True
    )
    citation = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False, write_only=True
    )
    original_gloss = serializers.CharField(trim_whitespace=False)
    reading_type = serializers.ChoiceField(
        choices=Recording.ReadingType.choices, required=False
    )
    reading_type_label = serializers.CharField(read_only=True)

    class Meta:
        list_serializer_class = RecordingCardListSerializer
        model = Recording
        fields = [
            "id",
            "publication_state",
            "audio_url",
            "media_id",
            "recorded_place",
            "has_recorded_place",
            "recorded_place_id",
            "private_location",
            "publication_consent",
            "speaker_role",
            "speaker_consent_source",
            "speaker_label",
            "usage_dialect",
            "usage_dialect_id",
            "recorder",
            "recording_type",
            "reading_type",
            "reading_type_label",
            "original_gloss",
            "duration_ms",
            "rights_statement",
            "status",
            "visibility",
            "entry_links",
            "pronunciation",
            "evidence_count",
            "primary_entry_id",
            "primary_sense_id",
            "original_writing",
            "original_pronunciation",
            "citation",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "speaker_consent_source": {"write_only": True},
            "speaker_label": {"write_only": True},
        }
        read_only_fields = [
            "id",
            "recorder",
            "visibility",
            "status",
            "evidence_count",
            "created_at",
            "updated_at",
        ]

    def get_has_recorded_place(self, obj):
        scope = getattr(self.context.get("request"), "station_scope_ids", None)
        place = obj.recorded_place
        return bool(
            place
            and place.is_active
            and place.level in AdministrativePlace.Level.values
            and place.coverage_id
            and (scope is None or place.coverage_id in scope)
        )

    def get_recorded_place(self, obj):
        # Deliberate, single-record lookup (or the submitter's own creation receipt).
        request = self.context.get("request")
        view = (getattr(request, "parser_context", None) or {}).get("view")
        if getattr(view, "basename", None) != "recording":
            return None
        action = getattr(view, "action", None)
        if (
            action == "retrieve"
            and request.query_params.get("include_place") == "true"
            or action == "create"
            and request.user.pk
            and request.user.pk == obj.recorder_id
        ) and self.get_has_recorded_place(obj):
            return PlaceSerializer(obj.recorded_place).data
        return None

    @staticmethod
    def card_source(obj):
        """Prefer the clip's own transcription. Otherwise require exactly one public reading."""
        if (
            obj.recording_type != Recording.RecordingType.WORD
            or not obj.visibility
            or obj.status != Recording.Status.PUBLISHED
            or (not obj.media_id and obj.audio_url.strip() in ("", "null"))
        ):
            return None
        links = [
            link
            for link in getattr(obj, "_prefetched_objects_cache", {}).get(
                "entry_links", ()
            )
            if getattr(link, "public_clip", False)
            and link.is_current
            and link.role == RecordingEntryLink.Role.PRIMARY
            and link.status == RecordingEntryLink.Status.ACCEPTED
        ]
        if len(links) != 1:
            return None
        link = links[0]
        if link.sense_id and (
            link.sense.entry_id != link.entry_id
            or link.sense.status != EntrySense.Status.REVIEWED
        ):
            return None
        from .legacy_recordings import recording_pronunciation

        original = recording_pronunciation(obj, link)
        if original:
            return original

        kind = obj.reading_type
        specific = kind in (
            Recording.ReadingType.LITERARY,
            Recording.ReadingType.COLLOQUIAL,
        )
        matches = [
            row
            for row in getattr(link.entry, "card_readings", ())
            if row.dialect_id == obj.usage_dialect_id
            and (not specific or row.reading_type == kind)
        ]
        if (
            len(matches) != 1
            or matches[0].status != PronunciationVariant.Status.REVIEWED
        ):
            return None
        return matches[0]

    def get_pronunciation(self, obj):
        sources = getattr(self, "card_sources", None)
        row = sources.get(obj.pk) if sources is not None else self.card_source(obj)
        if not isinstance(row, PronunciationVariant):
            return row
        pinyin = (
            row.plan_romanization
            if row.plan_version
            else (row.surface_romanization or row.base_romanization)
        )
        contour = has_shared_contour(row)
        if not (pinyin or row.ipa or contour):
            return None
        result = {"pinyin": pinyin, "ipa": row.ipa, "source": "entry"}
        annotations = getattr(self, "card_marks", None)
        if annotations is None:
            annotations = reading_register_annotations([row])
        annotation = annotations.get(row.pk)
        if annotation:
            result["register_annotation"] = {
                "writing": annotation["writing"],
                "units": annotation["units"],
            }
        elif row.reading_type in ("literary", "colloquial"):
            result["reading_type"] = row.reading_type
        if row.plan_version:
            result.update(
                status=row.status,
                plan_version=row.plan_version,
                plan_romanization=row.plan_romanization,
            )
        if contour:
            result.update(
                shared_contour=True, surface_romanization=row.surface_romanization
            )
        return result

    def validate(self, attrs):
        attrs = super().validate(attrs)
        recording_type = attrs.get(
            "recording_type",
            getattr(self.instance, "recording_type", Recording.RecordingType.WORD),
        )
        if "reading_type" in attrs:
            validate_recording_reading_type(attrs["reading_type"], recording_type)
        elif (
            self.instance
            and "recording_type" in attrs
            and recording_type != Recording.RecordingType.WORD
        ):
            attrs["reading_type"] = Recording.ReadingType.UNKNOWN
        if self.instance and ("private_location" in attrs or "recorded_place" in attrs):
            raise serializers.ValidationError(
                {"recorded_place_id": "采录地点只能由本人在投稿时确认。"}
            )
        place = attrs.get("recorded_place")
        scope = getattr(self.context.get("request"), "station_scope_ids", None)
        if place and scope is not None and place.coverage_id not in scope:
            raise serializers.ValidationError(
                {"recorded_place_id": "请选择本站开放的行政地点。"}
            )
        resolve_local_observation(attrs.get("private_location"), place, scope)
        if not self.instance and not attrs.get("publication_consent"):
            raise serializers.ValidationError(
                {"publication_consent": "请确认同意审核通过后公开展示"}
            )
        if self.instance is None:
            attrs.update(speaker_declaration(attrs))
        elif {
            "speaker_consent_source",
            "speaker_label",
            "publication_consent",
        }.intersection(attrs):
            raise serializers.ValidationError(
                {"speaker_consent_source": "请在退回后重投时确认发声人授权"}
            )
        gloss = attrs.get("original_gloss")
        if gloss is not None and not str(gloss).strip():
            raise serializers.ValidationError(
                {"original_gloss": "请用自己的话简单说明这段录音的意思"}
            )
        entry = attrs.get("primary_entry")
        sense = attrs.get("primary_sense")
        request = self.context.get("request")
        if (
            entry
            and not entry.visibility
            and request
            and not can_curate_entry(request.user, entry)
        ):
            raise serializers.ValidationError(
                {"primary_entry_id": "不能把录音关联到不可见词条"}
            )
        if sense and (not entry or sense.entry_id != entry.id):
            raise serializers.ValidationError(
                {"primary_sense_id": "义项必须属于所选主词条"}
            )
        return attrs

    def create(self, validated_data):
        private_location = validated_data.pop("private_location", None)
        entry = validated_data.pop("primary_entry", None)
        sense = validated_data.pop("primary_sense", None)
        raw_writing = str(validated_data.pop("original_writing", "") or "")
        raw_pronunciation = str(validated_data.pop("original_pronunciation", "") or "")
        citation = str(validated_data.pop("citation", "") or "")
        raw_gloss = str(validated_data.pop("original_gloss") or "")
        request = self.context["request"]
        dialect = validated_data["usage_dialect"]
        with transaction.atomic():
            asset = submission_asset(validated_data["audio_url"], request.user)
            if entry is None:
                entry = Entry.objects.create(
                    visibility=False,
                    summary=raw_gloss.strip(),
                    usage_dialect=dialect,
                    created_by=request.user,
                )
                asset.generated_entry = entry
                asset.save(update_fields=["generated_entry"])
                sense = EntrySense.objects.create(
                    entry=entry,
                    gloss=raw_gloss.strip(),
                    created_by=request.user,
                )
                if raw_writing.strip():
                    writing = shared_form(raw_writing.strip())
                    EntryWriting.objects.create(
                        entry=entry,
                        writing=writing,
                        relation_type=EntryWriting.RelationType.PRIMARY,
                        created_by=request.user,
                    )
            validated_data["visibility"] = False
            validated_data["duration_ms"] = asset.duration_ms
            recording = Recording.objects.create(
                original_gloss=raw_gloss.strip(),
                media=asset,
                recorder=request.user,
                **validated_data,
            )
            store_observation(recording, private_location)
            link = RecordingEntryLink.objects.create(
                recording=recording,
                entry=entry,
                sense=sense,
                role=RecordingEntryLink.Role.PRIMARY,
                status=RecordingEntryLink.Status.ACCEPTED,
                created_by=request.user,
                review_reason="录制者初始著录",
            )
            evidence = EvidenceRecord.objects.create(
                source_type=EvidenceRecord.SourceType.USER_STATEMENT,
                original_text=raw_gloss,
                original_writing=raw_writing,
                original_gloss=raw_gloss,
                original_pronunciation=raw_pronunciation,
                citation=citation,
                source_metadata=(
                    {Recording.READING_TYPE_KEY: recording.reading_type}
                    if "reading_type" in validated_data
                    else {}
                ),
                contributor=request.user,
            )
            for target in (
                {"recording": recording},
                {"recording_entry_link": link},
            ):
                EvidenceLink.objects.create(
                    evidence=evidence,
                    relation_type=EvidenceLink.RelationType.SUBMITTED,
                    created_by=request.user,
                    **target,
                )
        return recording

    def update(self, instance, validated_data):
        validated_data.pop("primary_entry", None)
        validated_data.pop("primary_sense", None)
        raw_writing = str(validated_data.pop("original_writing", "") or "")
        raw_pronunciation = str(validated_data.pop("original_pronunciation", "") or "")
        citation = str(validated_data.pop("citation", "") or "")
        raw_gloss = validated_data.get("original_gloss")
        if raw_gloss is not None:
            validated_data["original_gloss"] = str(raw_gloss).strip()
        with transaction.atomic():
            if "reading_type" in validated_data:
                instance = Recording.objects.select_for_update().get(pk=instance.pk)
                validate_recording_reading_type(
                    validated_data["reading_type"],
                    validated_data.get("recording_type", instance.recording_type),
                )
            instance = super().update(instance, validated_data)
            if any(
                (
                    raw_gloss is not None,
                    raw_writing,
                    raw_pronunciation,
                    citation,
                    "reading_type" in validated_data,
                )
            ):
                evidence = EvidenceRecord.objects.create(
                    source_type=EvidenceRecord.SourceType.USER_STATEMENT,
                    original_text="" if raw_gloss is None else str(raw_gloss),
                    original_writing=raw_writing,
                    original_gloss="" if raw_gloss is None else str(raw_gloss),
                    original_pronunciation=raw_pronunciation,
                    citation=citation,
                    source_metadata=(
                        {Recording.READING_TYPE_KEY: instance.reading_type}
                        if "reading_type" in validated_data
                        else {}
                    ),
                    contributor=self.context["request"].user,
                )
                EvidenceLink.objects.create(
                    evidence=evidence,
                    recording=instance,
                    relation_type=EvidenceLink.RelationType.SUBMITTED,
                    created_by=self.context["request"].user,
                )
        return instance


class RecordingEntryLinkSerializer(serializers.ModelSerializer):
    recording_id = serializers.PrimaryKeyRelatedField(
        source="recording", queryset=Recording.objects.all(), write_only=True
    )
    entry = EntryRefSerializer(read_only=True)
    entry_id = serializers.PrimaryKeyRelatedField(
        source="entry", queryset=Entry.objects.all(), write_only=True
    )
    sense_id = serializers.PrimaryKeyRelatedField(
        source="sense",
        queryset=EntrySense.objects.all(),
        required=False,
        allow_null=True,
    )
    created_by = UserLiteSerializer(read_only=True)
    reviewed_by = UserLiteSerializer(read_only=True)

    class Meta:
        model = RecordingEntryLink
        fields = [
            "id",
            "recording_id",
            "entry",
            "entry_id",
            "sense_id",
            "role",
            "status",
            "is_current",
            "supersedes_id",
            "created_by",
            "reviewed_by",
            "reviewed_at",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "is_current",
            "supersedes_id",
            "created_by",
            "reviewed_by",
            "reviewed_at",
            "created_at",
        ]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        entry = attrs.get("entry", getattr(self.instance, "entry", None))
        sense = attrs.get("sense", getattr(self.instance, "sense", None))
        recording = attrs.get("recording", getattr(self.instance, "recording", None))
        role = attrs.get("role", getattr(self.instance, "role", None))
        request = self.context.get("request")
        if (
            request
            and recording
            and not (
                recording.visibility or can_curate_recording(request.user, recording)
            )
        ):
            raise serializers.ValidationError({"recording_id": "不能修改不可见录音"})
        if (
            request
            and entry
            and not (entry.visibility or can_curate_entry(request.user, entry))
        ):
            raise serializers.ValidationError({"entry_id": "不能关联不可见词条"})
        if sense and sense.entry_id != entry.id:
            raise serializers.ValidationError({"sense_id": "义项必须属于所关联的词条"})
        if (
            self.instance is None
            and role == RecordingEntryLink.Role.PRIMARY
            and RecordingEntryLink.objects.filter(
                recording=recording,
                role=RecordingEntryLink.Role.PRIMARY,
                status=RecordingEntryLink.Status.ACCEPTED,
                is_current=True,
            ).exists()
        ):
            raise serializers.ValidationError(
                {"role": "该录音已有主词条；请使用 competing 提出竞争解释"}
            )
        return attrs

    def create(self, validated_data):
        request = self.context["request"]
        recording = validated_data["recording"]
        accepted = recording.recorder_id == request.user.id
        return RecordingEntryLink.objects.create(
            created_by=request.user,
            status=(
                RecordingEntryLink.Status.ACCEPTED
                if accepted
                else RecordingEntryLink.Status.SUGGESTED
            ),
            review_reason="录制者补充关联" if accepted else "待整理员确认",
            **validated_data,
        )


class UsageAttestationSerializer(serializers.ModelSerializer):
    entry = EntryRefSerializer(read_only=True)
    entry_id = serializers.PrimaryKeyRelatedField(
        source="entry", queryset=Entry.objects.all(), write_only=True
    )
    dialect = DialectRefSerializer(read_only=True)
    dialect_id = serializers.PrimaryKeyRelatedField(
        source="dialect", queryset=Dialect.objects.all(), write_only=True
    )
    attester = UserLiteSerializer(read_only=True)

    class Meta:
        model = UsageAttestation
        fields = [
            "id",
            "entry",
            "entry_id",
            "dialect",
            "dialect_id",
            "attester",
            "active",
            "note",
            "attested_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "attester",
            "active",
            "attested_at",
            "updated_at",
        ]

    def create(self, validated_data):
        request = self.context["request"]
        existing = UsageAttestation.objects.filter(
            attester=request.user,
            entry=validated_data["entry"],
            dialect=validated_data["dialect"],
        ).first()
        if existing:
            existing.active = True
            existing.note = validated_data.get("note", existing.note)
            existing.save(update_fields=["active", "note", "updated_at"])
            return existing
        return UsageAttestation.objects.create(attester=request.user, **validated_data)


class EvidenceRecordSerializer(serializers.ModelSerializer):
    contributor = UserLiteSerializer(read_only=True)
    source_metadata = serializers.SerializerMethodField()

    class Meta:
        model = EvidenceRecord
        fields = [
            "id",
            "source_type",
            "original_text",
            "original_writing",
            "original_gloss",
            "original_pronunciation",
            "citation",
            "source_metadata",
            "contributor",
            "created_at",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        from lexicon.sources import public_evidence_citation

        data["citation"] = public_evidence_citation(instance)
        from lexicon.credits import ANONYMOUS, public_note

        if data["citation"] == ANONYMOUS:
            data["source_metadata"] = {}
            data["contributor"] = None
        for field in (
            "original_text",
            "original_writing",
            "original_gloss",
            "original_pronunciation",
        ):
            data[field] = public_note(data.get(field))
        return data

    def get_source_metadata(self, obj):
        request = self.context.get("request")
        user = request.user if request else None
        if (
            user
            and user.is_authenticated
            and (
                user.is_superuser
                or obj.contributor_id == user.id
                or is_lexical_curator(user)
            )
        ):
            metadata = obj.source_metadata
            if isinstance(metadata, dict) and REGISTER_KEY in metadata:
                return {
                    key: value for key, value in metadata.items() if key != REGISTER_KEY
                }
            return metadata
        return {}


class LegacyReviewCandidateSerializer(serializers.ModelSerializer):
    primary_entry = EntryRefSerializer(read_only=True)
    entries = EntryRefSerializer(many=True, read_only=True)

    class Meta:
        model = LegacyReviewCandidate
        fields = [
            "id",
            "source_system",
            "candidate_key",
            "candidate_type",
            "primary_entry",
            "entries",
            "source_ids",
            "payload",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CuratorGrantSerializer(serializers.ModelSerializer):
    user = UserLiteSerializer(read_only=True)
    dialect = DialectRefSerializer(read_only=True)
    granted_by = UserLiteSerializer(read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = CuratorGrant
        fields = [
            "id",
            "user",
            "role",
            "dialect",
            "valid_from",
            "valid_until",
            "granted_by",
            "reason",
            "revoked_at",
            "revocation_reason",
            "is_active",
        ]
        read_only_fields = fields


class CuratorApplicationSerializer(serializers.ModelSerializer):
    applicant = UserLiteSerializer(read_only=True)
    dialect = DialectRefSerializer(read_only=True)
    dialect_id = serializers.PrimaryKeyRelatedField(
        source="dialect",
        queryset=Dialect.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
    )
    reviewed_by = UserLiteSerializer(read_only=True)

    class Meta:
        model = CuratorApplication
        fields = [
            "id",
            "applicant",
            "role",
            "dialect",
            "dialect_id",
            "statement",
            "experience",
            "status",
            "reviewed_by",
            "review_reason",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "applicant",
            "status",
            "reviewed_by",
            "review_reason",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        role = attrs.get("role")
        dialect = attrs.get("dialect")
        statement = str(attrs.get("statement") or "").strip()
        if len(statement) < 20:
            raise serializers.ValidationError(
                {"statement": "请至少用 20 个字说明熟悉的方言、写法或资料"}
            )
        if role == CuratorGrant.Role.REGIONAL and dialect is None:
            raise serializers.ValidationError(
                {"dialect_id": "地区整理员必须选择申请范围"}
            )
        if role == CuratorGrant.Role.LEXICAL and dialect is not None:
            raise serializers.ValidationError(
                {"dialect_id": "词条整理员不选择地区范围"}
            )
        request = self.context.get("request")
        if (
            request
            and CuratorApplication.objects.filter(
                applicant=request.user,
                role=role,
                dialect=dialect,
                status=CuratorApplication.Status.PENDING,
            ).exists()
        ):
            raise serializers.ValidationError("你已有相同范围的待审申请")
        attrs["statement"] = statement
        attrs["experience"] = str(attrs.get("experience") or "").strip()
        return attrs

    def create(self, validated_data):
        return CuratorApplication.objects.create(
            applicant=self.context["request"].user,
            **validated_data,
        )


class CuratorApplicationReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=[CuratorApplication.Status.APPROVED, CuratorApplication.Status.REJECTED]
    )
    reason = serializers.CharField(min_length=4, max_length=1000)
    valid_days = serializers.IntegerField(min_value=1, max_value=730, default=365)


class CurationActionRequestSerializer(serializers.Serializer):
    action_type = serializers.ChoiceField(choices=CurationAction.ActionType.choices)
    target_type = serializers.ChoiceField(choices=CurationAction.TargetType.choices)
    target_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=4, max_length=2000)
    evidence_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, default=list
    )
    changes = serializers.JSONField(required=False, default=dict)

    def validate_changes(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("更改内容必须是对象")
        return value


class CurationActionSerializer(serializers.ModelSerializer):
    actor = UserLiteSerializer(read_only=True)
    grant = CuratorGrantSerializer(read_only=True)
    evidence_ids = serializers.PrimaryKeyRelatedField(
        source="evidence", many=True, read_only=True
    )

    class Meta:
        model = CurationAction
        fields = [
            "id",
            "actor",
            "grant",
            "action_type",
            "target_type",
            "target_id",
            "target_label",
            "before_snapshot",
            "after_snapshot",
            "authority_snapshot",
            "reason",
            "evidence_ids",
            "created_at",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.authority_snapshot:
            data["authority_snapshot"] = {
                "status": "unavailable",
                "reason": "legacy_record",
            }
        request = self.context.get("request")
        user = request.user if request else None
        if user and not user.is_superuser and instance.actor_id != user.id:
            # Authorized peers need attribution and the historical authority, not profiles
            # or the grant's current administrative reason/revocation notes.
            data["actor"] = {"id": instance.actor_id}
            data["grant"] = None
            visible_evidence = self.context.get("visible_evidence")
            data["evidence_ids"] = (
                list(
                    visible_evidence.filter(pk__in=data["evidence_ids"]).values_list(
                        "pk", flat=True
                    )
                )
                if visible_evidence is not None
                else []
            )
        return data
