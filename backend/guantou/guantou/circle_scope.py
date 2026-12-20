"""Reader-facing circles are separate from point ownership and recording addresses."""

from django.db.models import Q

from .models import Dialect, DialectCircle, Recording
from .reading_scope import reading_subtree, reading_zone


class CircleDirectory:
    """Project the Puxian branch to its five editorial divisions, before pagination."""

    def __init__(self, station):
        self.station = station
        self.macros = {}
        self.branch = set()
        self.root_id = None
        self.areas = {}
        nodes = Dialect.objects.filter(
            parent__code="莆仙",
            parent__parent__code="闽",
            parent__parent__parent=None,
            external_refs__taxonomy_v2__level="macro",
        ).select_related("parent__parent")
        for node in nodes:
            if reading_zone(node):
                self.macros[node.pk] = node
        if not self.macros:
            return  # Other families and installations without V2 keep their own trees.
        root = next(iter(self.macros.values())).parent
        self.root_id = root.pk
        self.branch = set(root.descendant_ids())
        if station is not None:
            self.branch.intersection_update(station)

    def area(self, dialect):
        if dialect.pk not in self.areas:
            self.areas[dialect.pk] = reading_subtree(dialect, self.station)
        return self.areas[dialect.pk]

    def public(self, queryset, *, show_root):
        allowed = set(self.macros)
        if show_root:
            allowed.add(self.root_id)
        return queryset.exclude(dialect_id__in=self.branch - allowed)

    def for_selection(self, selection, subtree):
        # A finer listening preference already has a parent circle. Never send
        # an ambiguous former branch to the first macro in catalogue order.
        if not selection or selection not in self.branch:
            return None
        if selection == self.root_id:
            return list(self.macros) if subtree else [selection]
        if selection in self.macros:
            return [selection]
        parents = [
            key for key, node in self.macros.items() if selection in self.area(node)
        ]
        if len(parents) == 1:
            return parents
        return list(self.macros) if subtree else []

    def navigation(self, circle):
        if circle.dialect_id not in self.branch:
            return None
        ids = self.branch.intersection({self.root_id, *self.macros})
        rows = (
            DialectCircle.objects.filter(dialect_id__in=ids, is_active=True)
            .order_by("dialect__sort_order", "id")
            .values("id", "dialect_id", "dialect__name")
        )
        return {
            "root_id": next(
                (x["id"] for x in rows if x["dialect_id"] == self.root_id), None
            ),
            "divisions": [
                {"id": x["id"], "name": x["dialect__name"]}
                for x in rows
                if x["dialect_id"] in self.macros
            ],
        }


def recording_filter(dialect, ids):
    """Only imported broad city labels follow their historical default accent.

    This projection is for playback. It never changes an upload, a dialect ID,
    a location, a permission grant or the accent of a newly submitted recording.
    """
    query = Q(usage_dialect_id__in=ids)
    if not reading_zone(dialect):
        return query
    defaults = Dialect.objects.filter(
        pk__in=ids,
        parent__parent__code="莆仙",
        parent__parent__parent__code="闽",
        parent__parent__parent__parent=None,
    ).filter(Q(parent__code="莆田", code="城里") | Q(parent__code="仙游", code="城关"))
    parents = set(defaults.values_list("parent_id", flat=True)) - set(ids)
    if not parents:
        return query
    from .legacy_import import SOURCE_SYSTEM
    from .legacy_recordings import CLIP_TABLE, ledger

    return query | Q(
        usage_dialect_id__in=parents,
        metadata__legacy__system=SOURCE_SYSTEM,
        metadata__legacy__table=CLIP_TABLE,
        pk__in=ledger(CLIP_TABLE, Recording).values("target_id"),
    )
