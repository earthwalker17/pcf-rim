# SPDX-License-Identifier: MIT
"""Read back geometry by ID even when linked instances split or tables move."""

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from pcf.changes import compare, main
from pcf.glb import AuditError, read_glb, read_manifest
from pcf.kit import split
from pcf.kit_io import binary_start

if __package__:
    from .test_kit import fixture, frame, glb
else:
    from test_kit import fixture, frame, glb


class Edits(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.a = self.folder / "source.glb"
        self.b = self.folder / "edit.glb"
        self.doc, self.side, blob = fixture()
        self.data = bytearray(blob)
        self.rows = {row["id"]: row for row in self.side["parts"]}
        self.write(self.a)

    def write(self, target=None):
        dest = target or self.b
        dest.write_bytes(glb(self.doc, self.data))
        dest.with_suffix(".json").write_text(json.dumps(self.side), encoding="utf-8")

    def split_screw(self):
        # One link is made single-user. The copied data initially agree.
        self.data += self.data[76:112]
        self.doc["buffers"][0]["byteLength"] = len(self.data)
        self.doc["bufferViews"].append(dict(self.doc["bufferViews"][3], byteOffset=112))
        self.doc["accessors"].append(dict(self.doc["accessors"][3], bufferView=4))
        mesh = deepcopy(self.doc["meshes"][1])
        mesh["primitives"][0]["attributes"]["POSITION"] = 4
        self.doc["meshes"].append(mesh)
        self.doc["nodes"][0]["mesh"] = 2
        self.rows["screw.a"]["independent"] = True

    def add_links(self):
        # Blender custom properties stay Z-up. The port turns X toward Z,
        # corresponding to a turn from X to Y in the glTF fixture.
        screw, _, lid, port, _ = (n["extras"] for n in self.doc["nodes"])
        port["pcf_mount"] = [0, 0, 1, 0, 0, 1, 0, 0, -1, 0, 0, 0, 4, -1, 0, 1]
        lid.update(pcf_mount=frame(0, -3, 0), pcf_axis=[0, 1, 0])
        screw.update(
            pcf_mount=frame(1), pcf_contacts=[0, 0, 0, 0.5, 0, 0.25], pcf_support_group="left"
        )
        self.rows["lid"]["axis"] = [0, 0, -1]
        self.rows["screw.a"].update(
            contact_points=[[4, 1, 4], [3.75, 1.5, 4]], support_group="left"
        )
        self.write(self.a)

    def test_single_user_and_table_order_do_not_count_as_geometry(self):
        self.split_screw()
        self.doc["meshes"].reverse()
        self.doc["materials"].reverse()
        for node in self.doc["nodes"]:
            if "mesh" in node:
                node["mesh"] = 2 - node["mesh"]
        for mesh in self.doc["meshes"]:
            for p in mesh["primitives"]:
                p["material"] = 1 - p["material"]
        self.side["parts"].reverse()
        self.write()
        report = compare(self.a, self.b, expect=[])
        self.assertTrue(report["matches"])
        self.assertEqual(report["unchanged"], 3)
        self.assertNotIn("matches", compare(self.a, self.b))

    def test_unchanged_box_can_hide_a_real_edit(self):
        self.split_screw()
        struct.pack_into("<f", self.data, 112, 0.125)
        self.write()
        report = compare(self.a, self.b, expect="screw.a")
        self.assertTrue(report["matches"])
        self.assertEqual(report["unchanged"], 2)
        self.assertEqual(
            report["changed"]["screw.a"],
            dict(arrays=["positions"], triangles_before=1, triangles_after=1),
        )

    def test_edit_to_linked_data_reports_both_owners(self):
        struct.pack_into("<f", self.data, 76, 0.5)
        self.write()
        report = compare(self.a, self.b, expect=["screw.a", "bracket"])
        self.assertFalse(report["matches"])
        self.assertEqual(report["unexpected"], ["screw.b"])
        self.assertEqual(report["missing"], ["bracket"])
        self.assertTrue(compare(self.a, self.b, expect=["screw.a", "screw.b"])["matches"])

    def test_winding_and_normals_can_change_without_positions(self):
        self.data[36:39] = bytes([0, 2, 1])
        struct.pack_into("<f", self.data, 48, -1)
        self.write()
        changed = compare(self.a, self.b)["changed"]
        self.assertEqual(len(changed), 3)
        self.assertEqual(changed["screw.a"]["arrays"], ["normals", "indices"])

    def test_full_subtree_at_origin_keeps_mount(self):
        folder = self.folder / "kit"
        split(self.a, self.a.with_suffix(".json"), folder, ["port", "lid"])
        path = folder / "lid.glb"
        result = compare(self.a, path, root="lid", expect=[])
        self.assertEqual((result["nodes"], result["unchanged"]), (3, 2))
        self.assertTrue(result["matches"])
        with self.assertRaisesRegex(AuditError, "not installed"):
            compare(path, path)
        with self.assertRaisesRegex(AuditError, "missing"):
            compare(self.a, path)
        with self.assertRaisesRegex(AuditError, "unexpected"):
            compare(self.a, path, root="screw.a")

    def test_pruned_branch_fails_even_if_remaining_mounts_are_valid(self):
        folder = self.folder / "kit"
        split(self.a, self.a.with_suffix(".json"), folder, ["port", "lid", "screw.b"])
        with self.assertRaisesRegex(AuditError, "missing.*screw.b"):
            compare(self.a, folder / "lid.glb", root="lid")

    def test_different_finish_is_not_a_shape_edit(self):
        self.doc["materials"][0]["emissiveFactor"][0] = 0.75
        self.write()
        with self.assertRaisesRegex(AuditError, "primitive materials"):
            compare(self.a, self.b)

    def test_attribution_and_frames_must_agree(self):
        self.rows["screw.a"]["evidence"] = "inferred"
        self.write()
        with self.assertRaisesRegex(AuditError, "evidence"):
            compare(self.a, self.b)
        self.rows["screw.a"]["evidence"] = "example"
        self.rows["screw.a"]["installed_world"][12] += 1
        self.write()
        with self.assertRaisesRegex(AuditError, "installed_world"):
            compare(self.a, self.b)

    def test_declared_parent_and_metadata_in_node_extras(self):
        extras = self.doc["nodes"][0]["extras"]
        extras.update(pcf_parent="port")
        self.write()
        with self.assertRaisesRegex(AuditError, "stale GLB parent"):
            compare(self.a, self.b)
        extras.update(pcf_parent="lid", pcf_evidence="inferred")
        self.write()
        with self.assertRaisesRegex(AuditError, "stale GLB evidence"):
            compare(self.a, self.b)

    def test_rotated_contacts_in_installed_and_origin_exports(self):
        self.add_links()
        # A small export rounding difference must not count as a changed seat.
        self.doc["nodes"][0]["extras"]["pcf_mount"][12] += 2e-6
        self.rows["screw.a"]["contact_points"][1][0] += 2e-6
        self.write()
        self.assertTrue(compare(self.a, self.b, expect=[])["matches"])
        for uid in ("lid", "screw.a"):
            folder = self.folder / uid
            split(self.b, self.b.with_suffix(".json"), folder, ["port", uid])
            branch = folder / (uid + ".glb")
            self.assertTrue(compare(self.a, branch, root=uid, expect=[])["matches"])
            # A local-origin branch must not keep global contact coordinates.
            side = branch.with_suffix(".json")
            manifest = json.loads(side.read_text(encoding="utf-8"))
            screw = next(r for r in manifest["parts"] if r["id"] == "screw.a")
            screw["contact_points"] = self.rows["screw.a"]["contact_points"]
            side.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(AuditError, "contact_points"):
                compare(self.a, branch, root=uid)

    def test_detached_lid_can_keep_its_installed_world_coordinates(self):
        self.add_links()
        folder = self.folder / "kit"
        split(self.a, self.a.with_suffix(".json"), folder, ["port", "lid"])
        path = folder / "lid.glb"
        side = path.with_suffix(".json")
        doc, manifest = read_glb(path), read_manifest(side)
        payload = path.read_bytes()[binary_start(path) :]
        # Model an export made without origin alignment. The lid has no
        # scene parent but its Blender restore matrix still refers to port.
        root = doc["nodes"][doc["scenes"][0]["nodes"][0]]
        for field in ("translation", "rotation", "scale"):
            root.pop(field, None)
        root["matrix"] = self.rows["lid"]["world"]
        for row in manifest["parts"]:
            source = self.rows[row["id"]]
            for field in ("world", "bounds", "contact_points"):
                if field in source:
                    row[field] = source[field]
            if row["id"] == "lid":
                row["local"] = row["world"]
        path.write_bytes(glb(doc, payload))
        side.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertTrue(compare(self.a, path, root="lid", expect=[])["matches"])

    def test_matching_but_stale_source_mount_is_not_a_valid_baseline(self):
        self.add_links()
        self.doc["nodes"][2]["extras"]["pcf_mount"] = frame()
        self.write(self.a)
        with self.assertRaisesRegex(AuditError, "lid.pcf_mount"):
            compare(self.a, self.a)

    def test_missing_links_and_optional_installation_records(self):
        self.add_links()
        for owner, fields in (
            (
                self.doc["nodes"][0]["extras"],
                ("pcf_parent", "pcf_mount", "pcf_contacts", "pcf_support_group"),
            ),
            (self.doc["nodes"][2]["extras"], ("pcf_axis",)),
            (
                self.rows["screw.a"],
                ("installed_parent", "installed_world", "contact_points", "support_group"),
            ),
            (self.rows["lid"], ("axis",)),
        ):
            for field in fields:
                with self.subTest(field=field):
                    saved = owner.pop(field)
                    self.write()
                    owner[field] = saved
                    with self.assertRaisesRegex(AuditError, field):
                        compare(self.a, self.b)

    def test_links_can_be_absent_from_both_files(self):
        for node in self.doc["nodes"]:
            del node["extras"]["pcf_parent"]
        for field in ("installed_parent", "installed_world", "contact_points"):
            del self.rows["screw.a"][field]
        self.write(self.a)
        self.write()
        self.assertTrue(compare(self.a, self.b, expect=[])["matches"])

    def test_corrupted_blender_properties_with_unchanged_glb_transforms(self):
        self.add_links()
        for index, field, value in (
            (0, "pcf_mount", frame(99)),
            (0, "pcf_mount", [1] * 15),
            (2, "pcf_axis", [0, 0, 1]),
            (0, "pcf_contacts", [0, 0, 0]),
            (0, "pcf_contacts", [0, 0, 0, 0.25, 0, 0.5]),
            (0, "pcf_support_group", "right"),
        ):
            with self.subTest(field=field, value=value):
                extras = self.doc["nodes"][index]["extras"]
                old, extras[field] = extras[field], value
                self.write()
                extras[field] = old
                with self.assertRaisesRegex(AuditError, field.removeprefix("pcf_")):
                    compare(self.a, self.b)

    def test_correctly_paired_but_changed_interfaces_fail(self):
        self.add_links()
        screw = self.doc["nodes"][0]["extras"]
        cap = self.doc["nodes"][2]["extras"]
        for extra, field, value, row, side_field, side_value in (
            (cap, "pcf_axis", [0, 0, 1], self.rows["lid"], "axis", [0, 1, 0]),
            (
                screw,
                "pcf_contacts",
                [0, 0, 0, 0.25, 0, 0.5],
                self.rows["screw.a"],
                "contact_points",
                [[4, 1, 4], [3.5, 1.25, 4]],
            ),
            (screw, "pcf_support_group", "right", self.rows["screw.a"], "support_group", "right"),
        ):
            with self.subTest(field=field):
                saved = extra[field], row[side_field]
                extra[field], row[side_field] = value, side_value
                self.write()
                extra[field], row[side_field] = saved
                with self.assertRaisesRegex(AuditError, side_field):
                    compare(self.a, self.b)

    def test_binary_must_match_accessor_limits(self):
        for offset, value in ((36, 3), (39, 1)):
            old = self.data[offset]
            self.data[offset] = value
            self.write()
            with self.assertRaises(AuditError):
                compare(self.a, self.b)
            self.data[offset] = old
        struct.pack_into("<f", self.data, 76, 2.0)
        self.write()
        with self.assertRaisesRegex(AuditError, "max disagrees"):
            compare(self.a, self.b)

    def test_unknown_root_group_or_duplicate_expectation(self):
        for opts in (dict(root="absent"), dict(expect="lid"), dict(expect=["bracket", "bracket"])):
            with self.subTest(**opts), self.assertRaises(AuditError):
                compare(self.a, self.a, **opts)

    def test_cli_distinguishes_unexpected_edit_and_invalid_pair(self):
        def run(*args):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                status = main([str(self.a), str(self.b), *args])
            return status, out.getvalue(), err.getvalue()

        status, _, err = run()
        self.assertEqual(status, 2)
        self.assertIn("Comparison failed", err)
        self.write()
        self.assertEqual(run("--unchanged")[0], 0)
        status, text, _ = run("--expect", "screw.a")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(text)["missing"], ["screw.a"])


if __name__ == "__main__":
    unittest.main()
