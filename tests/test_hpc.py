"""Stubbed tests for bin/hpc — no network, no real SSH, no HPC."""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HPC = REPO / "bin" / "hpc"


class HpcCliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.repo = base / "proj"
        self.repo.mkdir()
        self.stub_bin = base / "bin"
        self.stub_bin.mkdir()
        self.home = base / "home"
        self.home.mkdir()
        self.log = base / "ssh.log"
        self.stdin_log = base / "stdin.log"
        (self.stub_bin / "ssh").write_text(textwrap.dedent("""\
            #!/bin/sh
            printf '%s\\n' "$*" >> "$HPC_TEST_LOG"
            if [ -n "${HPC_TEST_STDIN:-}" ]; then
              cat >> "$HPC_TEST_STDIN"
            else
              cat >/dev/null 2>&1 || true
            fi
            case "$*" in
              *"HPCEXEC-STATUS"*)
                printf 'STUB-EXEC-OUTPUT\\n'
                printf '\\nHPCEXEC-STATUS:%s' "${HPC_TEST_EXEC_STATUS:-0}"
                exit 0 ;;
              *"-O check"*)
                [ "${HPC_TEST_DEAD:-0}" = 1 ] && exit 1
                exit 0 ;;
              *"__HPC_SCRATCH__"*) [ -n "${HPC_TEST_SCRATCH:-}" ] && cat "$HPC_TEST_SCRATCH" ;;
              *"__HPC_CLEAN_LIST__"*) [ -n "${HPC_TEST_CLEAN_LIST:-}" ] && cat "$HPC_TEST_CLEAN_LIST" ;;
              *"__HPC_CLEAN_APPLY__"*) [ -n "${HPC_TEST_CLEAN_APPLY:-}" ] && cat "$HPC_TEST_CLEAN_APPLY" ;;
              *"bsub"*) printf 'Job <123> is submitted to queue <gpua100>.\\n' ;;
              *"-json"*) [ -n "${HPC_TEST_BJOBS:-}" ] && cat "$HPC_TEST_BJOBS" ;;
              *"hpc-env.json"*) [ -n "${HPC_TEST_ENV_MANIFEST:-}" ] && cat "$HPC_TEST_ENV_MANIFEST" ;;
              *"uv --version"*) printf 'uv 0.8.0\\nPython 3.12.0\\n' ;;
              *"cat --"*"/projects/"*) [ -n "${HPC_TEST_PROJECT_SECRETS:-}" ] && cat "$HPC_TEST_PROJECT_SECRETS" ;;
              *"cat --"*) [ -n "${HPC_TEST_SECRETS:-}" ] && cat "$HPC_TEST_SECRETS" ;;
              *"bstat"*) printf 'JOBID USER QUEUE JOB_NAME NALLOC STAT\\n' ;;
              *"bjobs"*) [ -n "${HPC_TEST_BJOBS:-}" ] && cat "$HPC_TEST_BJOBS" ;;
              *"%T@"*) [ -n "${HPC_TEST_LOG_STATS:-}" ] && cat "$HPC_TEST_LOG_STATS" ;;
              *"-printf"*) [ -n "${HPC_TEST_LOG_NAMES:-}" ] && cat "$HPC_TEST_LOG_NAMES" ;;
              *"tail -F"*|*"tail -n"*) printf 'STUB-TAIL-OUTPUT\\n' ;;
              *"tmux"*) printf 'STUB-INTERACTIVE-OUTPUT\\n' ;;
              *"bpeek"*) printf 'STUB-BPEEK-OUTPUT\\n' ;;
              *"stat -c %a"*) printf '600\\n' ;;
              *"printf"*) printf 'tester\\n/home/tester\\n' ;;
            esac
            if [ "${HPC_TEST_ROOT_RO:-0}" = 1 ]; then
              case "$*" in *mktemp*) exit 1 ;; esac
            fi
            [ "${HPC_TEST_STALE:-0}" = 1 ] && exit 255
            exit 0
            """))
        (self.stub_bin / "ssh").chmod(0o755)
        (self.stub_bin / "rsync").write_text(
            '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$HPC_TEST_LOG"\n')
        (self.stub_bin / "rsync").chmod(0o755)
        self.config = base / "config.ini"
        self.config.write_text("[hpc]\nhost = test\nremote_root = /work3/{user}/hpc/{repo}\n")
        self.env_manifest = base / "env-manifest.json"
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "test")
        (self.repo / "job.lsf").write_text(textwrap.dedent("""\
            #BSUB -q gpua100
            #BSUB -J {{JOB_NAME}}
            cd "{{CODE_DIR}}"
            echo "sha={{SHA}} run={{RUN_DIR}}"
            """))
        (self.repo / "train.py").write_text("print('hi')\n")
        (self.repo / "uv.lock").write_text("version = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.write_env_manifest()

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def env_input_sha(self, prefix: str = "") -> str:
        material = ""
        base = self.repo / prefix if prefix else self.repo
        for name in ("pyproject.toml", "uv.lock", ".python-version", "uv.toml"):
            path = base / name
            if path.is_file():
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                material += f"{name}\0{digest}\n"
        return hashlib.sha256(material.encode()).hexdigest()

    def write_env_manifest(self, lock_sha: str | None = None,
                           venv: str = "/work3/tester/hpc/venvs/proj",
                           prefix: str = "") -> None:
        base = self.repo / prefix if prefix else self.repo
        lock_sha = lock_sha or hashlib.sha256(
            (base / "uv.lock").read_bytes()).hexdigest()
        self.env_manifest.write_text(json.dumps({
            "input_sha256": self.env_input_sha(prefix),
            "lock_sha256": lock_sha,
            "sha": "deadbeef",
            "venv": venv,
            "synced_at": "2026-10-22T00:00:00+00:00",
            "uv_version": "uv 0.8.0",
            "python_version": "Python 3.12.0",
        }))

    def write_job(self, content: str) -> None:
        (self.repo / "job.lsf").write_text(textwrap.dedent(content))
        self.git("add", "job.lsf")
        self.git("commit", "-qm", "job")

    def add_subproject(self, name: str = "sub") -> Path:
        sub = self.repo / name
        sub.mkdir(parents=True, exist_ok=True)
        (sub / "pyproject.toml").write_text('[project]\nname = "subproj"\n')
        (sub / "uv.lock").write_text("version = 1\n")
        (sub / ".python-version").write_text("3.12\n")
        (sub / "job.lsf").write_text(textwrap.dedent(f"""\
            #BSUB -q p1
            #BSUB -J {{{{JOB_NAME}}}}
            cd "{{{{CODE_DIR}}}}/{name}"
            echo "sha={{{{SHA}}}}"
            echo "venv={{{{VENV}}}}"
            """))
        self.git("add", ".")
        self.git("commit", "-qm", "subproject")
        return sub

    def clean_fixture(self, entries: list[tuple[float, int, int, str]],
                      unsized: list[tuple[float, str]] | None = None) -> Path:
        lines = ["__HPC_CLEAN_LIST__"]
        for mtime, total, code, path in entries:
            lines.append(f"ENTRY\t{mtime}\t{path}")
            lines.append(f"SIZE\t{total}\t{path}")
            lines.append(f"CODE\t{code}\t{path}/code")
        for mtime, path in unsized or []:
            lines.append(f"ENTRY\t{mtime}\t{path}")
        fixture = Path(self.tmp.name) / "clean-list.txt"
        fixture.write_text("\n".join(lines) + "\n")
        return fixture

    def add_ledger(self, job_id: int = 123, submitted_at: str | None = None,
                   run_dir: str | None = None, host: str | None = None) -> None:
        path = self.repo / ".git" / "hpc" / "jobs.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "job_id": job_id,
            "run_id": f"20260101T000000Z-{job_id}",
            "run_dir": run_dir or f"/work3/tester/hpc/proj/jobs/20260101T000000Z-{job_id}",
        }
        if submitted_at:
            entry["submitted_at"] = submitted_at
        if host:
            entry["host"] = host
        path.write_text(json.dumps(entry) + "\n")

    def hpc_env(self, extra_env: dict[str, str] | None = None) -> dict[str, str]:
        env = os.environ.copy()
        env.update({
            "HPC_CONFIG": str(self.config),
            "HPC_NO_OPEN": "1",
            "HPC_TEST_LOG": str(self.log),
            "HPC_TEST_STDIN": str(self.stdin_log),
            "HPC_TEST_ENV_MANIFEST": str(self.env_manifest),
            "HOME": str(self.home),
            "PATH": f"{self.stub_bin}{os.pathsep}{env['PATH']}",
        })
        env.update(extra_env or {})
        return env

    def hpc(self, *args: str, extra_env: dict[str, str] | None = None,
            cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HPC), *args], cwd=cwd or self.repo,
                              env=self.hpc_env(extra_env), text=True,
                              capture_output=True)

    def test_dirty_tree_is_refused(self) -> None:
        (self.repo / "train.py").write_text("print('changed')\n")
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dirty", result.stderr)

    def test_submit_ships_snapshot_and_records_job(self) -> None:
        result = self.hpc("submit", "job.lsf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("submitted job 123", result.stdout)
        ledger = self.repo / ".git" / "hpc" / "jobs.jsonl"
        entry = json.loads(ledger.read_text().strip())
        self.assertEqual(entry["job_id"], 123)
        self.assertEqual(entry["queue"], "gpua100")
        self.assertIn(entry["branch"], {"main", "master"})
        self.assertIn("/work3/tester/hpc/proj/jobs/", entry["run_dir"])
        self.assertEqual(entry["venv"], "/work3/tester/hpc/venvs/proj")
        self.assertEqual(entry["lock_sha256"],
                         hashlib.sha256((self.repo / "uv.lock").read_bytes()).hexdigest())
        self.assertEqual(entry["env_input_sha256"], self.env_input_sha())
        self.assertEqual(entry["env_synced_at"], "2026-10-22T00:00:00+00:00")
        self.assertEqual(entry["uv_version"], "uv 0.8.0")
        self.assertEqual(entry["python_version"], "Python 3.12.0")
        self.assertEqual(entry["host"], "test")
        log = self.log.read_text()
        self.assertIn("tar -xzf", log)
        self.assertIn("bsub", log)

    def test_submit_subdirectory_project_uses_own_venv(self) -> None:
        self.add_subproject("sub")
        result = self.hpc("submit", "sub/job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/work3/<user>/hpc/venvs/proj-sub", result.stdout)
        self.assertIn('/code/sub"', result.stdout)

    def test_submit_subdirectory_project_records_project(self) -> None:
        self.add_subproject("sub")
        self.write_env_manifest(venv="/work3/tester/hpc/venvs/proj-sub",
                                prefix="sub")
        result = self.hpc("submit", "sub/job.lsf")
        self.assertEqual(result.returncode, 0, result.stderr)
        entry = json.loads(
            (self.repo / ".git" / "hpc" / "jobs.jsonl").read_text().strip())
        self.assertEqual(entry["project"], "sub")
        self.assertTrue(entry["venv"].endswith("/proj-sub"))

    def test_sync_env_uses_subdirectory_project(self) -> None:
        self.add_subproject("sub")
        result = self.hpc("sync-env", "--project-root", "sub")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/proj-sub", result.stdout)
        log = self.log.read_text()
        self.assertIn('cd "$1/$2"', log)
        self.assertIn("proj-sub", log)

    def test_doctor_uses_subdirectory_project(self) -> None:
        self.add_subproject("sub")
        self.write_env_manifest(venv="/work3/tester/hpc/venvs/proj-sub",
                                prefix="sub")
        result = self.hpc("doctor", "--project-root", "sub")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("proj-sub", result.stdout)

    def test_dry_run_needs_no_ssh_and_renders_placeholders(self) -> None:
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("{{CODE_DIR}}", result.stdout)
        self.assertIn("/work3/<user>/hpc/proj/jobs/", result.stdout)
        self.assertIn("sha=", result.stdout)
        self.assertFalse((self.repo / ".git" / "hpc" / "jobs.jsonl").exists())
        self.assertFalse(self.log.exists())

    def test_stage_ships_head_and_points_current(self) -> None:
        result = self.hpc("stage")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/work3/tester/hpc/proj/interactive/", result.stdout)
        log = self.log.read_text()
        self.assertIn("tar -xzf", log)
        self.assertIn("ln -sfn", log)

    def exec_env(self, **extra: str) -> dict[str, str]:
        return {"HPC_EXEC_POLL": "0", **extra}

    def test_exec_streams_output_and_propagates_success(self) -> None:
        result = self.hpc("exec", "--", "python", "-c", "print(1)",
                          extra_env=self.exec_env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-EXEC-OUTPUT", result.stdout)
        stdin = self.stdin_log.read_text()
        self.assertIn("bsub -I -q hpcint -n 4", stdin)
        self.assertNotIn("-W", stdin)
        self.assertNotIn("-Is", stdin)
        self.assertIn("exec python -c 'print(1)'", stdin)
        self.assertIn("TERM:-xterm-256color", stdin)
        self.assertIn('.local/bin:$PATH', stdin)
        self.assertIn("UV_CACHE_DIR=/work3/tester/.cache/uv", stdin)

    def test_exec_propagates_nonzero_exit(self) -> None:
        result = self.hpc("exec", "--", "false",
                          extra_env=self.exec_env(HPC_TEST_EXEC_STATUS="3"))
        self.assertEqual(result.returncode, 3)

    def test_exec_batch_queue_gets_walltime(self) -> None:
        result = self.hpc("exec", "-q", "hpc", "--timeout", "20m", "--", "true",
                          extra_env=self.exec_env())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("-W 21", self.stdin_log.read_text())

    def test_exec_refuses_interactive_gpu_queues(self) -> None:
        for queue in ("gpua100i", "p1i"):
            with self.subTest(queue=queue):
                result = self.hpc("exec", "-q", queue, "--timeout", "20m", "--", "true",
                                  extra_env=self.exec_env())
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"refusing hpc exec on interactive GPU queue '{queue}'",
                              result.stderr)
                self.assertIn("hpc submit", result.stderr)
                self.assertIn("hpc gpu", result.stderr)
                self.assertIn("p1", result.stderr)
                if queue == "gpua100i":
                    self.assertIn("a100sh", result.stderr)
                self.assertFalse(self.log.exists())

    def test_exec_defaults_silence_lsf_warnings(self) -> None:
        result = self.hpc("exec", "--", "true", extra_env=self.exec_env())
        stdin = self.stdin_log.read_text()
        self.assertIn("rusage[mem=2GB]", stdin)
        self.assertIn("span[hosts=1]", stdin)
        self.assertIn("4 slot(s) x 2.0 GB", result.stderr)

    def test_exec_explicit_rusage_replaces_default(self) -> None:
        self.hpc("exec", "-R", "rusage[mem=1GB]", "--", "true", extra_env=self.exec_env())
        stdin = self.stdin_log.read_text()
        self.assertNotIn("mem=2GB", stdin)
        self.assertIn("span[hosts=1]", stdin)

    def test_exec_prints_resource_summary(self) -> None:
        result = self.hpc("exec", "-n", "2", "-R", "rusage[mem=4GB]", "--", "true",
                          extra_env=self.exec_env())
        self.assertIn("2 slot(s) x 4.0 GB", result.stderr)

    def test_exec_times_out_and_cleans_up(self) -> None:
        result = self.hpc("exec", "--timeout", "0s", "--", "sleep", "9",
                          extra_env=self.exec_env(HPC_TEST_EXEC_STATUS="-"))
        self.assertEqual(result.returncode, 124)
        self.assertIn("bkill", self.log.read_text())

    def test_exec_rejects_bad_queue_and_empty_command(self) -> None:
        bad = self.hpc("exec", "-q", "a\nb", "--", "true")
        self.assertNotEqual(bad.returncode, 0)
        empty = self.hpc("exec")
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("no command", empty.stderr)

    def test_stage_refuses_dirty_tree(self) -> None:
        (self.repo / "train.py").write_text("print('changed')\n")
        result = self.hpc("stage")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dirty", result.stderr)

    def test_queue_override(self) -> None:
        result = self.hpc("submit", "job.lsf", "--queue", "p1", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("#BSUB -q p1", result.stdout)
        self.assertIn("overrides script queue gpua100", result.stderr)

    def test_queue_newline_injection_is_refused(self) -> None:
        result = self.hpc("submit", "job.lsf", "--queue", "p1\n#BSUB -q evil")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid queue", result.stderr)
        self.assertNotIn("#BSUB -q evil", result.stdout)
        self.assertFalse(self.log.exists())

    def test_submit_refuses_interactive_gpu_queue_scripts(self) -> None:
        for queue in ("gpua100i", "p1i"):
            with self.subTest(queue=queue):
                self.write_job(f"""\
                    #BSUB -q {queue}
                    #BSUB -J {{JOB_NAME}}
                    echo "sha={{{{SHA}}}}"
                    """)
                result = self.hpc("submit", "job.lsf")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"refusing hpc submit on interactive GPU queue '{queue}'",
                              result.stderr)
                self.assertIn("hpc submit", result.stderr)
                if queue == "gpua100i":
                    self.assertIn("a100sh", result.stderr)
                self.assertFalse(self.log.exists())

    def test_submit_refuses_interactive_gpu_queue_override(self) -> None:
        for queue in ("gpua100i", "p1i"):
            with self.subTest(queue=queue):
                result = self.hpc("submit", "job.lsf", "--queue", queue, "--dry-run")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"refusing hpc submit on interactive GPU queue '{queue}'",
                              result.stderr)
                self.assertFalse(self.log.exists())

    def test_invalid_job_names_are_refused(self) -> None:
        for name in ("bad name", "bad\nname", "bad;name", "bad$(id)"):
            with self.subTest(name=name):
                result = self.hpc("submit", "job.lsf", "--name", name)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid job name", result.stderr)
                self.assertFalse(self.log.exists())

    def test_array_job_name_is_accepted(self) -> None:
        result = self.hpc("submit", "job.lsf", "--name", "sweep[1-3]%2",
                          "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("#BSUB -J sweep[1-3]%2", result.stdout)

    def test_uncapped_array_is_refused(self) -> None:
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J "sweep[1-3]"
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("uncapped array", result.stderr)
        self.assertIn("--allow-uncapped", result.stderr)
        self.assertFalse(self.log.exists())

    def test_uncapped_array_dry_run_warns(self) -> None:
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J "sweep[1-3]"
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("uncapped array", result.stderr)

    def test_capped_array_is_accepted(self) -> None:
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J "sweep[1-3]%2"
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("uncapped array", result.stderr)

    def test_dry_run_reports_effective_memory(self) -> None:
        """`rusage[mem]` is per slot; the product must be visible at submit time."""
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J sized
            #BSUB -n 2
            #BSUB -R "rusage[mem=20GB]"
            #BSUB -M 21GB
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 slot(s) x 20.0 GB rusage = 40.0 GB", result.stderr)
        self.assertIn("-M 21.0 GB per process", result.stderr)
        self.assertNotIn("warning: this reserves", result.stderr)

    def test_memory_limit_at_five_percent_is_allowed(self) -> None:
        """The esub accepts `-M` up to 5% above rusage (20GB -> 21GB)."""
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J boundary
            #BSUB -n 1
            #BSUB -R "rusage[mem=20GB]"
            #BSUB -M 21GB
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_memory_limit_above_five_percent_is_refused(self) -> None:
        """16GB -> 17GB is 6.25%, which the site esub rejects."""
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J overlimit
            #BSUB -n 1
            #BSUB -R "rusage[mem=16GB]"
            #BSUB -M 17GB
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exceeds the per-slot rusage request", result.stderr)
        self.assertIn("5%", result.stderr)
        self.assertFalse(self.log.exists())

    def test_memory_limit_far_above_usage_is_refused(self) -> None:
        """The site esub aborts; fail locally with the arithmetic instead."""
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J overlimit
            #BSUB -n 8
            #BSUB -R "rusage[mem=6GB]"
            #BSUB -M 12GB
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exceeds the per-slot rusage request", result.stderr)
        self.assertFalse(self.log.exists())

    def test_oversized_total_memory_is_flagged(self) -> None:
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J oversized
            #BSUB -n 8
            #BSUB -R "rusage[mem=48GB]"
            #BSUB -M 49GB
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("384.0 GB of host memory", result.stderr)
        self.assertIn("rusage[mem] is charged per slot", result.stderr)

    def test_secrets_without_set_a_is_refused(self) -> None:
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J secrets
            [ -f "{{SECRETS}}" ] && . "{{SECRETS}}"
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("without 'set -a'", result.stderr)
        self.assertFalse(self.log.exists())

    def test_secrets_with_set_a_is_accepted(self) -> None:
        self.write_job("""\
            #BSUB -q gpua100
            #BSUB -J secrets
            set -a
            [ -f "{{SECRETS}}" ] && . "{{SECRETS}}"
            set +a
            echo "sha={{SHA}}"
            """)
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("without 'set -a'", result.stderr)

    def status_jobs(self, include_hosts: bool = False) -> Path:
        records = [
            {
                "JOBID": "123",
                "JOBINDEX": "4",
                "STAT": "RUN",
                "QUEUE": "p1",
                "JOB_NAME": "exp[4]",
                "SUBMIT_TIME": "Oct 22 09:13:41 2026",
                "START_TIME": "Oct 22 09:14:00 2026",
                "RUN_TIME": "00:10:00",
                "EXEC_HOST": "node1",
                "FROM_HOST": "login9",
            },
            {
                "JOBID": "123",
                "JOBINDEX": "5",
                "STAT": "PEND",
                "QUEUE": "p1",
                "JOB_NAME": "exp[5]",
                "SUBMIT_TIME": "Oct 22 09:13:41 2026",
                "START_TIME": "",
                "RUN_TIME": "00:00:00",
                "EXEC_HOST": "",
                "FROM_HOST": "login9",
            },
        ]
        if not include_hosts:
            for record in records:
                record.pop("EXEC_HOST", None)
                record.pop("FROM_HOST", None)
        path = Path(self.tmp.name) / "bjobs.json"
        path.write_text(json.dumps({"COMMAND": "bjobs", "JOBS": 2, "RECORDS": records}))
        return path

    def test_status_no_id_lists_all_jobs(self) -> None:
        bjobs = self.status_jobs()
        result = self.hpc("status", extra_env={"HPC_TEST_BJOBS": str(bjobs)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("bjobs", self.log.read_text())
        self.assertIn("-json", self.log.read_text())
        self.assertIn("JOBID", result.stdout)
        self.assertIn("START_TIME", result.stdout)
        self.assertIn("ELAPSED", result.stdout)
        self.assertIn("123[4]", result.stdout)
        self.assertIn("Oct 22 09:14:00 2026", result.stdout)
        self.assertIn("00:10:00", result.stdout)
        self.assertIn("123[5]", result.stdout)
        self.assertNotIn("USER", result.stdout)
        self.assertNotIn("FROM_HOST", result.stdout)
        self.assertNotIn("EXEC_HOST", result.stdout)

    def test_status_hosts_adds_debug_columns(self) -> None:
        bjobs = self.status_jobs(include_hosts=True)
        result = self.hpc("status", "--hosts", extra_env={"HPC_TEST_BJOBS": str(bjobs)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("EXEC_HOST", result.stdout)
        self.assertIn("FROM_HOST", result.stdout)
        self.assertIn("node1", result.stdout)
        self.assertIn("login9", result.stdout)

    def test_status_id_formats_job(self) -> None:
        bjobs = self.status_jobs()
        result = self.hpc("status", "123", extra_env={"HPC_TEST_BJOBS": str(bjobs)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('bjobs -o', self.log.read_text())
        self.assertIn("hpc 123", self.log.read_text())
        self.assertIn("123[4]", result.stdout)
        self.assertIn("ELAPSED", result.stdout)

    def test_status_detail_uses_bstat(self) -> None:
        result = self.hpc("status", "123", "--detail")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.log.read_text()
        self.assertIn('bstat "$1"', log)
        self.assertIn("123", log)

    def test_status_detail_requests_pending_reasons(self) -> None:
        self.hpc("status", "123", "--detail")
        self.assertIn("bjobs -p -w", self.log.read_text())

    def test_cancel_kills_job_and_marks_ledger(self) -> None:
        self.assertEqual(self.hpc("submit", "job.lsf").returncode, 0)
        result = self.hpc("cancel", "123")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('bkill "$1"', self.log.read_text())
        ledger = (self.repo / ".git" / "hpc" / "jobs.jsonl").read_text().splitlines()
        self.assertIn("cancelled_at", json.loads(ledger[-1]))

    def test_cancel_rejects_non_numeric_id(self) -> None:
        self.assertNotEqual(self.hpc("cancel", "1; rm -rf").returncode, 0)

    def test_status_json_error_record_fails(self) -> None:
        bjobs = Path(self.tmp.name) / "bjobs-error.json"
        bjobs.write_text(json.dumps({"RECORDS": [
            {"JOBID": "999", "ERROR": "Job <999> is not found"}]}))
        result = self.hpc("status", "999", extra_env={"HPC_TEST_BJOBS": str(bjobs)})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Job <999> is not found", result.stderr)
        self.assertNotIn("JOBID", result.stdout)

    def test_status_json_emits_machine_readable_records(self) -> None:
        bjobs = self.status_jobs()
        result = self.hpc("status", "--json",
                          extra_env={"HPC_TEST_BJOBS": str(bjobs)})
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["host"], "test")
        self.assertIn("generated_at", payload)
        self.assertEqual(payload["records"][0]["key"], "123[4]")
        self.assertEqual(payload["records"][0]["elapsed_seconds"], 600)
        self.assertEqual(payload["records"][1]["stat"], "PEND")

    def test_status_json_never_prompts_without_master(self) -> None:
        result = self.hpc("status", "--json", extra_env={"HPC_TEST_DEAD": "1"})
        self.assertEqual(result.returncode, 2, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "auth")
        self.assertNotIn("bjobs", self.log.read_text())
        self.assertNotIn("Terminal", result.stderr)

    def test_status_json_rejects_detail(self) -> None:
        result = self.hpc("status", "123", "--json", "--detail")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--json cannot be combined with --detail", result.stderr)


    def test_pull_skips_code_by_default(self) -> None:
        self.add_ledger()
        result = self.hpc("pull", "123")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--exclude=/code/", self.log.read_text())
        self.assertIn("excluded code/", result.stderr)

    def test_pull_include_code_keeps_snapshot(self) -> None:
        self.add_ledger()
        result = self.hpc("pull", "123", "--include-code")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("--exclude=/code/", self.log.read_text())
        self.assertNotIn("excluded code/", result.stderr)

    def test_pull_rejects_whitespace_in_run_dir(self) -> None:
        self.add_ledger(run_dir="/work3/tester/hpc/proj/jobs/bad dir")
        result = self.hpc("pull", "123")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("contains whitespace", result.stderr)
        self.assertFalse(self.log.exists())

    def test_logs_array_index_selects_one_element(self) -> None:
        self.add_ledger()
        names = Path(self.tmp.name) / "log-names"
        names.write_text(
            "123-load-1.out\n"
            "123-load-1.err\n"
            "123-load-2.out\n"
            "124-load-1.out\n")
        result = self.hpc("logs", "123", "--index", "1",
                          extra_env={"HPC_TEST_LOG_NAMES": str(names)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("123-load-1.out", result.stderr)
        self.assertIn("123-load-1.err", result.stderr)
        self.assertNotIn("123-load-2.out", result.stderr)

    def test_logs_prints_tail_output(self) -> None:
        self.add_ledger()
        names = Path(self.tmp.name) / "log-names"
        names.write_text("123.out\n123.err\n")
        result = self.hpc("logs", "123",
                          extra_env={"HPC_TEST_LOG_NAMES": str(names)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-TAIL-OUTPUT", result.stdout)

    def test_logs_follow_streams_tail_output(self) -> None:
        self.add_ledger()
        names = Path(self.tmp.name) / "log-names"
        names.write_text("123.out\n")
        result = self.hpc("logs", "123", "-f",
                          extra_env={"HPC_TEST_LOG_NAMES": str(names)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-TAIL-OUTPUT", result.stdout)

    def test_logs_without_ledger_uses_visible_bpeek(self) -> None:
        result = self.hpc("logs", "123")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-BPEEK-OUTPUT", result.stdout)

    def test_logs_outside_repo_uses_visible_bpeek(self) -> None:
        result = self.hpc("logs", "123", cwd=Path(self.tmp.name))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-BPEEK-OUTPUT", result.stdout)

    def test_logs_use_recorded_host(self) -> None:
        """A job submitted to another host must be read there, with a warning."""
        self.add_ledger(host="other")
        names = Path(self.tmp.name) / "log-names"
        names.write_text("123.out\n")
        result = self.hpc("logs", "123",
                          extra_env={"HPC_TEST_LOG_NAMES": str(names)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("was submitted to 'other'", result.stderr)
        self.assertIn("other", self.log.read_text())

    def test_pull_uses_recorded_host(self) -> None:
        self.add_ledger(host="other")
        destination = Path(self.tmp.name) / "pull"
        result = self.hpc("pull", "123", "--dest", str(destination))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("was submitted to 'other'", result.stderr)
        self.assertIn("other:", self.log.read_text())

    def test_doctor_checks_remote_root_is_writable(self) -> None:
        result = self.hpc("doctor", extra_env={"HPC_TEST_ROOT_RO": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAIL", result.stdout)
        self.assertIn("remote root", result.stdout)

    def test_logs_missing_is_actionable(self) -> None:
        self.add_ledger()
        result = self.hpc("logs", "123")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("may still be starting", result.stderr)
        self.assertIn("hpc status 123", result.stderr)

    def test_shell_attaches_terminal(self) -> None:
        result = self.hpc("shell")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-INTERACTIVE-OUTPUT", result.stdout)
        self.assertIn("-t test", self.log.read_text())

    def test_gpu_attaches_terminal(self) -> None:
        result = self.hpc("gpu", "a100")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("STUB-INTERACTIVE-OUTPUT", result.stdout)

    def test_watch_emits_terminal_failure_once(self) -> None:
        self.add_ledger()
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        header = "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
        bjobs.write_text(header + "123 tester RUN p1 host exec job now\n")
        env = {"HPC_TEST_BJOBS": str(bjobs)}
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.repo / ".git" / "hpc" / "events.jsonl"
        self.assertFalse(events.exists())

        bjobs.write_text(header + "123 tester EXIT p1 host exec job now\n")
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = events.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["event"], "failed")

        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(events.read_text().splitlines()), 1)

    def test_watch_emits_kill_failure_once(self) -> None:
        self.add_ledger()
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123 tester KILL p1 host exec job now\n")
        env = {"HPC_TEST_BJOBS": str(bjobs)}
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.repo / ".git" / "hpc" / "events.jsonl"
        event = json.loads(events.read_text().splitlines()[0])
        self.assertEqual(event["event"], "failed")
        self.assertEqual(event["status"], "KILL")
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(events.read_text().splitlines()), 1)

    def test_watch_mixed_array_failure_detail(self) -> None:
        self.add_ledger()
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123[1] tester RUN p1 host exec job now\n"
            "123[2] tester KILL p1 host exec job now\n")
        env = {"HPC_TEST_BJOBS": str(bjobs)}
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.repo / ".git" / "hpc" / "events.jsonl"
        event = json.loads(events.read_text().splitlines()[0])
        self.assertEqual(event["event"], "failed")
        self.assertEqual(event["status"], "KILL")
        self.assertIn("1/2 array elements failed", event["detail"])
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(events.read_text().splitlines()), 1)

        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123[1] tester DONE p1 host exec job now\n"
            "123[2] tester KILL p1 host exec job now\n")
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(events.read_text().splitlines()), 1)

    def test_watch_emits_unknown_once(self) -> None:
        self.add_ledger()
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123 tester UNKWN p1 host exec job now\n")
        env = {"HPC_TEST_BJOBS": str(bjobs)}
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.repo / ".git" / "hpc" / "events.jsonl"
        event = json.loads(events.read_text().splitlines()[0])
        self.assertEqual(event["event"], "unknown")
        self.assertEqual(event["status"], "UNKWN")
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(events.read_text().splitlines()), 1)

        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123 tester DONE p1 host exec job now\n")
        result = self.hpc("watch", "--once", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(events.read_text().splitlines()[1])["event"],
                         "completed")

    def test_watch_stall_emits_once(self) -> None:
        self.add_ledger()
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123 tester RUN p1 host exec job now\n")
        stats = Path(self.tmp.name) / "log-stats.txt"
        stats.write_text(f"{int(time.time()) - 3600} 42\n")
        env = {"HPC_TEST_BJOBS": str(bjobs), "HPC_TEST_LOG_STATS": str(stats)}
        result = self.hpc("watch", "--once", "--stall-minutes", "30", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.repo / ".git" / "hpc" / "events.jsonl"
        lines = events.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["event"], "stalled")

        result = self.hpc("watch", "--once", "--stall-minutes", "30", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(events.read_text().splitlines()), 1)

    def test_watch_picks_up_job_added_after_start(self) -> None:
        """A ledger row added while the watcher runs must be monitored."""
        self.add_ledger(123)
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        header = "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
        bjobs.write_text(header + "123 tester RUN p1 host exec job now\n")
        env = self.hpc_env({"HPC_TEST_BJOBS": str(bjobs)})
        proc = subprocess.Popen(
            [sys.executable, str(HPC), "watch", "--interval", "1"],
            cwd=self.repo, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.0)
            ledger = self.repo / ".git" / "hpc" / "jobs.jsonl"
            with ledger.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "job_id": 124,
                    "run_id": "20260101T000000Z-124",
                    "run_dir": "/work3/tester/hpc/proj/jobs/20260101T000000Z-124",
                }) + "\n")
            bjobs.write_text(
                header
                + "123 tester RUN p1 host exec job now\n"
                + "124 tester EXIT p1 host exec job now\n")
            events = self.repo / ".git" / "hpc" / "events.jsonl"
            deadline = time.time() + 10
            found = False
            while time.time() < deadline and not found:
                if events.exists():
                    for line in events.read_text().splitlines():
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if event.get("job_id") == 124 and event.get("event") == "failed":
                            found = True
                            break
                if not found:
                    time.sleep(0.2)
            self.assertTrue(found, "watcher did not pick up job 124")
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def test_second_watcher_is_refused(self) -> None:
        self.add_ledger()
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123 tester RUN p1 host exec job now\n")
        env = self.hpc_env({"HPC_TEST_BJOBS": str(bjobs)})
        proc = subprocess.Popen(
            [sys.executable, str(HPC), "watch", "--interval", "1"],
            cwd=self.repo, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.0)
            result = self.hpc("watch", "--once", extra_env={"HPC_TEST_BJOBS": str(bjobs)})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("another watcher is running", result.stderr)
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def test_watch_recovers_from_corrupt_state(self) -> None:
        self.add_ledger()
        state = self.repo / ".git" / "hpc" / "watch-state.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{not valid json")
        bjobs = Path(self.tmp.name) / "bjobs.txt"
        bjobs.write_text(
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123 tester RUN p1 host exec job now\n")
        result = self.hpc("watch", "--once",
                          extra_env={"HPC_TEST_BJOBS": str(bjobs)})
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads(state.read_text())
        self.assertEqual(saved["jobs"]["123"]["status"], "RUN")

    def test_scratch_reports_pressure_consumers_and_files(self) -> None:
        now = int(time.time())
        fixture = textwrap.dedent(f"""\
            __HPC_SCRATCH__
            ROOT\t/work3/tester
            DF
            beegfs_nodev 1000000000000 900000000000 100000000000 90% /work3
            DU
            97710505984\t/work3/tester/hf
            5368709120\t/work3/tester/hpc
            103079215104\t/work3/tester
            KIT
            4294967296\t/work3/tester/hpc/proj
            1073741824\t/work3/tester/hpc/proj/jobs
            FILES
            {now}\t3221225472\t/work3/tester/big.bin
            END
            ROOT\t/dtu/p1/tester
            DF
            fs 60000000000000 36000000000000 24000000000000 60% /dtu/p1
            DU
            92341796864\t/dtu/p1/tester/patientsim-scratch
            92341796864\t/dtu/p1/tester
            KIT
            FILES
            END
            QUOTA_WORK3
            Lenovo (NVMEs, storagepool 6):
                  name | id || used | hard || used | hard
            --------------|------||------------|------------||---------|---------
                     tester|217776||  286.21 GiB|  300.00 GiB||   691640| 20000000
            QUOTA_P1
            You are using 86.0G of 500G quota
            """)
        fixture_path = Path(self.tmp.name) / "scratch.txt"
        fixture_path.write_text(fixture)
        result = self.hpc("scratch",
                          extra_env={"HPC_TEST_SCRATCH": str(fixture_path)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/work3/tester", result.stdout)
        self.assertIn("91.0 GiB", result.stdout)
        self.assertIn("(95%) CRITICAL", result.stdout)
        self.assertIn("kit projects:", result.stdout)
        self.assertIn("/work3/tester/hpc/proj", result.stdout)
        self.assertIn("jobs/", result.stdout)
        self.assertIn("big.bin", result.stdout)
        self.assertIn("[review]", result.stdout)
        self.assertIn("86.0 GiB / 500.0 GiB", result.stdout)
        self.assertIn("(17%) ok", result.stdout)

    def test_scratch_json(self) -> None:
        fixture = textwrap.dedent("""\
            __HPC_SCRATCH__
            ROOT\t/work3/tester
            DF
            fs 100 90 10 90% /work3
            DU
            90\t/work3/tester/hf
            KIT
            FILES
            END
            QUOTA_WORK3
            QUOTA_P1
            """)
        fixture_path = Path(self.tmp.name) / "scratch.txt"
        fixture_path.write_text(fixture)
        result = self.hpc("scratch", "--json",
                          extra_env={"HPC_TEST_SCRATCH": str(fixture_path)})
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["roots"][0]["path"], "/work3/tester")
        self.assertEqual(data["roots"][0]["du"][0]["bytes"], 90)
        self.assertEqual(data["roots"][0]["df"]["size"], 100)

    def test_clean_dry_run_keeps_newest(self) -> None:
        now = int(time.time())
        gib = 1024 ** 3
        base = "/work3/tester/hpc/proj"
        fixture = self.clean_fixture([
            (now - 30 * 86400, 10 * gib, 2 * gib,
             f"{base}/jobs/20261001T000000Z-aaaaaaaa"),
            (now - 60 * 86400, 20 * gib, 5 * gib,
             f"{base}/jobs/20260901T000000Z-bbbbbbbb"),
            (now - 1 * 86400, 1 * gib, 1 * gib,
             f"{base}/jobs/20261202T000000Z-cccccccc"),
            (now - 40 * 86400, 3 * gib, 0,
             f"{base}/interactive/20261020T000000Z-dddddddd"),
            (now - 40 * 86400, 4 * gib, 0,
             f"{base}/env/20261020T000000Z-eeeeeeee"),
        ])
        result = self.hpc("clean", "--keep", "0", "--older-than", "14",
                          extra_env={"HPC_TEST_CLEAN_LIST": str(fixture)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("delete code/", result.stdout)
        self.assertIn("delete run dir", result.stdout)
        self.assertIn("14.0 GiB reclaimable", result.stdout)
        self.assertNotIn("cccccccc", result.stdout)
        self.assertNotIn("rm -rf", self.log.read_text())

    def test_clean_apply_jobs_deletes_code_only(self) -> None:
        now = int(time.time())
        base = "/work3/tester/hpc/proj"
        old = f"{base}/jobs/20261001T000000Z-aaaaaaaa"
        fixture = self.clean_fixture([
            (now - 30 * 86400, 10 * 1024 ** 3, 2 * 1024 ** 3, old),
        ])
        result = self.hpc("clean", "--keep", "0", "--older-than", "14",
                          "--apply",
                          extra_env={"HPC_TEST_CLEAN_LIST": str(fixture)})
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.log.read_text()
        self.assertIn(f"rm -rf -- {old}/code", log)
        self.assertNotIn(f"rm -rf -- {old} &&", log)

    def test_clean_whole_deletes_run_dir(self) -> None:
        now = int(time.time())
        base = "/work3/tester/hpc/proj"
        old = f"{base}/jobs/20261001T000000Z-aaaaaaaa"
        fixture = self.clean_fixture([
            (now - 30 * 86400, 10 * 1024 ** 3, 2 * 1024 ** 3, old),
        ])
        result = self.hpc("clean", "--keep", "0", "--older-than", "14",
                          "--whole", "--apply",
                          extra_env={"HPC_TEST_CLEAN_LIST": str(fixture)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"rm -rf -- {old} &&", self.log.read_text())

    def test_clean_skips_unsafe_and_active_entries(self) -> None:
        now = int(time.time())
        gib = 1024 ** 3
        base = "/work3/tester/hpc/proj"
        self.add_ledger(123)
        fixture = self.clean_fixture([
            (now - 40 * 86400, gib, gib, "/tmp/evil/jobs/20260101T000000Z-x"),
            (now - 40 * 86400, gib, gib, f"{base}/jobs/20260101T000000Z-123"),
        ])
        result = self.hpc("clean", "--keep", "0", "--older-than", "14",
                          extra_env={"HPC_TEST_CLEAN_LIST": str(fixture)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("evil", result.stdout)
        self.assertNotIn("20260101T000000Z-123", result.stdout)

    def test_clean_reports_unsized_entries(self) -> None:
        now = int(time.time())
        path = "/work3/tester/hpc/proj/jobs/20261001T000000Z-unsized"
        fixture = self.clean_fixture([], unsized=[(now - 30 * 86400, path)])
        result = self.hpc("clean", "--keep", "0", "--older-than", "14",
                          extra_env={"HPC_TEST_CLEAN_LIST": str(fixture)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("could not be sized", result.stdout)
        self.assertIn("20261001T000000Z-unsized", result.stdout)

    def test_events_unread_and_peek(self) -> None:
        events = self.repo / ".git" / "hpc" / "events.jsonl"
        events.parent.mkdir(parents=True)
        entries = [
            {"timestamp": "2026-10-21T12:00:00+00:00", "job_id": 123,
             "event": "completed", "status": "DONE", "detail": "status DONE"},
            {"timestamp": "2026-10-21T12:01:00+00:00", "job_id": 124,
             "event": "failed", "status": "EXIT", "detail": "status EXIT"},
        ]
        events.write_text("\n".join(json.dumps(entry) for entry in entries) + "\n")

        result = self.hpc("events", "--peek")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("job 123 completed", result.stdout)
        self.assertIn("job 124 failed", result.stdout)

        result = self.hpc("events", "--unread")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("job 123 completed", result.stdout)

        result = self.hpc("events")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no events", result.stderr)

    def test_array_status_helpers(self) -> None:
        import runpy
        import types
        module = types.SimpleNamespace(**runpy.run_path(str(HPC), run_name="hpc_cli"))
        text = (
            "JOBID USER STAT QUEUE FROM_HOST EXEC_HOST JOB_NAME SUBMIT_TIME\n"
            "123[1] tester RUN p1 host exec job now\n"
            "123[2] tester EXIT p1 host exec job now\n"
        )
        states = module.parse_bjobs(text)
        self.assertEqual(states[123], ["RUN", "EXIT"])
        self.assertEqual(module.summarize_states(states[123]), "EXIT")
        self.assertFalse(module.states_are_terminal(states[123]))
        self.assertTrue(module.states_are_terminal(["DONE", "EXIT"]))
        for state in ("KILL", "TERM", "ZOMBI"):
            self.assertEqual(module.summarize_states([state]), state)
            self.assertTrue(module.states_are_terminal([state]))
        self.assertEqual(module.summarize_states(["UNKWN"]), "UNKWN")
        self.assertFalse(module.states_are_terminal(["UNKWN"]))
        self.assertEqual(module.summarize_states(["RUN", "KILL"]), "KILL")
        self.assertFalse(module.states_are_terminal(["RUN", "KILL"]))

    def test_allow_dirty_warns_but_submits_head(self) -> None:
        (self.repo / "train.py").write_text("print('changed')\n")
        result = self.hpc("submit", "job.lsf", "--allow-dirty")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("dirty", result.stderr)

    def test_init_detects_existing_dtu_alias(self) -> None:
        ssh_dir = self.home / ".ssh"
        ssh_dir.mkdir()
        (ssh_dir / "config").write_text(
            "Host dtu\n  HostName login9.hpc.dtu.dk\n  User tester\n")
        result = self.hpc("init", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        config = self.config.read_text()
        self.assertIn("host = dtu", config)
        self.assertIn("venv = /work3/{user}/hpc/venvs/{repo}", config)
        self.assertIn(
            "project_secrets = $HOME/.config/dtu-hpc/projects/{project}.env",
            config,
        )
        self.assertIn("hpc login", result.stdout)

    def test_init_detects_alias_in_included_config(self) -> None:
        ssh_dir = self.home / ".ssh"
        config_dir = ssh_dir / "config.d"
        config_dir.mkdir(parents=True)
        (ssh_dir / "config").write_text(
            "Include config.d/*\nHost elsewhere\n  HostName example.com\n")
        (config_dir / "dtu").write_text(
            "Host dtu\n  HostName login9.hpc.dtu.dk\n  User tester\n")
        result = self.hpc("init", "--force")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("host = dtu", self.config.read_text())

    def test_init_without_alias_refuses_default(self) -> None:
        result = self.hpc("init", "--force")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no DTU SSH alias", result.stderr)
        self.assertIn("Host dtu", result.stderr)

    def test_init_accepts_explicit_ssh_host(self) -> None:
        result = self.hpc("init", "--force", "--ssh-host", "my-dtu")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("host = my-dtu", self.config.read_text())

    def test_ensure_healthy_master_probes_remote(self) -> None:
        result = self.hpc("ensure", extra_env={"HPC_NO_OPEN": "1"})
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.log.read_text()
        self.assertIn("-O check", log)
        self.assertIn("true", log)

    def test_login_refuses_stale_master(self) -> None:
        result = self.hpc("login", extra_env={
            "HPC_NO_OPEN": "1", "HPC_TEST_STALE": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stale", result.stderr)
        self.assertIn("hpc login", result.stderr)
        self.assertNotIn("authenticated", result.stdout)
        self.assertNotIn("is up", result.stderr)

    def test_ensure_missing_master(self) -> None:
        result = self.hpc("ensure", extra_env={
            "HPC_NO_OPEN": "1", "HPC_TEST_DEAD": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no SSH master", result.stderr)

    def test_doctor_stale_socket_points_to_login(self) -> None:
        result = self.hpc("doctor", extra_env={"HPC_TEST_STALE": "1"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("socket stale", result.stdout)
        self.assertIn("hpc login", result.stdout)
        self.assertNotIn("remote user", result.stdout)
        self.assertNotIn("printf", self.log.read_text())

    def test_doctor_dead_socket_points_to_login(self) -> None:
        result = self.hpc("doctor", extra_env={"HPC_TEST_DEAD": "1"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("hpc login", result.stdout)
        self.assertNotIn("remote user", result.stdout)
        self.assertNotIn("printf", self.log.read_text())

    def test_dry_run_allows_dirty_tree(self) -> None:
        (self.repo / "train.py").write_text("print('changed')\n")
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HEAD", result.stderr)

    def test_secret_set_writes_env_file(self) -> None:
        value = Path(self.tmp.name) / "value.txt"
        value.write_text("sk-test-value\n")
        result = self.hpc("secret", "set", "OPENROUTER_API_KEY", "--file", str(value))
        self.assertEqual(result.returncode, 0, result.stderr)
        written = self.stdin_log.read_text()
        self.assertIn("OPENROUTER_API_KEY\n", written)
        self.assertIn("sk-test-value", written)
        log = self.log.read_text()
        self.assertIn("mktemp", log)
        self.assertIn("mv -f", log)
        self.assertIn("flock", log)
        self.assertIn("chmod 600", log)
        self.assertNotIn("sk-test-value", result.stdout + result.stderr)
        self.assertNotIn("sk-test-value", log)

    def test_secret_quotes_values_with_spaces(self) -> None:
        value = Path(self.tmp.name) / "value.txt"
        value.write_text("sk test value\n")
        result = self.hpc("secret", "set", "K", "--file", str(value))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("'sk test value'", self.stdin_log.read_text())
        self.assertNotIn("sk test value", self.log.read_text())

    def test_secret_dry_run_hides_value_and_skips_ssh(self) -> None:
        value = Path(self.tmp.name) / "value.txt"
        value.write_text("sk-test-value\n")
        result = self.hpc("secret", "set", "K", "--file", str(value), "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("sk-test-value", result.stdout + result.stderr)
        self.assertFalse(self.log.exists())

    def test_secret_set_project_writes_project_file(self) -> None:
        value = Path(self.tmp.name) / "value.txt"
        value.write_text("sk-project-value\n")
        result = self.hpc("secret", "set", "--project", "K", "--file", str(value))
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.log.read_text()
        self.assertIn("/projects/", log)
        self.assertNotIn(str(self.home / ".config/dtu-hpc/secrets.env"), log)
        self.assertNotIn("sk-project-value", log)
        self.assertIn("sk-project-value", self.stdin_log.read_text())

    def test_secret_project_dry_run_shows_project_path(self) -> None:
        value = Path(self.tmp.name) / "value.txt"
        value.write_text("sk-project-value\n")
        result = self.hpc("secret", "set", "K", "--project", "--file", str(value),
                          "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("project scope", result.stdout)
        self.assertIn("/projects/", result.stdout)
        self.assertNotIn("sk-project-value", result.stdout + result.stderr)
        self.assertFalse(self.log.exists())

    def test_secret_list_parses_only_valid_names(self) -> None:
        secrets = Path(self.tmp.name) / "remote-secrets"
        secrets.write_text("# comment\nA=1\nnoise without equals\nB=2\n")
        result = self.hpc("secret", "list", extra_env={"HPC_TEST_SECRETS": str(secrets)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines(), ["A", "B"])

    def test_secret_list_all_labels_scopes(self) -> None:
        global_secrets = Path(self.tmp.name) / "global-secrets"
        project_secrets = Path(self.tmp.name) / "project-secrets"
        global_secrets.write_text("G=1\n")
        project_secrets.write_text("P=2\n")
        result = self.hpc("secret", "list", "--all", extra_env={
            "HPC_TEST_SECRETS": str(global_secrets),
            "HPC_TEST_PROJECT_SECRETS": str(project_secrets),
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("global:\nG", result.stdout)
        self.assertIn("project (", result.stdout)
        self.assertIn("P", result.stdout)

    def test_secret_list_project_only(self) -> None:
        project_secrets = Path(self.tmp.name) / "project-secrets"
        project_secrets.write_text("P=2\n")
        result = self.hpc("secret", "list", "--project", extra_env={
            "HPC_TEST_PROJECT_SECRETS": str(project_secrets),
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "P")

    def test_sync_env_skips_when_manifest_matches(self) -> None:
        result = self.hpc("sync-env")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("up to date", result.stdout)
        log = self.log.read_text()
        self.assertNotIn("uv sync", log)
        self.assertNotIn("tar -xzf", log)

    def test_sync_env_rebuilds_and_writes_manifest(self) -> None:
        missing = Path(self.tmp.name) / "missing-manifest.json"
        result = self.hpc("sync-env", extra_env={"HPC_TEST_ENV_MANIFEST": str(missing)})
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.log.read_text()
        self.assertIn("timeout 600 uv sync --locked", log)
        self.assertNotIn("--python", log)
        self.assertNotIn("module load python3/3.11.9", log)
        self.assertIn("/work3/tester/hpc/venvs/proj", log)
        self.assertIn("hpc-env.json", log)
        manifest = self.stdin_log.read_text(errors="replace")
        self.assertIn("lock_sha256", manifest)
        self.assertIn("uv_version", manifest)
        self.assertIn("python_version", manifest)

    def test_submit_refuses_stale_env(self) -> None:
        (self.repo / "uv.lock").write_text("version = 2\n")
        self.git("add", "uv.lock")
        self.git("commit", "-qm", "bump lock")
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stale for the current env inputs", result.stderr)
        self.assertIn("hpc sync-env", result.stderr)
        self.assertNotIn("bsub", self.log.read_text())

    def test_submit_refuses_python_version_change(self) -> None:
        (self.repo / ".python-version").write_text("3.12\n")
        self.git("add", ".python-version")
        self.git("commit", "-qm", "bump python")
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stale for the current env inputs", result.stderr)
        self.assertNotIn("bsub", self.log.read_text())

    def test_submit_refuses_missing_env_manifest(self) -> None:
        self.env_manifest.unlink()
        result = self.hpc("submit", "job.lsf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no env manifest", result.stderr)
        self.assertIn("hpc sync-env", result.stderr)
        self.assertNotIn("bsub", self.log.read_text())

    def test_doctor_reports_stale_env(self) -> None:
        (self.repo / "uv.lock").write_text("version = 2\n")
        self.git("add", "uv.lock")
        self.git("commit", "-qm", "bump lock")
        result = self.hpc("doctor")
        self.assertEqual(result.returncode, 1)
        self.assertIn("stale", result.stdout)
        self.assertIn("hpc sync-env", result.stdout)

    def test_dry_run_renders_env_placeholders(self) -> None:
        (self.repo / "job.lsf").write_text(
            "#BSUB -q p1\ncd {{CODE_DIR}}\necho {{VENV}} {{HF_HOME}} {{SECRETS}} {{PROJECT_SECRETS}}\n")
        self.git("add", "job.lsf")
        self.git("commit", "-qm", "placeholders")
        result = self.hpc("submit", "job.lsf", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/work3/<user>/hpc/venvs/proj", result.stdout)
        self.assertIn("/work3/<user>/hf", result.stdout)
        self.assertIn("$HOME/.config/dtu-hpc/secrets.env", result.stdout)
        self.assertIn("/projects/", result.stdout)


class SyncPolicyDocsTest(unittest.TestCase):
    def test_docs_agree_on_single_venv_and_bounded_sync(self) -> None:
        skill = (REPO / "skills" / "dtu-hpc" / "SKILL.md").read_text()
        sync = (REPO / "skills" / "dtu-hpc" / "references" / "sync.md").read_text()
        self.assertIn("one mutable venv", sync)
        self.assertIn("uv sync --locked", sync)
        self.assertIn("timeout 600", sync)
        self.assertIn("env_input_sha256", sync)
        self.assertIn("`uv`/Python versions", sync)
        self.assertNotIn("module load python3/3.11.9", sync)
        self.assertNotIn("uv sync --locked --python", sync)
        self.assertIn("bounded exception", skill)
        self.assertIn("uv sync --locked", skill)
        self.assertNotIn("pip packages) belong", skill)


class RenderValuesTest(unittest.TestCase):
    def test_remote_placeholders_use_remote_identity(self) -> None:
        import runpy
        import types
        module = types.SimpleNamespace(**runpy.run_path(str(HPC), run_name="hpc_cli"))
        values = module.render_values({}, Path("/tmp/proj"), "work", "run", "sha",
                                      "job", "tester", "/home/tester")
        self.assertEqual(values["VENV"], "/work3/tester/hpc/venvs/proj")
        self.assertEqual(values["HF_HOME"], "/work3/tester/hf")
        self.assertEqual(values["SECRETS"], "$HOME/.config/dtu-hpc/secrets.env")
        self.assertTrue(values["PROJECT_SECRETS"].startswith(
            "$HOME/.config/dtu-hpc/projects/"))
        self.assertTrue(values["PROJECT_SECRETS"].endswith(".env"))


class TemplateSourceOrderTest(unittest.TestCase):
    def test_job_template_sources_global_before_project(self) -> None:
        lines = [
            line.strip()
            for line in (REPO / "templates" / "job.lsf").read_text().splitlines()
            if line.strip().startswith("[ -f")
        ]
        self.assertEqual(lines, [
            '[ -f "{{SECRETS}}" ] && . "{{SECRETS}}"',
            '[ -f "{{PROJECT_SECRETS}}" ] && . "{{PROJECT_SECRETS}}"',
        ])


class SshConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        import runpy
        import types
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.module = types.SimpleNamespace(
            **runpy.run_path(str(HPC), run_name="hpc_cli")
        )

    def test_reads_relative_includes_and_nested_files(self) -> None:
        ssh = Path(self.tmp.name) / ".ssh"
        nested = ssh / "config.d" / "nested"
        nested.mkdir(parents=True)
        (ssh / "config").write_text("Include config.d/*\n")
        (ssh / "config.d" / "dtu").write_text(
            "Include nested/*\nHost ignored\n  HostName example.com\n")
        (nested / "actual").write_text(
            "Host dtu\n  HostName login9.hpc.dtu.dk\n")
        self.assertEqual(self.module.dtu_aliases(ssh / "config"), ["dtu"])

    def test_include_cycle_does_not_recurse_forever(self) -> None:
        ssh = Path(self.tmp.name) / ".ssh"
        ssh.mkdir()
        (ssh / "config").write_text("Include config\nHost dtu\n  HostName hpc.dtu.dk\n")
        self.assertEqual(self.module.dtu_aliases(ssh / "config"), ["dtu"])


class ProjectKeyTest(unittest.TestCase):
    def setUp(self) -> None:
        import runpy
        import types
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.module = types.SimpleNamespace(
            **runpy.run_path(str(HPC), run_name="hpc_cli")
        )

    def make_repo(self, name: str, origin: str | None = None) -> Path:
        root = Path(self.tmp.name) / name
        root.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        if origin:
            subprocess.run(["git", "remote", "add", "origin", origin],
                           cwd=root, check=True)
        return root

    def test_same_origin_is_stable_across_checkouts(self) -> None:
        first = self.make_repo("one", "https://github.com/org/repo.git")
        second = self.make_repo("two", "https://github.com/org/repo.git")
        self.assertEqual(self.module.project_key(first),
                         self.module.project_key(second))
        self.assertEqual(self.module.project_key(first),
                         self.module.project_key(first))

    def test_origin_credentials_do_not_change_key(self) -> None:
        plain = self.make_repo("one", "https://github.com/org/repo.git")
        with_credentials = self.make_repo(
            "two", "https://user:token@github.com/org/repo.git")
        self.assertEqual(self.module.project_key(plain),
                         self.module.project_key(with_credentials))

    def test_different_origins_and_fallbacks_collide_only_by_design(self) -> None:
        first = self.make_repo("first", "https://github.com/org/a.git")
        second = self.make_repo("second", "https://github.com/org/b.git")
        fallback_a = self.make_repo("fallback-a")
        fallback_b = self.make_repo("fallback-b")
        self.assertNotEqual(self.module.project_key(first),
                            self.module.project_key(second))
        self.assertNotEqual(self.module.project_key(fallback_a),
                            self.module.project_key(fallback_b))


class SecretWriteScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        import runpy
        import types
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "secrets.env"
        fake_bin = Path(self.tmp.name) / "bin"
        fake_bin.mkdir()
        flock = fake_bin / "flock"
        flock.write_text("#!/bin/sh\nexit 0\n")
        flock.chmod(0o755)
        self.env = os.environ.copy()
        self.env["PATH"] = f"{fake_bin}{os.pathsep}{self.env['PATH']}"
        self.module = types.SimpleNamespace(
            **runpy.run_path(str(HPC), run_name="hpc_cli")
        )

    def run_script(self, name: str, value: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-c", self.module.SECRET_WRITE, "hpc", str(self.path)],
            input=f"{name}\n{shlex.quote(value)}\n",
            text=True,
            capture_output=True,
            env=self.env,
        )

    def test_creates_missing_file_with_mode_600(self) -> None:
        result = self.run_script("K", "sk-test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.path.read_text(), "export K=sk-test\n")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_preserves_other_lines_and_replaces_key(self) -> None:
        self.path.write_text("# keep\nA=1\nK=old\nNOISE\n")
        self.path.chmod(0o644)
        result = self.run_script("K", "sk test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.path.read_text(), "# keep\nexport A=1\nexport K='sk test'\nNOISE\n"
        )
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_refuses_unreadable_existing_file(self) -> None:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root can read mode 000 files")
        self.path.write_text("A=1\n")
        self.path.chmod(0)
        result = self.run_script("K", "sk-test")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot read existing secrets file", result.stderr)
        self.path.chmod(0o600)
        self.assertEqual(self.path.read_text(), "A=1\n")
        self.assertEqual(list(self.path.parent.glob("secrets.env.tmp.*")), [])


if __name__ == "__main__":
    unittest.main()
