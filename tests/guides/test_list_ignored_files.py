#!/usr/bin/env python3
"""Focused guide integration test for 'List ignored files.' (git check-ignore *)."""

import argparse
import pathlib
import subprocess
import sys
import tempfile


def run_git(args, cwd=None, check=True):
    """Run a git command and return the CompletedProcess."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
        text=True,
        capture_output=True,
    )


def run_shell(command, cwd=None, check=True):
    """Run a shell command (needed for glob expansion of '*') and return CompletedProcess."""
    return subprocess.run(
        ["sh", "-c", command],
        cwd=cwd,
        check=check,
        text=True,
        capture_output=True,
    )


def setup_fixture_repo(repo_dir):
    """Create the standard three-commit main/topic fixture repository."""
    run_git(["init", "-b", "main", str(repo_dir)])
    run_git(["config", "user.name", "Course Student"], cwd=repo_dir)
    run_git(["config", "user.email", "student@example.invalid"], cwd=repo_dir)

    notes_file = repo_dir / "notes.txt"
    notes_file.write_text("alpha\n", encoding="utf-8")
    run_git(["add", "notes.txt"], cwd=repo_dir)
    run_git(["commit", "-m", "A: create notes.txt"], cwd=repo_dir)
    commit_a = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()

    with notes_file.open("a", encoding="utf-8") as f:
        f.write("beta\n")
    run_git(["add", "notes.txt"], cwd=repo_dir)
    run_git(["commit", "-m", "B: append beta to notes.txt"], cwd=repo_dir)
    run_git(["branch", "topic"], cwd=repo_dir)
    commit_b = run_git(["rev-parse", "topic"], cwd=repo_dir).stdout.strip()

    todo_file = repo_dir / "todo.txt"
    todo_file.write_text("one\n", encoding="utf-8")
    run_git(["add", "todo.txt"], cwd=repo_dir)
    run_git(["commit", "-m", "C: add todo.txt"], cwd=repo_dir)
    commit_c = run_git(["rev-parse", "main"], cwd=repo_dir).stdout.strip()

    assert run_git(["rev-parse", "topic^"], cwd=repo_dir).stdout.strip() == commit_a
    assert run_git(["rev-parse", "main^"], cwd=repo_dir).stdout.strip() == commit_b

    return {
        "commit_a": commit_a,
        "commit_b": commit_b,
        "commit_c": commit_c,
    }


def run_guide_check(omit_decisive=False):
    """Execute the 'List ignored files.' guide in an isolated temporary repo."""
    temp_path_record = None
    with tempfile.TemporaryDirectory() as tmp:
        temp_path_record = pathlib.Path(tmp)
        repo_dir = temp_path_record / "repo"
        commits = setup_fixture_repo(repo_dir)

        # Configure .gitignore and create ignored + non-ignored working tree entries.
        (repo_dir / ".gitignore").write_text("*.log\nbuild/\n", encoding="utf-8")
        (repo_dir / "debug.log").write_text("trace\n", encoding="utf-8")
        build_dir = repo_dir / "build"
        build_dir.mkdir()
        (build_dir / "output.txt").write_text("artifact\n", encoding="utf-8")
        (repo_dir / "scratch.tmp").write_text("temp\n", encoding="utf-8")

        if omit_decisive:
            # Deliberately omit the guide's decisive `git check-ignore *` command.
            ignored_lines = []
            check_ignore_returncode = None
        else:
            res = run_shell("git check-ignore *", cwd=repo_dir, check=True)
            check_ignore_returncode = res.returncode
            ignored_lines = sorted(
                line.strip() for line in res.stdout.splitlines() if line.strip()
            )

        # State fact 1: decisive command exits 0 and reports the ignored entries.
        assert check_ignore_returncode == 0, (
            f"Expected git check-ignore * to exit 0, got {check_ignore_returncode}"
        )
        assert ignored_lines == ["build", "debug.log"], (
            f"Expected ['build', 'debug.log'], got {ignored_lines}"
        )

        # State fact 2: tracked and non-ignored untracked files are excluded.
        for non_ignored in ("notes.txt", "todo.txt", "scratch.tmp"):
            assert non_ignored not in ignored_lines, (
                f"Did not expect {non_ignored} in check-ignore output: {ignored_lines}"
            )

        # State fact 3: git ls-files --others --ignored --exclude-standard agrees.
        ls_ignored = run_git(
            ["ls-files", "--others", "--ignored", "--exclude-standard"],
            cwd=repo_dir,
        )
        ls_ignored_lines = sorted(
            line.strip() for line in ls_ignored.stdout.splitlines() if line.strip()
        )
        assert ls_ignored_lines == ["build/output.txt", "debug.log"], (
            f"Unexpected ls-files ignored output: {ls_ignored_lines}"
        )

        # State fact 4: untracked non-ignored files still show in git status --short.
        status_lines = set(
            run_git(["status", "--short"], cwd=repo_dir).stdout.splitlines()
        )
        assert "?? scratch.tmp" in status_lines, f"Missing scratch.tmp in {status_lines}"
        assert "?? .gitignore" in status_lines, f"Missing .gitignore in {status_lines}"

    assert not temp_path_record.exists(), (
        f"Temporary directory was not cleaned up: {temp_path_record}"
    )

    return {
        "commits": commits,
        "check_ignore_returncode": check_ignore_returncode,
        "ignored_entries": ignored_lines,
        "ls_ignored_entries": ls_ignored_lines,
        "temp_dir_cleaned": not temp_path_record.exists(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--omit-decisive",
        action="store_true",
        help="Deliberately omit `git check-ignore *` to verify the test fails.",
    )
    args = parser.parse_args()
    run_guide_check(omit_decisive=args.omit_decisive)
    print("Guide test 'List ignored files.' passed.")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, subprocess.CalledProcessError) as exc:
        print(f"Guide test failed: {exc}", file=sys.stderr)
        sys.exit(1)
