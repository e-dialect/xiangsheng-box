from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from guantou.legacy_import import resolve_dialect

from .models import MaterialPack, MaterialRevision
from .public import public_material


def ancestor_materials(dialect, kind):
    ancestors = []
    node = dialect.parent
    while node and node.pk not in ancestors:
        ancestors.append(node.pk)
        node = node.parent
    published = {
        pack.dialect_id: pack.active_revision
        for pack in MaterialPack.objects.filter(
            dialect_id__in=ancestors,
            kind=kind,
            active_revision__available=True,
            active_revision__published_at__isnull=False,
        ).select_related("active_revision")
    }
    return (published[pk] for pk in ancestors if pk in published)


def parent_pinyin_for(dialect, scope):
    """Match the approved point, including its unambiguous pre-move code."""
    code = dialect.qualified_code
    for revision in ancestor_materials(dialect, MaterialPack.Kind.PINYIN):
        if scope is not None and revision.pack.dialect_id not in scope:
            continue
        coverage = revision.payload.get("also_for")
        if not isinstance(coverage, list):
            continue
        if code in coverage:
            return revision, code
        # An alias may have been reassigned or may also name a physical path.
        # Neither a common parent nor an identical point name implies coverage.
        for alias in coverage:
            if alias in dialect.aliases and resolve_dialect(alias) == dialect:
                return revision, alias
    return None


def parent_kinship_for(dialect, scope):
    for revision in ancestor_materials(dialect, MaterialPack.Kind.KINSHIP):
        if revision.payload.get("allow_as_reference") is True and (
            scope is None or revision.pack.dialect_id in scope
        ):
            return revision
    return None


@method_decorator(never_cache, name="dispatch")
class LocalToolPacks(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        code = request.query_params.get("dialect", "").strip()
        quiz_version = request.query_params.get("quiz_version", "").strip()
        if not code or len(code) > 512 or len(quiz_version) > 40:
            return Response({"detail": "请提供有效的方言限定码与资料版本"}, status=400)
        dialect = resolve_dialect(code)
        scope = getattr(request, "station_scope_ids", None)
        if dialect is None or (scope is not None and dialect.pk not in scope):
            return Response(
                {"dialect": None, "packs": {}, "quiz_unavailable": bool(quiz_version)}
            )

        packs = {}
        for pack in MaterialPack.objects.filter(
            dialect=dialect,
            active_revision__available=True,
            active_revision__published_at__isnull=False,
        ).select_related("active_revision"):
            revision = pack.active_revision
            if (
                pack.kind == MaterialPack.Kind.QUIZ
                and quiz_version != revision.version
                and quiz_version
            ):
                revision = MaterialRevision.objects.filter(
                    pack=pack,
                    version=quiz_version,
                    available=True,
                    published_at__isnull=False,
                ).first()
            if revision:
                packs[pack.kind] = public_material(revision, scope)
        if MaterialPack.Kind.PINYIN not in packs:
            shared = parent_pinyin_for(dialect, scope)
            if shared:
                guide, matched_code = shared
                packs[MaterialPack.Kind.PINYIN] = {
                    **public_material(guide, scope),
                    "reference_for": matched_code,
                }
        if MaterialPack.Kind.KINSHIP not in packs:
            reference = parent_kinship_for(dialect, scope)
            if reference:
                packs[MaterialPack.Kind.KINSHIP] = {
                    **public_material(reference, scope),
                    "reference_dialect": reference.pack.dialect.name,
                }
        return Response(
            {
                "dialect": {
                    "id": dialect.pk,
                    "qualified_code": dialect.qualified_code,
                    "name": dialect.name,
                },
                "packs": packs,
                "quiz_unavailable": bool(
                    quiz_version and MaterialPack.Kind.QUIZ not in packs
                ),
            }
        )
