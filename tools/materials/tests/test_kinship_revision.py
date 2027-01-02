"""Minimal structural fixtures. No site records or historical dictionaries."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from functools import partial

from tools.materials.puxian.kinship_revision import POLICIES
from tools.materials.common.kinship_revision import (
    GRAND,
    OLDER,
    SISTER,
    SPOUSE,
    YOUNGER,
    prepare,
    revise,
)

revise_pxm = partial(revise, policies=POLICIES)
prepare_pxm = partial(prepare, policies=POLICIES)


def fixture():
    nodes = []

    def add(role, sex="female", terms=(), **links):
        nodes.append(
            dict(id=role, label=role, sex=sex, relations=links, terms=list(terms))
        )

    add("self", "unknown", fa="father", qi="wife")
    add("father", "male", mu=GRAND)
    add(
        GRAND,
        xiong=GRAND + "-brother",
        di=GRAND + "-brother",
        jie=GRAND + "-sister",
        mei=GRAND + "-sister",
    )
    for relative, sex in (("brother", "male"), ("sister", "female")):
        add(GRAND + "-" + relative, sex, fa=GRAND + "-father", mu=GRAND + "-mother")
    add(GRAND + "-father", "male", nv=GRAND)
    add(GRAND + "-mother", nv=GRAND)
    add("wife", jie=SISTER, mei=SISTER)
    add("wife-father", "male", nv=["wife", SISTER])
    add("wife-mother", nv=["wife", SISTER])
    add("wife-older-brother", "male", jie=SISTER, mei=[SISTER, "wife"])
    add("wife-younger-brother", "male", jie=[SISTER, "wife"], mei=SISTER)
    add(SPOUSE, "male", qi=SISTER)
    add(
        SISTER,
        terms=[dict(text="阿姨囝", status="bound", entry_id=101, usage="unknown")],
        fa="wife-father",
        mu="wife-mother",
        fu=SPOUSE,
        jie=[SISTER, "wife"],
        mei=[SISTER, "wife"],
        xiong=["wife-younger-brother", "wife-older-brother"],
        di=["wife-younger-brother", "wife-older-brother"],
    )
    for key in ("father-older-brother-wife", "father-older-paternal-cousin-wife"):
        add(key, terms=[dict(text="阿姆", status="missingWord")])
    add("wife-younger-brother-wife", terms=[dict(text="阿妗囝", status="missingWord")])
    for age in ("older", "younger"):
        add(
            f"husband-{age}-brother-wife",
            terms=[dict(text="占位", status="rolePending")],
        )
    add(
        "son",
        "male",
        [dict(text=t, usage="unknown") for t in ("囝", "大囝", "细囝", "长子", "尾囝")],
    )
    return dict(
        dialect="闽.莆仙",
        kind="kinship",
        version="v1",
        title="test",
        rights="test",
        accent="test",
        source="test",
        source_url="",
        payload=dict(schema=1, selfId="self", nodes=nodes),
    )


def index(pack):
    return {n["id"]: n for n in pack["payload"]["nodes"]}


class RevisionTests(unittest.TestCase):
    def test_family(self):
        source = fixture()
        roles = index(revise_pxm(source, "v1", "v2"))
        self.assertEqual(source, fixture())
        for field, suffix in (("fa", "-father"), ("mu", "-mother")):
            self.assertEqual(roles[GRAND]["relations"][field], GRAND + suffix)
            for sibling in ("-brother", "-sister"):
                self.assertEqual(
                    roles[GRAND + sibling]["relations"][field], GRAND + suffix
                )
        self.assertEqual(roles["wife"]["relations"], dict(jie=OLDER, mei=YOUNGER))
        self.assertEqual(roles[OLDER]["terms"], [])
        self.assertEqual(roles[SISTER]["terms"], [])
        self.assertEqual(roles[YOUNGER]["terms"], index(source)[SISTER]["terms"])
        self.assertEqual(roles[OLDER]["relations"]["jie"], OLDER)
        self.assertEqual(roles[YOUNGER]["relations"]["mei"], YOUNGER)
        self.assertEqual(
            roles["wife-mother"]["relations"]["nv"], ["wife", OLDER, YOUNGER]
        )

    def test_conditions(self):
        roles = index(revise_pxm(fixture(), "v1", "v2"))
        basic, older, younger, *_ = roles["son"]["terms"]
        self.assertNotIn("displayDefinition", basic)
        self.assertIn("长子", older["displayDefinition"])
        self.assertIn("幼子", younger["displayDefinition"])
        self.assertEqual(older["usage"], "unknown")
        self.assertEqual(
            sum(t["text"] == "阿姆" for n in roles.values() for t in n["terms"]), 2
        )

    def test_conflicts(self):
        for role, patch in (
            (GRAND, {"relations": {}}),
            (SISTER, {"terms": [{"text": "阿姨囝", "sense_id": 7}]}),
            (
                "wife-younger-brother-wife",
                {"terms": [{"text": "阿妗囝", "entry_id": 17}]},
            ),
            ("husband-older-brother-wife", {"terms": [{"text": "伯叔婶"}]}),
            ("wife", {"relations": {"jie": SISTER, "mei": "wife"}}),
        ):
            pack = fixture()
            index(pack)[role].update(patch)
            with self.subTest(role=role), self.assertRaises(ValueError):
                revise_pxm(pack, "v1", "v2")

    def test_replay_and_version_guard(self):
        with tempfile.TemporaryDirectory() as root:
            src, dst = Path(root) / "original", Path(root) / "new"
            src.write_bytes(json.dumps(fixture()).encode())
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            expected = prepare_pxm(src, dst, "v1", "v2", digest)
            self.assertEqual(expected, prepare_pxm(src, dst, "v1", "v2", digest))
            for base, version, sha in (
                ("stale", "v2", digest),
                ("v1", "v1", digest),
                ("v1", "v2", "bad"),
            ):
                with self.assertRaises(ValueError):
                    prepare_pxm(src, dst, base, version, sha)
            dst.write_bytes(b"other")
            with self.assertRaises(ValueError):
                prepare_pxm(src, dst, "v1", "v2", digest)
            self.assertEqual(dst.read_bytes(), b"other")

    def test_scoped_dialect_and_subareas(self):
        pack = fixture()
        pack["dialect"] = "B.area.east"
        term = index(pack)[SISTER]["terms"][0]
        term.update(text="示例乙", entry_id=701)
        policy = {
            "evidence": "sample",
            "sisters": [{"text": "示例乙", "roles": [OLDER], "evidence": "sample"}],
            "also_for": ["B.area.west"],
        }
        policies = {"B.area.east": policy}
        with self.assertRaises(ValueError):
            revise_pxm(pack, "v1", "v2")
        east = index(revise(pack, "v1", "v2", policies))
        self.assertEqual(east[OLDER]["terms"], [term])
        self.assertFalse(east[YOUNGER]["terms"])
        pack["dialect"] = "B.area.west"
        term.update(entry_id=702)
        with self.assertRaises(ValueError):
            revise(pack, "v1", "v2", policies)
        policies["B.area.west"] = {"reference": "B.area.east", "evidence": "verified"}
        west = index(revise(pack, "v1", "v2", policies))
        self.assertEqual(west[OLDER]["terms"][0]["entry_id"], 702)
        self.assertEqual(east[OLDER]["terms"][0]["entry_id"], 701)
        policy["also_for"] = []
        with self.assertRaises(ValueError):
            revise(pack, "v1", "v2", policies)
        policies["B.area.west"] = {
            "evidence": "local",
            "sisters": [
                {"text": "示例乙", "roles": [OLDER, YOUNGER], "evidence": "both"}
            ],
        }
        west = index(revise(pack, "v1", "v2", policies))
        self.assertEqual(west[OLDER]["terms"], west[YOUNGER]["terms"])
        self.assertIsNot(west[OLDER]["terms"][0], west[YOUNGER]["terms"][0])

    def test_scoped_different_forms_preserve_local_record(self):
        pack = fixture()
        pack["dialect"] = "C.group.west"
        term = index(pack)[SISTER]["terms"][0]
        term.update(text="乙", entry_id=82, recording_id=38, usage="本点面称")
        pair = {
            "role": SISTER,
            "from": "甲",
            "to": "乙",
            "evidence": "paired fieldwork",
        }
        policies = {
            "C.group.east": {
                "evidence": "source",
                "also_for": ["C.group.west"],
                "sisters": [{"text": "甲", "roles": [OLDER], "evidence": "east"}],
            },
            "C.group.west": {
                "reference": "C.group.east",
                "evidence": "target",
                "forms": [pair],
            },
        }
        result = index(revise(pack, "v1", "v2", policies))
        self.assertEqual(result[OLDER]["terms"], [term])
        self.assertEqual(result[YOUNGER]["terms"], [])
        for conflict in (dict(role="mother"), dict(evidence=""), dict(to="丙")):
            policies["C.group.west"]["forms"] = [{**pair, **conflict}]
            with self.subTest(conflict=conflict), self.assertRaises(ValueError):
                revise(pack, "v1", "v2", policies)

    def test_structural_fix_can_precede_the_local_review(self):
        source = fixture()
        policy = {"闽.莆仙": {"evidence": "graph", "grandparents": True}}
        subset = revise(source, "v1", "parents", policy)
        self.assertEqual(index(subset)[SISTER], index(source)[SISTER])
        self.assertEqual(
            revise_pxm(subset, "parents", "v2"),
            revise_pxm(source, "v1", "v2"),
        )
        index(subset)[GRAND]["relations"]["fa"] = "father"
        with self.assertRaises(ValueError):
            revise_pxm(subset, "parents", "v2")

    def test_interrupted_write_can_retry_without_overwriting(self):
        with tempfile.TemporaryDirectory() as root:
            src, dst = Path(root) / "source", Path(root) / "candidate"
            src.write_bytes(json.dumps(fixture()).encode())
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            original_open = Path.open

            def interrupted(path, mode="r", *args, **kwargs):
                if mode == "xb":
                    with original_open(path, mode) as f:
                        f.write(b"partial")
                    raise OSError("interrupted")
                return original_open(path, mode, *args, **kwargs)

            with patch.object(Path, "open", interrupted):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    prepare_pxm(src, dst, "v1", "v2", digest)
            self.assertEqual(list(Path(root).iterdir()), [src])
            result = prepare_pxm(src, dst, "v1", "v2", digest)
            self.assertEqual(result, hashlib.sha256(dst.read_bytes()).hexdigest())
            dst.write_bytes(b"independent")
            with self.assertRaisesRegex(ValueError, "output conflict"):
                prepare_pxm(src, dst, "v1", "v2", digest)
            self.assertEqual(dst.read_bytes(), b"independent")

    def test_sparse_leaf_is_preserved_in_both_scopes(self):
        source = fixture()
        leaf = {"id": "unrelated-leaf", "label": "Unrelated leaf"}
        source["payload"]["nodes"].append(leaf)
        for policy in (
            {"闽.莆仙": {"evidence": "graph", "grandparents": True}},
            POLICIES,
        ):
            with self.subTest(policy=policy["闽.莆仙"]["evidence"]):
                result = revise(source, "v1", "v2", policy)
                self.assertEqual(index(result)["unrelated-leaf"], leaf)
        leaf["relations"] = {"mu": "missing-role"}
        with self.assertRaisesRegex(ValueError, "dangling role"):
            revise_pxm(source, "v1", "v2")
