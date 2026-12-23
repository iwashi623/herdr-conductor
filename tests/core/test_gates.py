"""完了の証拠と前提の関門。過去に実際に起きた失敗の形を、内容を抽象化して再現する。"""
import os
import re
import unittest
from pathlib import Path

from core import check, finish, gates
from core import ledger as lib
from core.errors import ConductorError, GateClosed
from tests.fakes.layers import FakeHost
from tests.helpers import git
from tests.helpers_check import NAME, CheckEnvTest

ROOT = Path(__file__).resolve().parent.parent.parent


class GateBase(CheckEnvTest):
    def task(self, how="- 受け取るもの: out/movie.mp4\n再生して確かめる。"):
        body = "## 目的\nx\n" + (f"## 確かめ方\n{how}\n" if how else "")
        (self.ldir / "tasks" / f"{NAME}.md").write_text(body, encoding="utf-8")

    def evidence(self, command, output="ok"):
        self.results.mkdir(exist_ok=True)
        (self.results / f"{NAME}.evidence.md").write_text(
            f"- コマンド: `{command}`\n- 出力: {output}\n", encoding="utf-8")

    def artifact(self, rel="out/movie.mp4", mtime=1000):
        p = self.repo / rel
        p.parent.mkdir(exist_ok=True)
        p.write_text("x")
        os.utime(p, (mtime, mtime))


class EvidenceTest(GateBase):
    def setUp(self):
        super().setUp()
        lib.write_rows(self.ldir, [lib.Row(NAME, "s", "作業中", "", "", "w1:t5", "w1:p9", "old")])

    def finish(self, **kw):
        opts = finish.FinishOptions("boss", NAME, "完了", None, str(self.repo), **kw)
        return finish.run(opts, FakeHost(labels={"w1:t5": NAME}))

    def assert_closed(self, part):
        with self.assertRaises(GateClosed) as cm:
            self.finish()
        self.assertEqual(cm.exception.exit_code, 7)
        self.assertIn(part, str(cm.exception))
        self.assertEqual(lib.read_rows(self.ldir)[0].status, "作業中")

    def test_contact_sheet_instead_of_video_is_rejected(self):
        # 静止画の一覧だけを見て完成と報告した
        self.task()
        self.artifact()
        self.artifact("out/contact-sheet.png")
        self.evidence("open out/contact-sheet.png", "13 frames")
        self.assert_closed("movie.mp4")

    def test_no_evidence_is_rejected(self):
        # 数値を報告に書いただけで、確かめた記録がないまま受け入れようとした
        # (記録に `ffprobe movie.mp4` と出力があれば通る。確かめ方の良し悪しは判定できない)
        self.task()
        self.artifact()
        self.assert_closed("証拠のファイルがありません")

    def test_command_without_output_is_rejected(self):
        self.task()
        self.artifact()
        self.evidence("ffprobe out/movie.mp4", "")
        self.assert_closed("組がありません")

    def test_artifact_changed_after_check_is_rejected(self):
        self.task()
        self.evidence("ffplay out/movie.mp4")
        self.artifact(mtime=4_000_000_000)
        self.assert_closed("後に変わって")

    def test_passes_with_evidence(self):
        self.task()
        self.artifact()
        self.evidence("ffplay out/movie.mp4")
        self.finish()
        self.assertEqual(lib.read_rows(self.ldir)[0].status, "完了")

    def test_old_task_file_is_untouched(self):
        self.task(how=None)
        self.finish()
        self.assertEqual(lib.read_rows(self.ldir)[0].status, "完了")

    def test_skip_checks_leaves_warning(self):
        self.task()
        self.assertIn("証拠", "".join(self.finish(skip_checks=True)["warnings"]))

    def test_missing_artifact_line(self):
        self.task(how="見る")
        self.assert_closed("受け取るもの")

    def test_empty_output_followed_by_note_is_rejected(self):
        # 手順書の3行の型のまま、出力を書かなかった
        text = "- コマンド: a\n- 出力:\n- 見て分かったこと: よい\n"
        self.assertEqual(gates.commands_with_output(text), [])
        self.assertEqual(gates.commands_with_output("コマンド: a\n出力:\n```\n```\nあとの行\n"), [])

    def test_output_in_code_block(self):
        self.assertEqual(gates.commands_with_output("コマンド: a\n出力:\n```\nok\n```\n"), ["a"])
        self.assertEqual(gates.commands_with_output("コマンド: a\n出力:\n```\n```\n"), [])


class PremiseTest(GateBase):
    def setUp(self):
        super().setUp()
        self.task()
        self.write_contract(checks=[{"name": "t", "cmd": "false", "timeout": 30}])

    def fail(self, by="main"):
        self.n = getattr(self, "n", 0) + 1
        self.commit(f"f{self.n}")
        return check.run(self.ldir, self.repo, NAME, by)

    def test_third_attempt_needs_premise(self):
        # 同じ見立て (「書き込みが遅いだけ」) の直しを2回入れても、同じ関門で落ちた
        self.fail()
        self.fail()
        self.commit("third")
        for call in (lambda: check.run(self.ldir, self.repo, NAME, "main"),
                     lambda: check.run(self.ldir, self.repo, NAME, "worker"),
                     lambda: check.reject(self.ldir, self.repo, NAME, "r")):
            with self.assertRaises(GateClosed):
                call()
        check.premise(self.ldir, NAME, "記録の書き込みが遅れているだけだと考えていた。", "worker")
        self.assertEqual(check.run(self.ldir, self.repo, NAME, "main")[0], 3)

    def test_premise_before_second_failure_does_not_count(self):
        self.fail()
        check.premise(self.ldir, NAME, "記録の書き込みが遅れているだけだと考えていた", "main")
        self.fail()
        with self.assertRaises(GateClosed):
            self.fail()

    def test_premise_must_be_one_sentence(self):
        for bad in ("短い", "一つ目の文はここで終わる。二つ目の文もある", "a\nb" * 10):
            with self.assertRaises(ConductorError):
                check.premise(self.ldir, NAME, bad, "main")

    def test_premise_row_keeps_finish_record(self):
        check.premise(self.ldir, NAME, "記録の書き込みが遅れているだけだと考えていた", "main")
        self.assertIsNone(check.last_main_record(self.records()))

    def test_old_task_file_is_untouched(self):
        self.task(how=None)
        self.fail()
        self.fail()
        self.assertEqual(self.fail()[0], 3)


class SkillFilesTest(unittest.TestCase):
    def test_skills_are_loadable(self):
        dirs = sorted((ROOT / "skills").iterdir())
        self.assertEqual(len(dirs), 5)
        for d in dirs:
            text = (d / "SKILL.md").read_text(encoding="utf-8")
            head = re.match(r"---\n(.*?)\n---\n", text, re.S).group(1)
            self.assertIn(f"name: {d.name}\n", head + "\n")
            self.assertIn("description: ", head)
            self.assertNotIn("disable-model-invocation", head)
            for f in ("SKILL.md", "worker-rules.md"):
                self.assertIn(f"conductor:{d.name}", (ROOT / f).read_text(encoding="utf-8"))
