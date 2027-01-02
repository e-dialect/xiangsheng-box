"""Deterministic query slots. A place in a question is a filter, never a grant."""

from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata

from .models import AdministrativePlace, Dialect
from .search_profiles.registry import PROFILES, get_search_profile

HAN = r"[\u3400-\u9fff\U00020000-\U000323af]"
SOUND = r"[a-zA-Z\u00c0-\u02ff\u0300-\u036fⁿ][a-zA-Z\u00c0-\u036f0-9ⁿʔ? .'-]*"
PHONETIC_BOUNDARY = r"a-zA-Z\u00c0-\u036f0-9ⁿʔ"
MIMIC = re.compile(
    r"(?:读起来|听起来|听着|念起来|发音|读音|声音)(?:像|好象|好像|类似|近似|是|为|作)|谐音[是像]?|近音[是像]?|读作"
)
ENDING = {
    "ASK_HOW_TO_SAY": r"该?怎么[说讲叫]|叫什么|叫啥|怎么称呼|如何表达",
    "ASK_MEANING": r"是?(?:什么意思|啥意思)|指什么|是啥",
    "ASK_PRONUNCIATION": r"怎么[读念]|如何发音",
    "ASK_ORTHOGRAPHY": r"是什么字|怎么写|哪个字|是什么词",
    "ASK_REGION": r"哪里这样说|哪个镇这样说|哪里说",
}
SHELL = re.compile("|".join(f"(?P<{key}>{value})" for key, value in ENDING.items()))
FILLERS = re.compile("非常|特别|有点|那种|一种|用来|专门|形容|[很的地得了着过]")


@dataclass(frozen=True)
class ParsedQuery:
    intent: str = "GENERAL_LOOKUP"
    route: str = "ROUTE_EXACT"
    text_core: str = ""
    sound_core: str = ""
    mimic_mode: bool = False
    inferred_id: int | None = None
    extracted_dialect_ids: tuple = ()
    glued: bool = False

    @property
    def core(self):
        return self.text_core or self.sound_core

    @property
    def keywords(self):
        return FILLERS.sub("", self.text_core) or self.text_core


class QueryTriageRouter:
    def __init__(self, scope=None):
        nodes = {
            pk: (parent, code, name, refs or {})
            for pk, parent, code, name, refs in Dialect.objects.values_list(
                "id", "parent_id", "code", "name", "external_refs"
            )
        }
        self.paths = {}
        self.names = {}
        self.profiles = defaultdict(set)
        aliases = defaultdict(set)
        for pk, (parent, code, name, refs) in nodes.items():
            if scope is not None and pk not in scope:
                continue
            chain = [pk]
            while parent in nodes and parent not in chain:
                chain.append(parent)
                parent = nodes[parent][0]
            path = ".".join(nodes[i][1] for i in reversed(chain))
            self.paths[pk] = path
            self.names[pk] = name
            self.profiles[get_search_profile([path])].add(pk)
            display = refs.get("display") or {}
            tax = refs.get("taxonomy_v2") or {}
            for alias in (
                name,
                code,
                display.get("common_name") if isinstance(display, dict) else None,
                *(
                    tax.get(k)
                    for k in ("name_2char", "name_4char")
                    if isinstance(tax, dict)
                ),
            ):
                if isinstance(alias, str) and len(alias) >= 2:
                    aliases[alias].add(pk)
        self.ids = {path: pk for pk, path in self.paths.items()}
        for profile in PROFILES:
            for alias, path in profile.dialect_trigger_aliases().items():
                if path in self.ids:
                    aliases[alias].add(self.ids[path])
        for name, pk in AdministrativePlace.objects.filter(is_active=True).values_list(
            "name", "dialects"
        ):
            if pk in self.paths:
                aliases[name].add(pk)
                if len(name) > 2:
                    aliases[re.sub("[乡镇]$", "", name)].add(pk)
        self.aliases = aliases
        self.locations = (
            re.compile(
                r"(?:在|用)?("
                + "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
                + r")(?:方言|那边|话|腔|人)?(?:里|说的)?"
            )
            if aliases
            else None
        )

    def describe(self, pk):
        return {"id": pk, "name": self.names[pk]} if pk else None

    def parse(self, raw="", *, audio=False):
        if audio:
            return ParsedQuery(route="ROUTE_VOICE")
        # NFKC would turn the phonemic nasal marker into an ordinary n.
        term = "ⁿ".join(
            unicodedata.normalize("NFKC", x) for x in raw[:120].split("ⁿ")
        ).strip()[:120]
        term = term.rstrip("。!！,， ")
        if re.search(HAN, term):
            term = term.rstrip("?？")
        original = term
        term = (
            re.sub(r"^(?:请问下?|想问一下|大家知道|有人知道)[,， ]*", "", term) or term
        )
        # Straight apostrophes inside phonetic tokens separate syllables.
        # Match corresponding quote delimiters and only treat a straight
        # apostrophe as an outer quote at a token boundary.
        quote = re.search(
            r"""「([^」]+)」|“([^”]+)”|‘([^’]+)’|"([^"]+)"|《([^》]+)》"""
            rf"|(?<![{PHONETIC_BOUNDARY}])'(.+?)'(?![{PHONETIC_BOUNDARY}])",
            term,
        )
        mimic = MIMIC.search(term)
        shell = SHELL.search(term)
        intent = shell.lastgroup if shell else "GENERAL_LOOKUP"
        if term.startswith(("哪里把", "哪儿把")):
            intent = "ASK_REGION"
            term = term.split("叫")[-1]
        ids = ()
        inferred = None
        if self.locations and (
            shell or mimic or re.search(r"话里|方言|那边|人说的", term)
        ):
            loc = self.locations.search(term)
            if loc and not (quote and quote.start() < loc.start(1) < quote.end()):
                ids = tuple(sorted(self.aliases[loc[1]]))
                path = self.paths[ids[0]]
                while path:
                    if all(
                        self.paths[i] == path or self.paths[i].startswith(path + ".")
                        for i in ids
                    ):
                        inferred = self.ids.get(path)
                        break
                    path = path.rpartition(".")[0]
                term = term[: loc.start()] + term[loc.end() :]
        if shell:
            term = SHELL.sub("", term, count=1)
            term = (
                re.sub(r"(?:[呀啊呢吗]|这个音|的|用方言|方言)$", "", term.strip())
                or term
            )
        phonetic = bool(mimic or "这个音" in original)
        if mimic:
            term = MIMIC.split(term, 1)[-1]
            term = re.sub(r"的词$", "", term)
        if quote:
            term = next(group for group in quote.groups() if group is not None)
        term = term.strip(" ，,。:：") or original
        sound = " ".join(s.strip() for s in re.findall(SOUND, term))
        text = term
        glued = False
        route = "ROUTE_CONCEPT_BM25" if intent == "ASK_HOW_TO_SAY" else "ROUTE_EXACT"
        if sound:
            text = re.sub(SOUND, "", term).strip(" +/，,")
            text = re.sub(r"^意思[是像]|(?:读音|发音|话)$", "", text).strip()
            glued = bool(re.fullmatch(HAN + r"{1,3}" + SOUND, term))
            route = "ROUTE_MIXED" if text else "ROUTE_PHONETIC"
        elif phonetic:
            route = "ROUTE_HOMOPHONE_HAN"
        return ParsedQuery(intent, route, text, sound, phonetic, inferred, ids, glued)
