#!/usr/bin/env python3
"""Reproducible comparison check for R11-T006 (git diff --color-words vs --word-diff=plain)."""

import json
import pathlib
import subprocess
import sys
import tempfile


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK_DIR = pathlib.Path(__file__).resolve().parent


def run_git(args, cwd=None):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        text=True,
        capture_output=True,
    )


def create_fixture(repo_dir):
    run_git(["init", "-b", "main", str(repo_dir)])
    run_git(["config", "user.name", "Course Student"], cwd=repo_dir)
    run_git(["config", "user.email", "student@example.invalid"], cwd=repo_dir)

    notes_file = repo_dir / "notes.txt"
    notes_file.write_text("alpha\n", encoding="utf-8")
    run_git(["add", "notes.txt"], cwd=repo_dir)
    run_git(["commit", "-m", "A: add notes.txt"], cwd=repo_dir)

    with notes_file.open("a", encoding="utf-8") as f:
        f.write("beta\n")
    run_git(["add", "notes.txt"], cwd=repo_dir)
    run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=repo_dir)
    run_git(["branch", "topic"], cwd=repo_dir)

    todo_file = repo_dir / "todo.txt"
    todo_file.write_text("one\n", encoding="utf-8")
    run_git(["add", "todo.txt"], cwd=repo_dir)
    run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir)

    # Uncommitted word-level edit in working tree
    notes_file.write_text("alpha\nbeta gamma\n", encoding="utf-8")


def snapshot(repo_dir):
    return {
        "head": run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip(),
        "main": run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip(),
        "topic": run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip(),
        "tree": run_git(["rev-parse", "HEAD^{tree}"], cwd=repo_dir).stdout.strip(),
        "index_stage": run_git(["ls-files", "--stage"], cwd=repo_dir).stdout.strip().splitlines(),
        "status_short": run_git(["status", "--short"], cwd=repo_dir).stdout,
    }


def run_comparison_check():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        repo_color = tmp_path / "repo_color"
        repo_plain = tmp_path / "repo_plain"

        create_fixture(repo_color)
        create_fixture(repo_plain)

        before_color = snapshot(repo_color)
        before_plain = snapshot(repo_plain)

        # Equivalent fixtures: identical tree, index, and working-tree status
        assert before_color["tree"] == before_plain["tree"], "Fixture trees differ"
        assert before_color["index_stage"] == before_plain["index_stage"], "Fixture indexes differ"
        assert before_color["status_short"] == before_plain["status_short"] == " M notes.txt\n"

        diff_color = run_git(["diff", "--color-words", "--color=always"], cwd=repo_color).stdout
        diff_plain = run_git(["diff", "--word-diff=plain"], cwd=repo_plain).stdout

        after_color = snapshot(repo_color)
        after_plain = snapshot(repo_plain)

        # Observable difference assertions
        assert "\x1b[32mgamma\x1b[m" in diff_color, f"Expected ANSI green word diff in:\n{diff_color!r}"
        assert "{+gamma+}" not in diff_color, "Did not expect plain delimiters in --color-words output"

        assert "{+gamma+}" in diff_plain, f"Expected {{+gamma+}} delimiter in:\n{diff_plain!r}"
        assert "\x1b[" not in diff_plain, "Did not expect ANSI escapes in --word-diff=plain output"

        # Both commands are read-only
        assert before_color == after_color, "repo_color state changed unexpectedly"
        assert before_plain == after_plain, "repo_plain state changed unexpectedly"

        return {
            "before_color": before_color,
            "before_plain": before_plain,
            "diff_color_repr": repr(diff_color),
            "diff_plain": diff_plain,
        }


def verify_docs():
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "Show diff with word-level granularity using color"]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git diff --color-words"
    assert "git diff --word-diff=color" in tip["alternatives"]

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [Show diff with word-level granularity using color](#show-diff-with-word-level-granularity-using-color)" in readme
    assert "### Show diff with word-level granularity using color" in readme
    assert "git diff --color-words" in readme
    assert "git diff --word-diff=plain" in readme
    fence_count = readme.count("```")
    assert fence_count % 2 == 0, f"Unbalanced Markdown code fences: {fence_count}"

    return {
        "tips_count": len(tips),
        "tip_title": tip["title"],
        "readme_fence_count": fence_count,
    }


def main():
    git_version = run_git(["--version"]).stdout.strip()
    python_version = sys.version.split()[0]

    comp_result = run_comparison_check()
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T006",
        "tool_versions": {
            "git": git_version,
            "python": python_version,
        },
        "inputs": {
            "branch": "main",
            "topic_branch_at": "B",
            "author": "Course Student <student@example.invalid>",
            "uncommitted_edit": "alpha\\nbeta gamma\\n",
            "commands_compared": [
                "git diff --color-words --color=always",
                "git diff --word-diff=plain",
            ],
        },
        "expected": {
            "equivalent_fixtures": True,
            "color_words_uses_ansi_only": True,
            "word_diff_plain_uses_delimiters": True,
            "both_read_only": True,
        },
        "actual": {
            "comparison_check": comp_result,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T006 checks passed.")


if __name__ == "__main__":
    main()
