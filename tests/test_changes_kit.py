# SPDX-License-Identifier: MIT
"""Verify exact edit sets in installed combinations of the synthetic cover."""

import io
import json
import math
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from pcf.changes import compare, main
from pcf.compose import assemble
from pcf.glb import AuditError, read_glb, read_manifest
from pcf.kit import split
from pcf.kit_io import binary_start

if __package__:
    from .test_kit import fixture, frame, glb
else:
    from test_kit import fixture, frame, glb


class ModuleChanges(unittest.TestCase):
    roots = ["screw.b", "port", "lid"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.full = self.base / "original.glb"
        self.side = self.full.with_suffix(".json")
        self.out = self.base / "assembly.glb"
        self.metadata = self.out.with_suffix(".json")
        self.kit = self.base / "cache" / "kit.json"
        doc, manifest, payload = fixture()
        rows = {row["id"]: row for row in manifest["parts"]}
        rows["lid"]["evidence"] = "inferred"
        rows["screw.b"].update(support_group="rest", contact_points=[[3.75, -0.75, 4]])
        doc["nodes"][4]["extras"].update(
            pcf_mount=frame(-1), pcf_support_group="rest", pcf_contacts=[0.25, 0, 0.25]
        )
        self.full.write_bytes(glb(doc, payload))
        self.side.write_text(json.dumps(manifest), encoding="utf-8")
        split(self.full, self.side, self.kit.parent, self.roots)

    def check(self, roots, expect=()):
        return compare(self.full, self.out, kit=self.kit, roots=roots, expect=expect)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(self.full), str(self.out), "--kit", str(self.kit), *args])
        return code, out.getvalue(), err.getvalue()

    def test_only_index_needed_even_with_missing_inferred_parent(self):
        roots = ["port", "screw.b"]
        assemble(self.kit, self.out, roots)
        for member in self.kit.parent.iterdir():
            if member != self.kit:
                member.unlink()
        result = self.check(roots)
        self.assertTrue(result["matches"])
        self.assertEqual(result["modules"], 2)
        self.assertEqual(result["roots"], ["screw.b", "port"])
        self.assertEqual((result["nodes"], result["parts"], result["unchanged"]), (3, 2, 2))
        status, text, error = self.cli("--roots", "port", "--roots", "screw.b", "--unchanged")
        self.assertEqual((status, error), (0, ""))
        self.assertEqual(json.loads(text), result)

    def test_partition_excludes_separately_split_descendants(self):
        assemble(self.kit, self.out, ["lid"])
        self.assertEqual(self.check(["lid"])["parts"], 1)
        with self.assertRaisesRegex(AuditError, "missing.*screw.b"):
            self.check(["lid", "screw.b"])
        with self.assertRaisesRegex(AuditError, "not a mesh in scope"):
            self.check(["lid"], ["screw.b"])
        # Same source, different partition. Its lid still owns both screws.
        other = self.base / "other"
        split(self.full, self.side, other, ["port", "lid"])
        with self.assertRaisesRegex(AuditError, "missing.*screw.b"):
            compare(self.full, self.out, kit=other / "kit.json", roots=["lid"])

    def test_unexpected_extra_nodes_are_rejected(self):
        assemble(self.kit, self.out, ["lid", "screw.b"])
        with self.assertRaisesRegex(AuditError, "unexpected.*screw.b"):
            self.check(["lid"])

    def test_edit_a_single_user_copy_without_changing_bounds(self):
        roots = ["lid", "screw.b"]
        assemble(self.kit, self.out, roots)
        doc = read_glb(self.out)
        payload = bytearray(self.out.read_bytes()[binary_start(self.out) :])
        mesh = deepcopy(doc["meshes"][0])
        attrs = mesh["primitives"][0]["attributes"]
        acc = dict(doc["accessors"][attrs["POSITION"]])
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0)
        new = len(payload)
        payload.extend(payload[start : start + view["byteLength"]])
        struct.pack_into("<f", payload, new, 0.125)
        doc["buffers"][0]["byteLength"] = len(payload)
        acc["bufferView"] = len(doc["bufferViews"])
        doc["bufferViews"].append(dict(view, byteOffset=new))
        attrs["POSITION"] = len(doc["accessors"])
        doc["accessors"].append(acc)
        screw = next(n for n in doc["nodes"] if n["extras"]["pcf_id"] == "screw.a")
        screw["mesh"] = len(doc["meshes"])
        doc["meshes"].append(mesh)
        self.out.write_bytes(glb(doc, payload))

        result = self.check(roots, "screw.a")
        self.assertTrue(result["matches"])
        self.assertEqual(result["unchanged"], 1)
        self.assertEqual(
            result["changed"],
            {"screw.a": {"arrays": ["positions"], "triangles_before": 1, "triangles_after": 1}},
        )
        self.assertEqual(self.cli("--roots", *roots, "--expect", "screw.a")[0], 0)
        status, text, _ = self.cli("--roots", *roots, "--unchanged")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(text)["unexpected"], ["screw.a"])

    def test_reject_changed_contacts_attribution_and_material(self):
        roots = ["screw.b"]
        assemble(self.kit, self.out, roots)
        original = read_manifest(self.metadata)
        for field, value in (("contact_points", [[4, -1, 4]]), ("evidence", "inferred")):
            edited = deepcopy(original)
            edited["parts"][0][field] = value
            self.metadata.write_text(json.dumps(edited), encoding="utf-8")
            with self.subTest(field=field), self.assertRaisesRegex(AuditError, field):
                self.check(roots)
        self.metadata.write_text(json.dumps(original), encoding="utf-8")
        doc = read_glb(self.out)
        doc["materials"][0]["emissiveFactor"][0] = 0.5
        self.out.write_bytes(glb(doc, self.out.read_bytes()[binary_start(self.out) :]))
        with self.assertRaisesRegex(AuditError, "primitive materials"):
            self.check(roots)

    def test_partial_placement_marker_and_original_world_are_required(self):
        roots = ["lid"]
        assemble(self.kit, self.out, roots)
        manifest = read_manifest(self.metadata)
        del manifest["pcf_placement"]
        self.metadata.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(AuditError, "pcf_placement"):
            self.check(roots)
        # Give a detached module consistent but false installation records.
        # A comparison to the source must still reject the shifted frame.
        self.out.write_bytes((self.kit.parent / "lid.glb").read_bytes())
        manifest = read_manifest(self.kit.parent / "lid.json")
        manifest["pcf_placement"] = "installed_modules"
        for row in manifest["parts"]:
            row["installed_world"] = row["world"]
        self.metadata.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(AuditError, "installed_world"):
            self.check(roots)

    def test_complete_join_without_marker_still_requires_installed_coordinates(self):
        assemble(self.kit, self.out, self.roots)
        self.assertNotIn("pcf_placement", read_manifest(self.metadata))
        self.assertTrue(self.check(self.roots)["matches"])
        # A complete single-module kit also has a local-origin preview.
        one = self.base / "one"
        split(self.full, self.side, one, ["port"])
        preview = one / "port.glb"
        self.assertTrue(compare(self.full, preview, root="port", expect=[])["matches"])
        with self.assertRaisesRegex(AuditError, "reinstalled_world"):
            compare(self.full, preview, kit=one / "kit.json", roots=["port"])

    def test_almost_identity_root_does_not_rotate_installed_contacts_twice(self):
        # The angle is within the origin tolerance. At the end of this part
        # applying it twice would introduce an observable contact error.
        doc, manifest, payload = fixture()
        c, s = math.cos(0.00008), math.sin(0.00008)
        matrix = [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        doc["scenes"][0]["nodes"].append(1)
        doc["nodes"][3]["children"] = [2]
        doc["nodes"][1] = {
            "extras": {"pcf_id": "bracket", "pcf_parent": ""},
            "mesh": 0,
            "matrix": matrix,
        }
        rows = {r["id"]: r for r in manifest["parts"]}
        rows["port"].pop("bounds")
        rows["bracket"].pop("bounds")
        rows["bracket"].update(
            parent=None, local=matrix, world=matrix, contact_points=[[2 * c, 2 * s, 0]]
        )
        self.full.write_bytes(glb(doc, payload))
        self.side.write_text(json.dumps(manifest), encoding="utf-8")
        other = self.base / "near"
        split(self.full, self.side, other, ["port", "bracket"])
        kit = other / "kit.json"
        assemble(kit, self.out, ["bracket"])
        self.assertTrue(
            compare(self.full, self.out, kit=kit, roots=["bracket"], expect=[])["matches"]
        )

    def test_exact_source_file_digests_and_index_integrity(self):
        assemble(self.kit, self.out, ["port"])
        # Equivalent data serialised differently must still fail the binding.
        doc = read_glb(self.full)
        original = self.full.read_bytes()
        self.full.write_bytes(glb(dict(reversed(doc.items())), original[binary_start(self.full) :]))
        with self.assertRaisesRegex(AuditError, "installed GLB"):
            self.check(["port"])
        self.full.write_bytes(original)
        side = self.side.read_bytes()
        self.side.write_bytes(side + b" ")
        with self.assertRaisesRegex(AuditError, "installed manifest"):
            self.check(["port"])
        self.side.write_bytes(side)
        index = read_manifest(self.kit)
        index["modules"].reverse()
        self.kit.write_text(json.dumps(index), encoding="utf-8")
        with self.assertRaisesRegex(AuditError, "checksum"):
            self.check(["port"])

    def test_options_and_roots(self):
        for options in (
            dict(kit=self.kit),
            dict(roots=["port"]),
            dict(kit=self.kit, roots=[]),
            dict(kit=self.kit, roots=["port"], root="port"),
            dict(kit=self.kit, roots=["port", "port"]),
            dict(kit=self.kit, roots=["screw.a"]),
        ):
            with self.subTest(options=options), self.assertRaises(AuditError):
                compare(self.full, self.full, **options)
        self.assertEqual(self.cli("--unchanged")[0], 2)
        self.assertEqual(self.cli("--root", "lid", "--roots", "lid")[0], 2)


if __name__ == "__main__":
    unittest.main()
