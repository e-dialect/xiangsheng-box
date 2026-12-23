from sys import float_info

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class DictionaryEdition(models.Model):
    source = models.SlugField(max_length=48)
    title = models.CharField(max_length=180)
    edition = models.CharField(max_length=80)
    checksum = models.CharField(max_length=64)
    scope = models.ForeignKey("guantou.Dialect", on_delete=models.PROTECT)
    public = models.BooleanField(default=False)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["source", "edition"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "edition"], name="lexicon_unique_source_edition"
            )
        ]

    def __str__(self):
        return f"{self.title} · {self.edition}"


class SourceRecord(models.Model):
    """A source-native address and private snapshot within one fixed edition."""

    class Kind(models.TextChoices):
        ENTRY = "entry", "词条"
        READING = "reading", "单字读音"

    edition = models.ForeignKey(
        DictionaryEdition, on_delete=models.PROTECT, related_name="records"
    )
    source_key = models.CharField(max_length=120)
    locator = models.CharField(max_length=160)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    headword = models.CharField(max_length=160)
    raw = models.JSONField()
    notes = models.TextField(blank=True)
    entry = models.ForeignKey(
        "guantou.Entry", on_delete=models.PROTECT, related_name="dictionary_records"
    )
    evidence = models.OneToOneField("guantou.EvidenceRecord", on_delete=models.PROTECT)
    owns_entry = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["edition", "source_key"], name="lexicon_unique_source_record"
            )
        ]
        indexes = [models.Index(fields=["edition", "headword"])]

    def __str__(self):
        return f"{self.headword} · {self.locator}"


class ExampleText(models.Model):
    """Shared literal content. A matching text never grants access or merges meanings."""

    class Kind(models.TextChoices):
        CHARACTER = "character", "例字"
        READING = "reading_example", "字例"
        WORD = "word", "例词"
        SENTENCE = "sentence", "例句"
        USAGE = "usage", "用例"

    key = models.CharField(max_length=64, primary_key=True, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    headword = models.CharField(max_length=160)
    text = models.TextField()
    translation = models.TextField(blank=True)
    note = models.TextField(blank=True)
    # Unicode code point pairs internally. The API converts to UTF-16 offsets.
    ranges = models.JSONField(default=list, blank=True)


class SourceExample(models.Model):
    """One printed occurrence, including unaligned material for later review."""

    record = models.ForeignKey(
        SourceRecord, on_delete=models.CASCADE, related_name="source_examples"
    )
    source_sense_number = models.PositiveSmallIntegerField()
    position = models.PositiveIntegerField()
    sense = models.ForeignKey(
        "guantou.EntrySense",
        null=True,
        on_delete=models.SET_NULL,
        related_name="source_examples",
    )
    example = models.ForeignKey(
        ExampleText, on_delete=models.PROTECT, related_name="occurrences"
    )
    fragment = models.TextField()
    parser_version = models.PositiveSmallIntegerField()
    input_digest = models.CharField(max_length=64)
    review_flags = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["record", "source_sense_number", "position"],
                name="lexicon_source_example_slot",
            ),
            models.CheckConstraint(
                condition=Q(source_sense_number__gt=0),
                name="lexicon_example_number_positive",
            ),
        ]


class ReadingExample(models.Model):
    """An example in a character reading, not an attested whole-word sound."""

    record = models.ForeignKey(
        SourceRecord, on_delete=models.CASCADE, related_name="reading_examples"
    )
    writing = models.CharField(max_length=4, db_index=True)
    fragment = models.CharField(max_length=4)
    position = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["record", "position"], name="lexicon_reading_example_position"
            )
        ]


class LiteraryRevision(models.Model):
    """Editorial analysis tied to one immutable source row, not a new pronunciation."""

    record = models.OneToOneField(
        SourceRecord,
        on_delete=models.CASCADE,
        related_name="literary_revision",
        verbose_name="原书记录",
    )
    checksum = models.CharField("修订稿校验值", max_length=64)
    corrected_form = models.CharField("修订正字", max_length=1, db_index=True)
    corrected = models.BooleanField("正字有调整", default=False)
    questionable = models.BooleanField("读音或音义待核", default=False)
    flags = models.JSONField("校勘分类", default=list, blank=True)
    suggestion = models.TextField("校勘建议", blank=True)
    inferred = models.CharField("理论推导音（仅供校勘）", max_length=100, blank=True)
    gloss = models.TextField("修订稿字例与释义", blank=True)
    rhyme = models.TextField("广韵音韵地位", blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "字音校勘"

    def __str__(self):
        return f"{self.record.headword} · {self.corrected_form}"


class BookDisplay(models.Model):
    """A public byline policy, independent of publication and immutable editions."""

    scope = models.ForeignKey(
        "guantou.Dialect", on_delete=models.PROTECT, verbose_name="适用地区"
    )
    source = models.SlugField(max_length=48, verbose_name="书目")
    anonymous = models.BooleanField(
        default=False,
        verbose_name="前台匿名",
        help_text="勾选后，所有版次统一显示“网友根据资料整理”，隐藏书名、页码和版次。后台原书、作者、校订和引用记录保留。此开关不改变资料的公开状态。",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="最后调整时间")

    class Meta:
        verbose_name = verbose_name_plural = "辞书前台署名"
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "source"], name="lexicon_book_byline_per_scope"
            )
        ]

    def __str__(self):
        from .sources import SOURCES

        return SOURCES.get(self.source, self.source)


class LegacyBookCredit(models.Model):
    """An additional historical byline. It never replaces the edited text."""

    class Match(models.TextChoices):
        EXACT = "exact", "原表一致"
        REVISED = "revised", "旧站校订"
        UNPAIRED = "unpaired", "有署名，原表待核"

    record = models.OneToOneField(
        SourceRecord,
        related_name="book_credit",
        on_delete=models.PROTECT,
        verbose_name="旧站版本",
    )
    proof = models.ForeignKey(
        "guantou.EvidenceRecord", on_delete=models.PROTECT, verbose_name="原署名凭据"
    )
    original = models.ForeignKey(
        SourceRecord,
        related_name="legacy_credits",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name="对应原表",
    )
    match = models.CharField(
        choices=Match.choices, max_length=10, verbose_name="对勘结果"
    )

    class Meta:
        verbose_name = verbose_name_plural = "简明词汇旧站对勘"
        constraints = [
            models.CheckConstraint(
                condition=Q(match="unpaired", original__isnull=True)
                | Q(match__in=["exact", "revised"], original__isnull=False),
                name="lexicon_checked_book_pair",
            )
        ]

    def __str__(self):
        return f"{self.record.headword} · {self.get_match_display()}"


class SourceIssue(models.Model):
    record = models.ForeignKey(
        SourceRecord, on_delete=models.PROTECT, related_name="issues"
    )
    code = models.SlugField(max_length=48)
    excerpt = models.TextField()
    sense_number = models.PositiveSmallIntegerField(null=True, blank=True)
    detail = models.TextField(blank=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ["record_id", "id"]

    def __str__(self):
        return f"{self.record.headword} · {self.code}"


class ExpressionSource(models.Model):
    """Bind an editorial concept expression to a versioned source claim."""

    link = models.ForeignKey(
        "guantou.EntrySenseConcept",
        on_delete=models.CASCADE,
        related_name="lexicon_sources",
    )
    record = models.ForeignKey(
        SourceRecord, on_delete=models.PROTECT, related_name="concept_expressions"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["link", "record"], name="lexicon_unique_expression_source"
            )
        ]


class ConceptProfile(models.Model):
    concept = models.OneToOneField(
        "guantou.Concept", on_delete=models.CASCADE, related_name="lexicon_profile"
    )
    scope = models.ForeignKey("guantou.Dialect", on_delete=models.PROTECT)
    public = models.BooleanField(default=False)

    def __str__(self):
        return self.concept.label


class ConceptAlias(models.Model):
    concept = models.ForeignKey(
        "guantou.Concept", on_delete=models.CASCADE, related_name="lexicon_aliases"
    )
    label = models.CharField(max_length=160, db_index=True)
    public = models.BooleanField(default=False)

    class Meta:
        ordering = ["label", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["concept", "label"], name="lexicon_unique_concept_alias"
            )
        ]

    def __str__(self):
        return self.label


class Topic(models.Model):
    slug = models.SlugField(max_length=64, unique=True)
    title = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, related_name="children", null=True, blank=True
    )
    sort_order = models.IntegerField(default=0)
    concepts = models.ManyToManyField("guantou.Concept", related_name="lexicon_topics")
    public = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "title", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(parent=F("pk")), name="lexicon_topic_not_own_parent"
            )
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.parent_id is None:
            return
        if self.parent_id == self.pk:
            raise ValidationError({"parent": "栏目不能作为自己的上级。"})
        if self.parent.parent_id is not None or (self.pk and self.children.exists()):
            raise ValidationError(
                {"parent": "栏目只允许两级。已有子栏目的栏目应留在第一级。"}
            )


class SemanticNeighbor(models.Model):
    """Directional search suggestions, separate from attested concept edges."""

    class Reason(models.TextChoices):
        SIMILAR = "similar", "语义相近"
        CONTRAST = "contrast", "含义相对"
        FAMILY = "family", "同类概念"
        CATEGORY = "category", "类属相关"
        CONTEXT = "context", "用法相关"
        RELATED = "related", "语义关联"

    source = models.ForeignKey(
        "guantou.Concept", on_delete=models.CASCADE, related_name="lexicon_neighbors"
    )
    target = models.ForeignKey(
        "guantou.Concept",
        on_delete=models.CASCADE,
        related_name="lexicon_neighbor_sources",
    )
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, null=True, blank=True)
    reason = models.CharField(
        max_length=12, choices=Reason.choices, default=Reason.RELATED
    )
    score = models.FloatField()
    rank = models.PositiveIntegerField()
    batch = models.SlugField(max_length=100)
    public = models.BooleanField(default=False)

    class Meta:
        verbose_name = "语义检索邻居"
        verbose_name_plural = verbose_name
        constraints = [
            models.CheckConstraint(
                condition=~Q(source=F("target")), name="lexicon_distinct_neighbors"
            ),
            models.CheckConstraint(
                condition=Q(rank__gte=1), name="lexicon_neighbor_positive_rank"
            ),
            models.CheckConstraint(
                condition=Q(score__gte=-float_info.max, score__lte=float_info.max),
                name="lexicon_neighbor_finite_score",
            ),
            models.UniqueConstraint(
                fields=["source", "target", "batch"],
                name="lexicon_unique_neighbor_in_batch",
            ),
        ]
        indexes = [
            models.Index(
                fields=["source", "rank", "-score", "id"],
                condition=Q(public=True),
                name="lexicon_neighbor_public_rank",
            ),
            models.Index(
                fields=["batch", "public"], name="lexicon_neighbor_batch_public"
            ),
        ]

    def __str__(self):
        return f"{self.source_id} → {self.target_id} · {self.batch}"


class SemanticRelease(models.Model):
    batch = models.SlugField(max_length=100, unique=True)
    edition = models.CharField(max_length=80)
    method = models.TextField()
    manifest_checksum = models.CharField(max_length=64)
    catalog_checksum = models.CharField(max_length=64)
    summary = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.batch


class SemanticTopicPublication(models.Model):
    release = models.ForeignKey(
        SemanticRelease, on_delete=models.PROTECT, related_name="topic_publications"
    )
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT)
    previous_parent = models.ForeignKey(
        Topic, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    published_parent = models.ForeignKey(
        Topic, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    created = models.BooleanField(default=False)
    created_metadata = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["release", "topic"], name="lexicon_unique_release_topic"
            )
        ]


class SemanticTopicMembership(models.Model):
    publication = models.ForeignKey(
        SemanticTopicPublication, on_delete=models.PROTECT, related_name="memberships"
    )
    concept = models.ForeignKey("guantou.Concept", on_delete=models.PROTECT)
    # The auto-through row may later be removed by an editor. Keep the
    # identity of this specific insertion so a fresh manual row survives.
    membership_id = models.PositiveBigIntegerField(unique=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["publication", "concept"],
                name="lexicon_unique_release_membership",
            )
        ]


class AttestedLabelBatch(models.Model):
    scope = models.ForeignKey("guantou.Dialect", on_delete=models.PROTECT)
    edition = models.CharField(max_length=80)
    version = models.SlugField(max_length=40)
    summary = models.JSONField(default=dict)
    published_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "edition", "version"],
                name="lexicon_unique_attested_label_batch",
            )
        ]


class GraphBatch(models.Model):
    class State(models.TextChoices):
        ACTIVE = "active", "可用"
        WITHDRAWN = "withdrawn", "已撤回"

    key = models.SlugField(max_length=100, unique=True)
    manifest_checksum = models.CharField(max_length=64)
    manifest = models.JSONField(default=dict)
    state = models.CharField(max_length=16, choices=State.choices, default=State.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True
    )

    def __str__(self):
        return self.key


class Edge(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "待复核"
        PUBLISHED = "published", "已发布"
        WITHDRAWN = "withdrawn", "已撤回"

    class Origin(models.TextChoices):
        DICTIONARY = "dictionary", "辞书明示"
        EDITOR = "editor", "编辑复核"
        DUAL_MODEL = "dual_model", "大小双模型候选"
        MODEL_CONSENSUS = "model_consensus", "多模型共识候选"

    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING
    )
    origin = models.CharField(max_length=16, choices=Origin.choices)
    region = models.ForeignKey(
        "guantou.Dialect", on_delete=models.PROTECT, null=True, blank=True
    )
    evidence = models.ManyToManyField(SourceRecord, blank=True)
    note = models.TextField(blank=True)
    locked = models.BooleanField(default=False)
    batch = models.ForeignKey(
        GraphBatch, on_delete=models.PROTECT, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class SenseRelation(Edge):
    class Kind(models.TextChoices):
        SAME_MEANING = "same_meaning", "同义说法"
        REGIONAL = "regional", "地区说法"
        ALTERNATIVE = "alternative", "另说"
        SEE_ALSO = "see_also", "另见"

    source = models.ForeignKey(
        "guantou.EntrySense", on_delete=models.PROTECT, related_name="lexicon_outgoing"
    )
    target = models.ForeignKey(
        "guantou.EntrySense", on_delete=models.PROTECT, related_name="lexicon_incoming"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    excerpt = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(source=F("target")), name="lexicon_distinct_senses"
            ),
            models.UniqueConstraint(
                fields=["source", "target", "kind", "region"],
                condition=Q(region__isnull=False),
                name="lexicon_unique_scoped_sense_edge",
            ),
            models.UniqueConstraint(
                fields=["source", "target", "kind"],
                condition=Q(region__isnull=True),
                name="lexicon_unique_unscoped_sense_edge",
            ),
        ]

    def __str__(self):
        return f"{self.source_id} → {self.target_id} · {self.get_kind_display()}"


class ConceptRelation(Edge):
    class Kind(models.TextChoices):
        TOOL = "tool", "用具"
        MOTIF = "motif", "纹样或题字"
        INGREDIENT = "ingredient", "原料"
        CUSTOM = "custom", "相关习俗"
        NARROWER = "narrower", "下位概念"
        NEAR_SYNONYM = "near_synonym", "近义概念"
        RELATED = "related", "相关概念"

    source = models.ForeignKey(
        "guantou.Concept", on_delete=models.PROTECT, related_name="lexicon_outgoing"
    )
    target = models.ForeignKey(
        "guantou.Concept", on_delete=models.PROTECT, related_name="lexicon_incoming"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(source=F("target")), name="lexicon_distinct_concepts"
            ),
            models.UniqueConstraint(
                fields=["source", "target", "kind", "region"],
                condition=Q(region__isnull=False),
                name="lexicon_unique_scoped_concept_edge",
            ),
            models.UniqueConstraint(
                fields=["source", "target", "kind"],
                condition=Q(region__isnull=True),
                name="lexicon_unique_unscoped_concept_edge",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.origin in (self.Origin.DUAL_MODEL, self.Origin.MODEL_CONSENSUS)
            and not self.batch_id
        ):
            raise ValidationError({"batch": "模型候选必须关联决策批次"})

    def __str__(self):
        return f"{self.source_id} → {self.target_id} · {self.get_kind_display()}"


class GraphDecision(models.Model):
    class Result(models.TextChoices):
        PENDING = "pending", "待复核"
        ACCEPTED = "accepted", "已接纳"
        REJECTED = "rejected", "不接纳"
        CONFLICT = "conflict", "已有关系"

    batch = models.ForeignKey(
        GraphBatch, on_delete=models.PROTECT, related_name="decisions"
    )
    candidate_key = models.SlugField(max_length=100)
    proposed = models.JSONField()
    result = models.CharField(max_length=16, choices=Result.choices)
    relation = models.ForeignKey(
        ConceptRelation, null=True, blank=True, on_delete=models.PROTECT
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "candidate_key"], name="lexicon_unique_graph_decision"
            )
        ]

    def __str__(self):
        return f"{self.batch.key} · {self.candidate_key}"


class SourceSenseAnchor(models.Model):
    """Versioned citation for one source meaning, never a public concept by itself."""

    record = models.ForeignKey(
        SourceRecord,
        on_delete=models.PROTECT,
        related_name="sense_anchors",
        verbose_name="来源",
    )
    number = models.PositiveSmallIntegerField(verbose_name="原义项号")
    code = models.SlugField(max_length=48, editable=False, verbose_name="来源义项编号")
    gloss = models.TextField(blank=True, verbose_name="底本义项")
    cue = models.CharField(
        max_length=24, blank=True, db_index=True, verbose_name="候选检索词"
    )
    sense = models.ForeignKey(
        "guantou.EntrySense",
        null=True,
        on_delete=models.SET_NULL,
        related_name="source_anchors",
        verbose_name="对应库内义项",
    )
    reviewed_proof = models.ForeignKey(
        ExpressionSource,
        null=True,
        editable=False,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="经校对确认的依据",
    )

    class Meta:
        verbose_name = verbose_name_plural = "来源义项与概念校对"
        constraints = [
            models.UniqueConstraint(
                fields=("record", "number"), name="lexicon_one_anchor_per_sense"
            )
        ]
        ordering = ["record_id", "number"]

    def __str__(self):
        return f"{self.record.headword} · 义{self.number} · {self.code}"


class RegisterSuggestion(models.Model):
    """Private, versioned suggestion. Only a reviewed annotation can appear publicly."""

    class Status(models.TextChoices):
        PENDING = "pending", "待审核"
        ACCEPTED = "accepted", "已采纳"
        RETURNED = "returned", "不采纳"

    variant = models.ForeignKey(
        "guantou.PronunciationVariant", on_delete=models.PROTECT, verbose_name="读音"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="建议人",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="审核人",
    )
    writing = models.CharField("词形", max_length=160)
    reading = models.JSONField("当时读音")
    units = models.JSONField("逐字建议")
    reason = models.CharField("说明", max_length=400, blank=True)
    status = models.CharField(
        "状态",
        choices=Status.choices,
        default=Status.PENDING,
        max_length=12,
        db_index=True,
    )
    created_at = models.DateTimeField("建议时间", auto_now_add=True)
    reviewed_at = models.DateTimeField("处理时间", null=True, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "文白读建议"
        constraints = [
            models.UniqueConstraint(
                fields=("variant", "author"),
                condition=Q(status="pending"),
                name="register_one_pending_per_person",
            ),
        ]
