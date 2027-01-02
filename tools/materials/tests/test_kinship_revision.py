"""Minimal structural fixtures. No site records or historical dictionaries."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.materials.puxian.kinship_revision import (
    GRAND, OLDER, SISTER, SPOUSE, YOUNGER, prepare, revise,
)


def fixture():
    nodes = []

    def add(role, sex="female", terms=(), **links):
        nodes.append(dict(id=role, label=role, sex=sex, relations=links, terms=list(terms)))

    add("self", "unknown", fa="father", qi="wife")
    add("father", "male", mu=GRAND)
    add(GRAND, xiong=GRAND + "-brother", jie=GRAND + "-sister")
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
        fa="wife-father", mu="wife-mother", fu=SPOUSE,
        jie=[SISTER, "wife"], mei=[SISTER, "wife"],
        xiong=["wife-younger-brother", "wife-older-brother"],
        di=["wife-younger-brother", "wife-older-brother"],
    )
    for key in ("father-older-brother-wife", "father-older-paternal-cousin-wife"):
        add(key, terms=[dict(text="阿姆", status="missingWord")])
    add("wife-younger-brother-wife", terms=[dict(text="阿妗囝", status="missingWord")])
    for age in ("older", "younger"):
        add(f"husband-{age}-brother-wife", terms=[dict(text="占位", status="rolePending")])
    add("son", "male", [dict(text=t, usage="unknown") for t in ("囝", "大囝", "细囝")])
    return dict(
        dialect="闽.莆仙", kind="kinship", version="v1", title="test", rights="test",
        accent="test", source="test", source_url="",
        payload=dict(schema=1, selfId="self", nodes=nodes),
    )


def index(pack):
    return {n["id"]: n for n in pack["payload"]["nodes"]}


class RevisionTests(unittest.TestCase):
    def test_family(self):
        source = fixture()
        roles = index(revise(source, "v1", "v2"))
        self.assertEqual(source, fixture())
        for field, suffix in (("fa", "-father"), ("mu", "-mother")):
            self.assertEqual(roles[GRAND]["relations"][field], GRAND + suffix)
            for sibling in ("-brother", "-sister"):
                self.assertEqual(roles[GRAND + sibling]["relations"][field], GRAND + suffix)
        self.assertEqual(roles["wife"]["relations"], dict(jie=OLDER, mei=YOUNGER))
        self.assertEqual(roles[OLDER]["terms"], [])
        self.assertEqual(roles[SISTER]["terms"], [])
        self.assertEqual(roles[YOUNGER]["terms"], index(source)[SISTER]["terms"])
        self.assertEqual(roles[OLDER]["relations"]["jie"], OLDER)
        self.assertEqual(roles[YOUNGER]["relations"]["mei"], YOUNGER)
        self.assertEqual(roles["wife-mother"]["relations"]["nv"], ["wife", OLDER, YOUNGER])

    def test_conditions(self):
        roles = index(revise(fixture(), "v1", "v2"))
        basic, older, younger = roles["son"]["terms"]
        self.assertNotIn("displayDefinition", basic)
        self.assertIn("长子", older["displayDefinition"])
        self.assertIn("幼子", younger["displayDefinition"])
        self.assertEqual(older["usage"], "unknown")
        self.assertEqual(sum(t["text"] == "阿姆" for n in roles.values() for t in n["terms"]), 2)

    def test_conflicts(self):
        for role, patch in (
            (GRAND, {"relations": {}}),
            (SISTER, {"terms": [{"text": "阿姨囝", "sense_id": 7}]}),
            ("wife-younger-brother-wife", {"terms": [{"text": "阿妗囝", "entry_id": 17}]}),
            ("husband-older-brother-wife", {"terms": [{"text": "伯叔婶"}]}),
            ("wife", {"relations": {"jie": SISTER, "mei": "wife"}}),
        ):
            pack = fixture()
            index(pack)[role].update(patch)
            with self.subTest(role=role), self.assertRaises(ValueError):
                revise(pack, "v1", "v2")

    def test_replay_and_version_guard(self):
        with tempfile.TemporaryDirectory() as root:
            src, dst = Path(root) / "original", Path(root) / "new"
            src.write_bytes(json.dumps(fixture()).encode())
            digest = hashlib.sha256(src.read_bytes()).hexdigest()
            expected = prepare(src, dst, "v1", "v2", digest)
            self.assertEqual(expected, prepare(src, dst, "v1", "v2", digest))
            for base, version, sha in (("stale", "v2", digest), ("v1", "v1", digest), ("v1", "v2", "bad")):
                with self.assertRaises(ValueError):
                    prepare(src, dst, base, version, sha)
            dst.write_bytes(b"other")
            with self.assertRaises(ValueError):
                prepare(src, dst, "v1", "v2", digest)
            self.assertEqual(dst.read_bytes(), b"other")
