"""Tests for trex_vision. Run with: python3 -m unittest -v"""

import json
import tempfile
import unittest
from pathlib import Path

import trex_vision as tv

ESC = "\033"


def strip_ansi(text):
    import re

    return re.sub(ESC + r"\[[0-9;]*m", "", text)


class ColorTests(unittest.TestCase):
    def test_same_name_gets_same_color(self):
        self.assertEqual(tv.color("shop-android"), tv.color("shop-android"))

    def test_color_comes_from_palette(self):
        self.assertIn(tv.color("shop-ios"), tv.PALETTE)


class ShortDirTests(unittest.TestCase):
    def test_keeps_short_paths(self):
        self.assertEqual(tv.short_dir("app/src/main"), "app/src/main")

    def test_shortens_deep_paths_keeping_source_set(self):
        self.assertEqual(tv.short_dir("app/src/debug/res/xml"), "app/src/debug/…/xml")

    def test_keeps_source_set_of_nested_modules(self):
        self.assertEqual(tv.short_dir("core/Common/src/main/kotlin/com/shop/cart"), "core/Common/src/main/…/cart")
        self.assertEqual(tv.short_dir("core/Common/src/test/kotlin/com/shop/cart"), "core/Common/src/test/…/cart")

    def test_empty_dir(self):
        self.assertEqual(tv.short_dir(""), "")


class GitParsingTests(unittest.TestCase):
    def test_status_handles_spaces_renames_and_untracked(self):
        out = " M app/My File.kt\0R  new.kt\0old.kt\0?? notes.md\0 D gone.kt\0?? nested/\0"
        status = tv.parse_status(out)
        self.assertEqual(status["app/My File.kt"], "M")
        self.assertEqual(status["new.kt"], "M")
        self.assertEqual(status["notes.md"], "+")
        self.assertEqual(status["gone.kt"], "D")
        self.assertNotIn("old.kt", status)
        self.assertNotIn("nested/", status)

    def test_status_marks_renames_as_modified_when_not_added(self):
        self.assertEqual(tv.status_tag("RM"), "M")
        self.assertEqual(tv.status_tag("A "), "+")
        self.assertEqual(tv.status_tag("??"), "+")

    def test_numstat_handles_renames_and_binary(self):
        out = "3\t1\tapp/A.kt\0-\t-\tlogo.png\0" + "2\t0\t\0old.kt\0new.kt\0"
        stats = tv.parse_numstat(out)
        self.assertEqual(stats["app/A.kt"], (3, 1))
        self.assertEqual(stats["logo.png"], (None, None))
        self.assertEqual(stats["new.kt"], (2, 0))


class TranscriptTests(unittest.TestCase):
    def write_jsonl(self, path, entries):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(e) for e in entries) + "\nnot json\n")

    def tool_use(self, ts, name, file_path, cwd="/tmp/work"):
        return {
            "type": "assistant",
            "timestamp": ts,
            "cwd": cwd,
            "message": {"content": [{"type": "tool_use", "name": name, "input": {"file_path": file_path}}]},
        }

    def test_collects_edits_newest_first_including_subagents(self):
        with tempfile.TemporaryDirectory() as tmp:
            projects = Path(tmp)
            uuid = "00000000-0000-0000-0000-000000000001"
            self.write_jsonl(projects / "proj" / f"{uuid}.jsonl", [
                self.tool_use("2026-01-01T00:00:01Z", "Edit", "/tmp/work/a.kt"),
                self.tool_use("2026-01-01T00:00:03Z", "Read", "/tmp/work/ignored.kt"),
                self.tool_use("2026-01-01T00:00:04Z", "Write", "/tmp/work/a.kt", cwd="/tmp/work/sub"),
            ])
            self.write_jsonl(projects / "proj" / uuid / "subagents" / "agent-1.jsonl", [
                self.tool_use("2026-01-01T00:00:02Z", "MultiEdit", "/tmp/work/b.kt"),
            ])
            edits, last_cwd = tv.read_transcripts(uuid, projects)
        self.assertEqual(edits, [Path("/tmp/work/a.kt"), Path("/tmp/work/b.kt")])
        self.assertEqual(last_cwd, "/tmp/work/sub")

    def test_unknown_session_has_no_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(tv.read_transcripts("missing", Path(tmp)), ([], None))

    def test_resume_id_follows_flag(self):
        cmd = ["claude", "--resume", "abc", "--permission-mode", "plan"]
        self.assertEqual(tv.resume_id(cmd), "abc")
        self.assertIsNone(tv.resume_id(["claude"]))
        self.assertIsNone(tv.resume_id(["claude", "--resume"]))


class WorkspaceTests(unittest.TestCase):
    def make_repos(self, root, names):
        for name in names:
            (root / name / ".git").mkdir(parents=True)

    def test_folder_with_few_repos_is_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repos(root, ["shop-android", "shop-ios"])
            self.assertEqual(tv.workspace_of(root / "shop-android"), root)

    def test_single_repo_is_not_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repos(root, ["shop-android"])
            self.assertIsNone(tv.workspace_of(root / "shop-android"))

    def test_folder_with_many_repos_is_not_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repos(root, [f"repo{i}" for i in range(7)])
            self.assertIsNone(tv.workspace_of(root / "repo0"))


class ChangeRowsTests(unittest.TestCase):
    def test_groups_by_repo_with_claude_edits_first(self):
        android = Path("/w/shop-android")
        ios = Path("/w/shop-ios")
        repos = [
            tv.Repo(android, "shop-android", "cart", {
                android / "app/Cart.kt": tv.FileChange("M", 5, 1),
                android / "app/strings.xml": tv.FileChange("M", 4, 0),
            }),
            tv.Repo(ios, "shop-ios", "cart", {ios / "Cart.swift": tv.FileChange("+", 12, 0)}),
        ]
        edits = [ios / "Cart.swift", android / "app/Cart.kt", Path("/elsewhere/plan.md")]
        rows = [r.split("\t") for r in tv.change_rows(repos, edits)]
        targets = [r[0] for r in rows]
        self.assertEqual(targets, [
            "repo:/w/shop-ios", "/w/shop-ios/Cart.swift",
            "repo:/w/shop-android", "/w/shop-android/app/Cart.kt", "/w/shop-android/app/strings.xml",
            "", "/elsewhere/plan.md",
        ])
        header = strip_ansi(rows[2][1])
        self.assertIn("shop-android · cart · 2 files", header)
        self.assertIn("+9 -1", header)
        self.assertIn("●", strip_ansi(rows[3][1]))
        self.assertNotIn("●", strip_ansi(rows[4][1]))
        self.assertIn("✓", strip_ansi(rows[6][1]))


class SearchRowsTests(unittest.TestCase):
    def match(self, path, line, text, start, end):
        return {"type": "match", "data": {
            "path": {"text": path}, "line_number": line, "lines": {"text": text},
            "submatches": [{"start": start, "end": end}],
        }}

    def make_workspace(self, tmp):
        root = Path(tmp)
        for repo in ("shop-android", "shop-ios"):
            (root / repo / ".git").mkdir(parents=True)
        return root

    def test_groups_folders_names_and_content_by_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_workspace(tmp)
            files = ["shop-android/app/cart/CartScreen.kt", "shop-android/app/cart/Prices.kt",
                     "shop-ios/Shop/Checkout.swift"]
            matches = [
                self.match("shop-ios/Shop/Checkout.swift", 3, "let cart = 1\n", 4, 8),
                self.match("shop-android/app/cart/Prices.kt", 7, "  fun cart() {}\n", 6, 10),
            ]
            rows = [r.split("\t") for r in tv.search_rows(root, files, matches, "cart")]
        self.assertEqual([r[:2] for r in rows], [
            ["", ""],
            ["shop-android/app/cart", "0"],
            ["shop-android/app/cart/CartScreen.kt", "1"],
            ["shop-android/app/cart/Prices.kt", "7"],
            ["", ""],
            ["shop-ios/Shop/Checkout.swift", "3"],
        ])
        header = strip_ansi(rows[0][2])
        self.assertIn("shop-android", header)
        self.assertIn("1 folder · 1 name · 1 match in 1 file", header)
        self.assertIn("cart/  app  (folder · 2 files)", strip_ansi(rows[1][2]))
        self.assertIn("(name)", strip_ansi(rows[2][2]))
        self.assertIn("Prices.kt:7  fun cart() {}", strip_ansi(rows[3][2]))

    def test_files_outside_repositories_group_under_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = tv.search_rows(root, [], [self.match("notes/a.md", 1, "x\n", 0, 1)], "x")
        self.assertIn(root.name + " · 1 match in 1 file", strip_ansi(rows[0].split("\t")[2]))

    def test_browse_lists_files_grouped_by_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_workspace(tmp)
            rows = [r.split("\t") for r in tv.browse_rows(root, ["shop-ios/A.swift", "shop-android/app/B.kt"])]
        self.assertEqual([r[0] for r in rows], ["", "shop-android/app/B.kt", "", "shop-ios/A.swift"])
        header = strip_ansi(rows[0][2])
        self.assertTrue(header.startswith("▍shop-android · "))
        self.assertTrue(header.endswith(" · 1 file"))

    def test_name_matching_is_smart_case(self):
        self.assertTrue(tv.query_matcher("cart")("CartScreen.kt"))
        self.assertFalse(tv.query_matcher("Cart")("cartScreen.kt"))
        self.assertTrue(tv.query_matcher("cart(")("cart(.kt"))

    def test_invalid_pattern_is_plain_text(self):
        self.assertTrue(tv._is_regex("fun .*cart"))
        self.assertFalse(tv._is_regex("def edit("))

    def test_highlights_match_and_trims_long_lines(self):
        text = "a" * 500 + "needle" + "b" * 500
        shown = tv.highlight(text, [(500, 506)])
        self.assertIn(ESC + "[1;33mneedle" + ESC + "[0m", shown)
        self.assertLess(len(strip_ansi(shown)), 250)


class EditorTests(unittest.TestCase):
    path = Path("/w/app/Cart.kt")

    def command(self, env, has_vimrc=False, line=12, path=None, installed=()):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            if has_vimrc:
                (home / ".vimrc").write_text("set number\n")
            which = lambda name: f"/bin/{name}" if name in installed else None
            return tv.editor_command(path or self.path, line, env, home, which)

    def test_default_is_nvim_when_installed(self):
        self.assertEqual(self.command({}, installed=("nvim",)), ["nvim", "+12", str(self.path)])

    def test_default_vim_turns_on_syntax_without_vimrc(self):
        self.assertEqual(self.command({}), ["vim", "-c", "syntax on", "-c", "set number", "+12", str(self.path)])

    def test_vim_keeps_user_vimrc(self):
        self.assertEqual(self.command({}, has_vimrc=True), ["vim", "+12", str(self.path)])

    def test_editor_preference_order(self):
        self.assertEqual(self.command({"EDITOR": "nvim"})[0], "nvim")
        self.assertEqual(self.command({"EDITOR": "nvim", "VISUAL": "vi"})[0], "vi")
        self.assertEqual(self.command({"VISUAL": "vi", "TREX_EDITOR": "nano"})[0], "nano")

    def test_line_syntax_per_editor(self):
        self.assertEqual(self.command({"TREX_EDITOR": "hx"}), ["hx", f"{self.path}:12"])
        self.assertEqual(self.command({"TREX_EDITOR": "code --wait"}), ["code", "--wait", "-g", f"{self.path}:12"])

    def test_folder_opens_without_line(self):
        self.assertEqual(self.command({"EDITOR": "nvim"}, line=None, path=Path("/w/app")), ["nvim", "/w/app"])


if __name__ == "__main__":
    unittest.main()
