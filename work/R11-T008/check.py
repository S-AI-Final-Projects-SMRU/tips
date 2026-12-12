#!/usr/bin/env python3
"""Automated guide check for R11-T008: List ignored files. (git check-ignore *)."""

import json
import pathlib
import subprocess
import sys


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK_DIR = pathlib.Path(__file__).resolve().parent
GUIDE_TEST = REPO_ROOT / "tests" / "guides" / "test_list_ignored_files.py"

sys.path.insert(0, str(GUIDE_TEST.parent))
from test_list_ignored_files import run_guide_check, run_git  # noqa: E402


def verify_child_test_propagation():
    """Run the standalone guide test via subprocess and verify omission failure."""
    pass_proc = subprocess.run(
        [sys.executable, str(GUIDE_TEST)],
        cwd=REPO_ROOT,
        check=True,
        text=True,
        capture_output=True,
    )

    omit_proc = subprocess.run(
        [sys.executable, str(GUIDE_TEST), "--omit-decisive"],
        cwd=REPO_ROOT,
        check=False,
        text=True,
        capture_output=True,
    )
    assert omit_proc.returncode != 0, (
        "Expected guide test to fail (non-zero) when decisive command is omitted"
    )

    return {
        "guide_test_returncode": pass_proc.returncode,
        "guide_test_stdout": pass_proc.stdout.strip(),
        "omit_decisive_returncode": omit_proc.returncode,
        "omit_decisive_stderr": omit_proc.stderr.strip(),
    }


def verify_docs():
    """Verify tips.json and regenerated README.md for 'List ignored files.'."""
    tips_path = REPO_ROOT / "tips.json"
    readme_path = REPO_ROOT / "README.md"

    tips = json.loads(tips_path.read_text(encoding="utf-8"))
    matches = [t for t in tips if t.get("title") == "List ignored files."]
    assert len(matches) == 1, f"Expected 1 matching tip, found {len(matches)}"
    tip = matches[0]
    assert tip["tip"] == "git check-ignore *"
    alts = tip.get("alternatives") or []
    assert any("tests/guides/test_list_ignored_files.py" in a for a in alts), (
        f"Expected guide test command in alternatives, got: {alts}"
    )

    readme = readme_path.read_text(encoding="utf-8")
    assert "* [List ignored files.](#list-ignored-files)" in readme
    assert "### List ignored files." in readme
    assert "git check-ignore *" in readme
    assert "python3 tests/guides/test_list_ignored_files.py" in readme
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

    subprocess_check = verify_child_test_propagation()
    guide_state = run_guide_check(omit_decisive=False)
    docs_check = verify_docs()

    evidence = {
        "task": "R11-T008",
        "guide": "List ignored files.",
        "command_anchor": "git check-ignore *",
        "tool_versions": {
            "git": git_version,
            "python": python_version,
        },
        "inputs": {
            "branch": "main",
            "topic_branch_at": "B",
            "author": "Course Student <student@example.invalid>",
            "commits": {
                "A": "notes.txt = 'alpha\\n'",
                "B": "notes.txt += 'beta\\n' (topic)",
                "C": "todo.txt = 'one\\n'",
            },
            "gitignore": ["*.log", "build/"],
            "working_tree_extras": ["debug.log", "build/output.txt", "scratch.tmp"],
        },
        "expected": {
            "guide_test_exit_code": 0,
            "omit_decisive_exit_nonzero": True,
            "ignored_entries": ["build", "debug.log"],
            "ls_ignored_entries": ["build/output.txt", "debug.log"],
            "temp_dir_cleaned": True,
        },
        "actual": {
            "subprocess_check": subprocess_check,
            "guide_state": guide_state,
            "docs_check": docs_check,
        },
        "status": "PASS",
    }

    out_file = WORK_DIR / "results.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("All R11-T008 checks passed.")


if __name__ == "__main__":
    main()
