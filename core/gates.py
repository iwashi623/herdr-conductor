"""先へ進む前の関門: 完了の証拠と、差し戻しが続いたときの前提の1文。

どちらも、指示書に `## 確かめ方` の節があるワーカーにだけ効く (節のない古い指示書は今までどおり)。
見るのは記録の形とファイルの有無・新しさまでで、書かれた中身が正しいかは判定できない。
"""
import re
from pathlib import Path

from core.errors import ConductorError, GateClosed

SECTION = "確かめ方"
ARTIFACT_RE = re.compile(r"^\s*-\s*受け取るもの\s*[::]\s*(.+?)\s*$", re.M)
COMMAND_RE = re.compile(r"^\s*(?:-\s*)?コマンド\s*[::]\s*(.*)$")
OUTPUT_RE = re.compile(r"^\s*(?:-\s*)?出力\s*[::]\s*(.*)$")
PREMISE_MAX = 200
STREAK = 2


def _read(path: Path) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def task_path(ldir: Path, name: str) -> Path:
    return Path(ldir) / "tasks" / f"{name}.md"


def evidence_path(ldir: Path, name: str) -> Path:
    return Path(ldir) / "results" / f"{name}.evidence.md"


def section(text: str, title: str) -> str | None:
    m = re.search(rf"^##[ \t]*{re.escape(title)}[^\n]*\n(.*?)(?=^##[ \t]|\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else None


def gated(ldir: Path, name: str) -> str | None:
    """`## 確かめ方` の本文。関門の対象でなければ None。"""
    text = _read(task_path(ldir, name))
    return None if text is None else section(text, SECTION)


def commands_with_output(text: str) -> list[str]:
    """出力が書かれているコマンドの一覧。出力は「出力:」と同じ行か、直後のコードブロックの中だけを数える。"""
    out, command, state = [], None, ""  # state: "" / "open" (出力: の直後) / "fence" (コードブロックの中)
    for line in text.splitlines():
        s = line.strip()
        if state == "fence":
            if s.startswith("```"):
                command, state = None, ""
            elif s and command:
                out.append(command)
                command = None
            continue
        if state == "open":
            if s.startswith("```"):
                state = "fence"
                continue
            if not s:
                continue
            state = ""
        c, o = COMMAND_RE.match(line), OUTPUT_RE.match(line)
        if c:
            command = c.group(1).strip().strip("`").strip()
        elif o and command:
            if o.group(1).strip().strip("`"):
                out.append(command)
                command = None
            else:
                state = "open"
    return out


def _resolve(spec: str, bases: list[Path]) -> list[Path]:
    path = Path(spec).expanduser()
    for base in [None] if path.is_absolute() else bases:
        full = path if base is None else Path(base) / path
        if any(ch in spec for ch in "*?["):
            anchor = Path(full.anchor) if base is None else Path(base)
            pattern = str(full.relative_to(anchor))
            found = sorted(p for p in anchor.glob(pattern) if p.is_file())
        else:
            found = [full] if full.is_file() else []
        if found:
            return found
    return []


def evidence_problems(ldir: Path, name: str, bases: list[Path]) -> list[str]:
    """完了の証拠に足りない点。空なら通る。対象外のワーカーは常に空。"""
    how = gated(ldir, name)
    if how is None:
        return []
    specs = [s.strip().strip("`").strip() for s in ARTIFACT_RE.findall(how)]
    if not specs:
        return [f"指示書の `## {SECTION}` に「- 受け取るもの: <パスか URL>」の行がありません (ファイルがなければ「なし」)。"]
    path = evidence_path(ldir, name)
    text = _read(path)
    if text is None:
        return [f"証拠のファイルがありません: {path}"]
    commands = commands_with_output(text)
    if not commands:
        return [f"{path} に、「コマンド:」とその「出力:」の組がありません。"]
    problems = []
    for spec in specs:
        if spec == "なし":
            continue
        if re.match(r"https?://", spec):
            if not any(spec in c for c in commands):
                problems.append(f"受け取るもの {spec} を確かめたコマンドがありません。")
            continue
        files = _resolve(spec, bases)
        if not files:
            problems.append(f"受け取るもの {spec} に当たるファイルがありません。")
        for f in files:
            if not any(f.name in c for c in commands):
                problems.append(f"受け取るもの {f} そのものを確かめたコマンドがありません (別のファイルでは代わりになりません)。")
            elif path.stat().st_mtime < f.stat().st_mtime:
                problems.append(f"{f} は証拠より後に変わっています。確かめ直してください。")
    return problems


def require_evidence(ldir: Path, name: str, bases: list[Path]) -> None:
    problems = evidence_problems(ldir, name, bases)
    if problems:
        raise GateClosed(
            "完了の証拠が足りません。conductor:prove-it-works の手順で、受け取る人と同じ形で確かめて記録してください。\n"
            + "\n".join(f"- {p}" for p in problems))


def premise_needed(records: list[dict]) -> bool:
    """差し戻し (状態の違う不合格) が2回続き、そのあとに前提の1文がないとき True。合格で数え直す。"""
    states, needed = set(), False
    for r in records:
        if r.get("by") == "premise":
            needed = False
        elif r.get("by") == "main" and r.get("ok") is True:
            states, needed = set(), False
        elif r.get("by") == "main" and r.get("ok") is False:
            before = len(states)
            states.add((r.get("head"), r.get("dirty")))
            if before < STREAK <= len(states):
                needed = True
    return needed


def require_premise(ldir: Path, name: str, records: list[dict]) -> None:
    if gated(ldir, name) is not None and premise_needed(records):
        raise GateClosed(
            f"差し戻しが{STREAK}回続いています。次の直しの前に、これまでの直しが共通して置いていた前提を1文で書いてください "
            "(conductor:attack-the-premise)。書き方: check.py --premise \"<1文>\" "
            "(メインは --main と --name も付ける)")


def validate_premise(text: str) -> str:
    text = text.strip()
    body = text.rstrip("。｡.")
    if len(body) < 10 or len(text) > PREMISE_MAX or "\n" in text or re.search(r"[。｡]", body):
        raise ConductorError(f"前提は10字以上{PREMISE_MAX}字以内の1文で書いてください。")
    return text
