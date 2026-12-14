"""Run Pi through ThetaRelay on SWE-bench Verified tasks, grade officially, and report cost/time.

Usage:
    uv run python scripts/swebench_eval/run.py preflight
    uv run python scripts/swebench_eval/run.py run --arms opus,opus-haiku,haiku --limit 1
    uv run python scripts/swebench_eval/run.py grade --arms opus,opus-haiku,haiku
    uv run python scripts/swebench_eval/run.py report --markdown results/report.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from eval_stats import MIN_RUNS, bootstrap_mean, bootstrap_paired_diff, newcombe, wilson  # noqa: E402

from swebench_eval.pricing import summarize_task_turns  # noqa: E402

DEFAULT_TASKS = HERE / "tasks_20.json"
DEFAULT_RESULTS = Path(os.environ.get("SWEBENCH_EVAL_RESULTS", HERE / "results"))
PORT = 8796
BENCH_TOOLS = Path(os.environ.get("BENCH_TOOLS_DIR", "/opt/bench-tools"))
DEFAULT_SWEBENCH_PY = os.environ.get("SWEBENCH_PYTHON", "/opt/swebench-venv/bin/python")

ARMS: dict[str, dict[str, str]] = {
    "opus": {"THETARELAY_ROUTE_MODE": "frontier"},
    "opus-haiku": {"THETARELAY_ROUTE_MODE": "hybrid"},
    "opus-haiku-t08": {
        "THETARELAY_ROUTE_MODE": "hybrid",
        "THETARELAY_EASY_THRESHOLD": "0.8",
        "THETARELAY_LITE_GUARD": "irreversible",
        "THETARELAY_ESCALATE_ON_STOP": "true",
    },
    # Same settings as opus-haiku-t08; the label keeps runs before and after the
    # escalate-on-stop confirm check apart.
    "opus-haiku-t08-confirm": {
        "THETARELAY_ROUTE_MODE": "hybrid",
        "THETARELAY_EASY_THRESHOLD": "0.8",
        "THETARELAY_LITE_GUARD": "irreversible",
        "THETARELAY_ESCALATE_ON_STOP": "true",
    },
    "haiku": {"THETARELAY_ROUTE_MODE": "lite"},
    "judge": {"THETARELAY_ROUTE_MODE": "judge"},
    "triage": {"THETARELAY_ROUTE_MODE": "triage"},
    "random-hybrid": {"THETARELAY_ROUTE_MODE": "random"},
    # Control for opus-haiku-t08-confirm: a coin with its observed lite share replaces the
    # judge and the triage step; the guard and the stop check stay the same.
    "random-t08": {
        "THETARELAY_ROUTE_MODE": "random",
        "THETARELAY_RANDOM_LITE_SHARE": "0.45",
        "THETARELAY_LITE_GUARD": "irreversible",
        "THETARELAY_ESCALATE_ON_STOP": "true",
    },
}

PROMPT_TEMPLATE = (
    "Resolve the following GitHub issue in this repository (/testbed). "
    "The conda environment `testbed` is active on PATH so you can run the repository's tests "
    "directly. Modify only the repository source/tests needed to fix the issue, run relevant "
    "tests to verify your fix, and leave your changes uncommitted in the working tree "
    "(do not git commit). Work autonomously without asking questions.\n\n"
    "<issue>\n{problem_statement}\n</issue>\n"
)


def base_proxy_env() -> dict[str, str]:
    return {
        "THETARELAY_FRONTIER_BASE_URL": os.environ.get(
            "THETARELAY_FRONTIER_BASE_URL",
            "https://bedrock-runtime.us-east-1.amazonaws.com",
        ),
        "THETARELAY_FRONTIER_MODEL": os.environ.get(
            "THETARELAY_FRONTIER_MODEL", "us.anthropic.claude-opus-5-5"
        ),
        "THETARELAY_LITE_BASE_URL": os.environ.get(
            "THETARELAY_LITE_BASE_URL",
            "https://bedrock-runtime.us-east-1.amazonaws.com",
        ),
        "THETARELAY_LITE_MODEL": os.environ.get(
            "THETARELAY_LITE_MODEL", "us.anthropic.claude-haiku-5-5"
        ),
        "THETARELAY_JUDGE_URL": os.environ.get(
            "THETARELAY_JUDGE_URL", "http://127.0.0.1:11434/v1/systemone"
        ),
        "THETARELAY_JUDGE_MODEL": os.environ.get("THETARELAY_JUDGE_MODEL", "tev1"),
        "THETARELAY_HEADROOM_MIDDLEWARE": os.environ.get("THETARELAY_HEADROOM_MIDDLEWARE", "true"),
        "AWS_REGION": os.environ.get("AWS_REGION", "us-east-1"),
    }


def docker_bridge_ip() -> str:
    try:
        out = subprocess.check_output(
            ["ip", "-4", "-o", "addr", "show", "docker0"], text=True, stderr=subprocess.DEVNULL
        )
        if m := re.search(r"inet (\d+\.\d+\.\d+\.\d+)/", out):
            return m.group(1)
    except (OSError, subprocess.SubprocessError):
        pass
    return "172.17.0.1"


def start_proxy(
    arm_env: dict[str, str],
    turn_log: Path,
    *,
    host: str = "0.0.0.0",  # noqa: S104
    port: int = PORT,
) -> subprocess.Popen[bytes]:
    turn_log.parent.mkdir(parents=True, exist_ok=True)
    if turn_log.exists():
        turn_log.unlink()
    env = {
        **os.environ,
        **base_proxy_env(),
        **arm_env,
        "THETARELAY_TURN_LOG": str(turn_log),
    }
    proc = subprocess.Popen(
        [
            "uv",
            "run",
            "--extra",
            "headroom",
            "--extra",
            "bedrock",
            "thetarelay",
            "proxy",
            "--host",
            host,
            "--port",
            str(port),
        ],
        cwd=REPO,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    for _ in range(120):
        if proc.poll() is not None:
            err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
            raise SystemExit(f"proxy exited early ({proc.returncode}): {err[:400]}")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
            return proc
        except OSError:
            time.sleep(0.5)
    proc.kill()
    raise SystemExit("proxy did not start")


def _arm_env_for(arm: str, results: Path) -> dict[str, str]:
    if arm not in ARMS:
        raise SystemExit(f"unknown arm: {arm}")
    env = dict(ARMS[arm])
    if arm == "random-hybrid":
        turn_dir = results / "turns" / "opus-haiku"
        rows = [
            json.loads(ln)
            for p in sorted(turn_dir.glob("*.jsonl"))
            for ln in p.read_text().splitlines()
            if ln.strip()
        ]
        if not rows:
            raise SystemExit("random-hybrid requires completed opus-haiku turn logs first")
        share = sum(r.get("tier") == "lite" for r in rows) / len(rows)
        env["THETARELAY_RANDOM_LITE_SHARE"] = f"{share:.3f}"
    return env


def _load_swebench_instances(
    swebench_python: str, instance_ids: list[str]
) -> dict[str, dict[str, Any]]:
    helper = (
        "import json, sys\n"
        "from datasets import load_dataset\n"
        "from swebench.image_builder.image_spec import ImageSpec\n"
        "wanted = set(json.loads(sys.argv[1]))\n"
        "ds = load_dataset('SWE-bench/SWE-bench_Verified', split='test')\n"
        "out = {}\n"
        "for r in ds:\n"
        "  if r['instance_id'] in wanted:\n"
        "    img = r.get('image') or ImageSpec("
        "instance_id=r['instance_id'], dockerfile='FROM scratch', namespace='swebench').name\n"
        "    out[r['instance_id']] = {\n"
        "      'instance_id': r['instance_id'],\n"
        "      'repo': r['repo'],\n"
        "      'difficulty': r.get('difficulty', ''),\n"
        "      'problem_statement': r['problem_statement'],\n"
        "      'image_key': img,\n"
        "    }\n"
        "print(json.dumps(out))\n"
    )
    raw = subprocess.check_output(
        [swebench_python, "-c", helper, json.dumps(instance_ids)], text=True
    )
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise SystemExit("failed to load SWE-bench instances")
    return data


def _make_pi_home(proxy_base_url: str, pi_api: str) -> Path:
    home = Path(tempfile.mkdtemp(prefix="pi-swebench-"))
    agent = home / ".pi" / "agent"
    agent.mkdir(parents=True)
    provider_url = f"{proxy_base_url}/v1" if pi_api == "openai-completions" else proxy_base_url
    (agent / "models.json").write_text(
        json.dumps(
            {
                "providers": {
                    "thetarelay": {
                        "baseUrl": provider_url,
                        "api": pi_api,
                        "apiKey": "unused",
                        "models": [{"id": "auto", "maxTokens": 16384, "contextWindow": 200000}],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (agent / "settings.json").write_text(
        json.dumps({"enabledModels": ["thetarelay/*"]}), encoding="utf-8"
    )
    rtk_bin = str(BENCH_TOOLS / "bin" / "rtk")
    if Path(rtk_bin).exists():
        subprocess.run(
            [rtk_bin, "init", "-g", "--agent", "pi"],
            env={**os.environ, "HOME": str(home)},
            capture_output=True,
            check=True,
        )
    subprocess.run(["chmod", "-R", "777", str(home)], check=False)
    return home


def _save_prediction(pred_path: Path, entry: dict[str, Any]) -> None:
    existing: dict[str, dict[str, Any]] = {}
    if pred_path.exists():
        for ln in pred_path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                existing[row["instance_id"]] = row
    existing[entry["instance_id"]] = entry
    pred_path.write_text("".join(json.dumps(v) + "\n" for v in existing.values()), encoding="utf-8")


def _run_one_task_arm(
    instance: dict[str, Any],
    arm: str,
    results: Path,
    *,
    timeout: int,
    pi_api: str,
) -> dict[str, Any]:
    iid = instance["instance_id"]
    image_key = instance["image_key"]
    bridge_ip = docker_bridge_ip()
    turn_log = results / "turns" / arm / f"{iid}.jsonl"
    log_path = results / "logs" / arm / f"{iid}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    arm_env = _arm_env_for(arm, results)
    benv = base_proxy_env()
    proxy = start_proxy(arm_env, turn_log)
    pi_home = _make_pi_home(f"http://{bridge_ip}:{PORT}", pi_api)
    safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "-", f"sweb-{arm}-{iid}")[:60]
    container_id = ""
    patch = ""
    agent_status = "error"
    started = time.perf_counter()

    try:
        cid_out = subprocess.check_output(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                safe_name,
                "-v",
                f"{BENCH_TOOLS}:/opt/bench-tools:ro",
                "-v",
                f"{pi_home}:/tmp/pi-home",
                image_key,
                "sleep",
                str(timeout + 600),
            ],
            text=True,
        )
        container_id = cid_out.strip()
        prompt = PROMPT_TEMPLATE.format(problem_statement=instance["problem_statement"])
        rtk_ext = "/tmp/pi-home/.pi/agent/extensions/rtk.ts"  # noqa: S108
        cmd = [
            "docker",
            "exec",
            "-w",
            "/testbed",
            "-e",
            (
                "PATH=/opt/bench-tools/bin:/opt/miniconda3/envs/testbed/bin:"
                "/opt/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
            ),
            "-e",
            "CONDA_DEFAULT_ENV=testbed",
            "-e",
            "CONDA_PREFIX=/opt/miniconda3/envs/testbed",
            "-e",
            "HOME=/tmp/pi-home",
            "-e",
            "PI_CODING_AGENT_DIR=/tmp/pi-home/.pi/agent",
            "-e",
            "PI_OFFLINE=1",
            container_id,
            "/opt/bench-tools/bin/pi",
            "-p",
            "--no-session",
            "--no-skills",
            "--no-extensions",
        ]
        if (pi_home / ".pi" / "agent" / "extensions" / "rtk.ts").exists():
            cmd.extend(["-e", rtk_ext])
        cmd.extend(["--model", "thetarelay/auto", prompt])

        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            agent_status = "ok" if proc.returncode == 0 else f"exit {proc.returncode}"
            log_path.write_text(
                f"=== STDOUT ===\n{proc.stdout}\n=== STDERR ===\n{proc.stderr}\n",
                encoding="utf-8",
            )
        except subprocess.TimeoutExpired as exc:
            agent_status = "timeout"
            out_s = (
                (exc.stdout or b"").decode(errors="replace")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or "")
            )
            err_s = (
                (exc.stderr or b"").decode(errors="replace")
                if isinstance(exc.stderr, bytes)
                else (exc.stderr or "")
            )
            log_path.write_text(
                f"=== TIMEOUT ({timeout}s) ===\n{out_s}\n=== STDERR ===\n{err_s}\n",
                encoding="utf-8",
            )

        # Include newly created untracked files in git diff before capturing model_patch.
        subprocess.run(
            ["docker", "exec", "-w", "/testbed", container_id, "git", "add", "-N", "."],
            capture_output=True,
            check=False,
        )
        diff_proc = subprocess.run(
            ["docker", "exec", "-w", "/testbed", container_id, "git", "diff"],
            capture_output=True,
            text=True,
            check=False,
        )
        patch = diff_proc.stdout
    finally:
        if container_id:
            subprocess.run(["docker", "rm", "-f", container_id], capture_output=True, check=False)
        proxy.terminate()
        try:
            proxy.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proxy.kill()
            proxy.wait()
        shutil.rmtree(pi_home, ignore_errors=True)

    wall_seconds = round(time.perf_counter() - started, 1)
    _save_prediction(
        results / f"predictions-{arm}.jsonl",
        {
            "instance_id": iid,
            "model_name_or_path": f"thetarelay-{arm}",
            "model_patch": patch,
        },
    )

    turn_rows = (
        [json.loads(ln) for ln in turn_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if turn_log.exists()
        else []
    )
    summary = summarize_task_turns(
        turn_rows,
        frontier_model=benv["THETARELAY_FRONTIER_MODEL"],
        lite_model=benv["THETARELAY_LITE_MODEL"],
    )
    return {
        "instance_id": iid,
        "repo": instance["repo"],
        "difficulty": instance["difficulty"],
        "arm": arm,
        "frontier_model": benv["THETARELAY_FRONTIER_MODEL"],
        "lite_model": benv["THETARELAY_LITE_MODEL"],
        "agent_status": agent_status,
        "wall_seconds": wall_seconds,
        "patch_chars": len(patch),
        "patch_nonempty": bool(patch.strip()),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        **summary,
    }


def cmd_preflight(args: argparse.Namespace) -> None:
    benv = base_proxy_env()
    print("1) Checking Ollama tev1 judge...")
    t0 = time.perf_counter()
    with httpx.Client(timeout=60.0) as client:
        r = client.post(
            benv["THETARELAY_JUDGE_URL"],
            json={
                "model": benv["THETARELAY_JUDGE_MODEL"],
                "keep_alive": "24h",
                "state": {"goal": "list files", "recent_steps": "", "last_message": "run ls"},
                "questions": {
                    "route": {
                        "type": "choice",
                        "instructions": "Easy or hard?",
                        "criteria": {"easy": "routine", "hard": "complex"},
                    }
                },
            },
        )
        r.raise_for_status()
        p_easy = r.json()["answers"]["route"]["probabilities"]["easy"]
    print(f"   tev1 ok: P(easy)={p_easy:.3f} in {(time.perf_counter() - t0) * 1000:.0f} ms")

    print("2) Checking Bedrock frontier & lite through ThetaRelay...")
    tmp_dir = Path(tempfile.mkdtemp(prefix="swebench-preflight-"))
    try:
        for mode, label in (("frontier", "opus"), ("lite", "haiku")):
            proxy = start_proxy({"THETARELAY_ROUTE_MODE": mode}, tmp_dir / f"{label}.jsonl")
            try:
                with httpx.Client(timeout=60.0) as client:
                    resp = client.post(
                        f"http://127.0.0.1:{PORT}/v1/chat/completions",
                        json={
                            "model": "auto",
                            "max_tokens": 16,
                            "messages": [{"role": "user", "content": "Reply with OK."}],
                        },
                    )
                    if resp.status_code != 200:
                        msg = f"Bedrock {label} preflight failed ({resp.status_code})"
                        raise SystemExit(f"{msg}: {resp.text[:300]}")
                    print(
                        f"   {label} ok: tier={resp.headers.get('x-thetarelay-tier')} "
                        f"model={resp.headers.get('x-thetarelay-model')}"
                    )
            finally:
                proxy.terminate()
                proxy.wait(timeout=10)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print("3) Checking Docker, pi, rtk, and swebench venv...")
    subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], check=True)
    subprocess.run([str(BENCH_TOOLS / "bin" / "pi"), "--version"], check=True)
    if (BENCH_TOOLS / "bin" / "rtk").exists():
        subprocess.run([str(BENCH_TOOLS / "bin" / "rtk"), "--version"], check=True)
    subprocess.run(
        [args.swebench_python, "-c", "import swebench, datasets; print('swebench ok')"], check=True
    )
    print("Preflight PASSED.")


def cmd_run(args: argparse.Namespace) -> None:
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    for a in arms:
        if a not in ARMS:
            raise SystemExit(f"unknown arm: {a}")
    manifest = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
    if args.limit > 0:
        manifest = manifest[: args.limit]
    results = Path(args.results)
    results.mkdir(parents=True, exist_ok=True)
    tasks_log = results / "tasks.jsonl"

    done: set[tuple[str, str]] = set()
    if tasks_log.exists():
        for ln in tasks_log.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                row = json.loads(ln)
                done.add((row["arm"], row["instance_id"]))

    iids = [t["instance_id"] for t in manifest]
    instances = _load_swebench_instances(args.swebench_python, iids)

    for idx, item in enumerate(manifest, 1):
        iid = item["instance_id"]
        inst = instances[iid]
        pending_arms = [a for a in arms if (a, iid) not in done]
        if not pending_arms:
            print(f"[{idx}/{len(manifest)}] {iid}: all arms already done, skipping", flush=True)
            continue
        print(f"[{idx}/{len(manifest)}] Pulling {inst['image_key']}...", flush=True)
        subprocess.run(["docker", "pull", inst["image_key"]], check=True)
        for arm in pending_arms:
            print(f"  -> running {arm} on {iid} ({inst['difficulty']})...", flush=True)
            rec = _run_one_task_arm(inst, arm, results, timeout=args.timeout, pi_api=args.pi_api)
            with tasks_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            done.add((arm, iid))
            print(
                f"     done {arm:10} {iid:32} status={rec['agent_status']:8} "
                f"s={rec['wall_seconds']:6.1f} turns={rec['requests']:3d} "
                f"lite={rec['lite_share'] * 100:4.0f}% cost=${rec['cost_usd']:.4f} "
                f"patch={rec['patch_chars']}B",
                flush=True,
            )
        # Images are 5-10 GB each; keep only the current one or the disk fills by ~task 35.
        subprocess.run(["docker", "rmi", inst["image_key"]], check=False, capture_output=True)


def cmd_grade(args: argparse.Namespace) -> None:
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    results = Path(args.results)
    grades_path = results / "grades.json"
    grades: dict[str, dict[str, Any]] = (
        json.loads(grades_path.read_text(encoding="utf-8")) if grades_path.exists() else {}
    )
    run_dir = results / "swebench_runs"
    run_dir.mkdir(parents=True, exist_ok=True)
    filter_ids = (
        {x.strip() for x in args.instance_ids.split(",") if x.strip()}
        if args.instance_ids
        else None
    )

    for arm in arms:
        pred_path = results / f"predictions-{arm}.jsonl"
        if not pred_path.exists():
            print(f"skipping grade for {arm}: {pred_path} not found", flush=True)
            continue
        preds = [
            json.loads(ln)
            for ln in pred_path.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        if filter_ids is not None:
            preds = [p for p in preds if p["instance_id"] in filter_ids]
        nonempty = [p for p in preds if str(p.get("model_patch") or "").strip()]
        empty = [p for p in preds if not str(p.get("model_patch") or "").strip()]

        for p in empty:
            grades[f"{arm}::{p['instance_id']}"] = {
                "resolved": False,
                "graded": True,
                "empty_patch": True,
            }

        if nonempty:
            filtered_path = run_dir / f"predictions-{arm}-nonempty.jsonl"
            filtered_path.write_text(
                "".join(json.dumps(p) + "\n" for p in nonempty), encoding="utf-8"
            )
            run_id = f"thetarelay-{arm}-{int(time.time())}"
            cmd = [
                args.swebench_python,
                "-m",
                "swebench.harness.run_evaluation",
                "--dataset_name",
                "SWE-bench/SWE-bench_Verified",
                "--predictions_path",
                str(filtered_path.resolve()),
                "--max_workers",
                str(args.max_workers),
                "--run_id",
                run_id,
            ]
            if filter_ids is not None:
                cmd.extend(["--instance_ids", *[p["instance_id"] for p in nonempty]])
            print(f"Grading {len(nonempty)} non-empty predictions for {arm}...", flush=True)
            subprocess.run(cmd, cwd=run_dir, check=True)

            matches = sorted(run_dir.glob(f"*{run_id}*.json"))
            if not matches:
                raise SystemExit(f"expected swebench report matching *{run_id}*.json in {run_dir}")
            summary = json.loads(matches[-1].read_text(encoding="utf-8"))
            resolved_ids = set(summary.get("resolved_ids") or [])
            for p in nonempty:
                iid = p["instance_id"]
                grades[f"{arm}::{iid}"] = {
                    "resolved": iid in resolved_ids,
                    "graded": True,
                    "empty_patch": False,
                }
            print(
                f"  {arm}: {len(resolved_ids)}/{len(preds)} resolved ({len(empty)} empty patch)",
                flush=True,
            )

    grades_path.write_text(json.dumps(grades, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _ci(lo: float | None, hi: float | None, scale: float = 1.0, fmt: str = ".1f") -> str:
    return "" if lo is None or hi is None else f" [{lo * scale:{fmt}}, {hi * scale:{fmt}}]"


def build_report(
    tasks: list[dict[str, Any]],
    grades: dict[str, dict[str, Any]],
    *,
    arm_order: list[str] | None = None,
) -> str:
    """Build per-task annotated table, difficulty breakdown, aggregate summary, and paired diffs."""
    # Deduplicate keeping latest row per (arm, instance_id).
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    task_order: list[str] = []
    task_meta: dict[str, dict[str, str]] = {}
    seen_arms: list[str] = []
    for row in tasks:
        iid = str(row["instance_id"])
        arm = str(row["arm"])
        if iid not in task_meta:
            task_order.append(iid)
            task_meta[iid] = {
                "repo": str(row.get("repo") or ""),
                "difficulty": str(row.get("difficulty") or ""),
            }
        if arm not in seen_arms:
            seen_arms.append(arm)
        latest[(arm, iid)] = row

    preferred = ("opus", "opus-haiku", "opus-haiku-t08", "opus-haiku-t08-confirm", "haiku")
    arms = arm_order or [a for a in preferred if a in seen_arms] + [
        a for a in seen_arms if a not in preferred
    ]

    def status_cell(arm: str, iid: str) -> str:
        row = latest.get((arm, iid))
        if not row:
            return "—"
        g = grades.get(f"{arm}::{iid}")
        res = "PASS" if (g and g.get("resolved")) else ("FAIL" if g else "ungraded")
        extra = f" ({row['lite_share'] * 100:.0f}%L)" if arm not in ("opus", "haiku") else ""
        return f"{res} ${row['cost_usd']:.3f} {row['wall_seconds']:.0f}s {row['requests']}t{extra}"

    lines: list[str] = []
    lines.append("## Per-task results")
    lines.append("")
    hdr = "| # | Task (`instance_id`) | Difficulty | " + " | ".join(arms) + " |"
    sep = "|---:|---|---|" + "|".join("---" for _ in arms) + "|"
    lines.extend([hdr, sep])
    for idx, iid in enumerate(task_order, 1):
        diff = task_meta[iid]["difficulty"]
        cells = " | ".join(status_cell(arm, iid) for arm in arms)
        lines.append(f"| {idx} | `{iid}` | {diff} | {cells} |")

    lines.extend(["", "## Aggregate summary", ""])
    lines.append(
        "| Arm | Tasks | Resolved | Total $ | Mean $/task (95% CI) | "
        "Mean s/task (95% CI) | Median s | Turns | Lite % | Cache hit % | Judge ms |"
    )
    lines.append("|---|---:|---|---:|---|---|---:|---:|---:|---:|---:|")

    arm_maps: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in arms:
        arm_rows = [latest[(arm, iid)] for iid in task_order if (arm, iid) in latest]
        arm_maps[arm] = {r["instance_id"]: r for r in arm_rows}
        n = len(arm_rows)
        if n == 0:
            continue
        graded_bools = [
            bool(grades[f"{arm}::{r['instance_id']}"]["resolved"])
            for r in arm_rows
            if f"{arm}::{r['instance_id']}" in grades
        ]
        k = sum(graded_bools)
        ng = len(graded_bools)
        few = n < MIN_RUNS
        if ng:
            lo, hi = (None, None) if ng < MIN_RUNS else wilson(k, ng)
            res_str = f"{k}/{ng} ({100 * k / ng:.1f}%{_ci(lo, hi, 100)})"
        else:
            res_str = "ungraded"

        costs = [float(r["cost_usd"]) for r in arm_rows]
        secs = [float(r["wall_seconds"]) for r in arm_rows]
        turns = [int(r["requests"]) for r in arm_rows]
        cm, clo, chi = bootstrap_mean(costs)
        sm, slo, shi = bootstrap_mean(secs)
        tot_reqs = sum(turns)
        tot_lite = sum(int(r["lite_requests"]) for r in arm_rows)
        lite_pct = 100.0 * tot_lite / tot_reqs if tot_reqs else 0.0

        # Frontier + lite prompt cache read share
        tot_cr = sum(
            r.get("tokens", {}).get(t, {}).get("cache_read", 0)
            for r in arm_rows
            for t in ("frontier", "lite")
        )
        tot_in = sum(
            r.get("tokens", {}).get(t, {}).get("input_uncached", 0)
            + r.get("tokens", {}).get(t, {}).get("cache_read", 0)
            + r.get("tokens", {}).get(t, {}).get("cache_write", 0)
            for r in arm_rows
            for t in ("frontier", "lite")
        )
        cache_pct = 100.0 * tot_cr / tot_in if tot_in else 0.0
        jms = [float(r["mean_judge_ms"]) for r in arm_rows if r.get("mean_judge_ms") is not None]
        j_str = f"{statistics.mean(jms):.0f}" if jms else "—"

        cost_cell = f"${cm:.3f}" if few else f"${cm:.3f}{_ci(clo, chi, 1.0, '.3f')}"
        sec_cell = f"{sm:.1f}s" if few else f"{sm:.1f}s{_ci(slo, shi, 1.0, '.1f')}"
        lines.append(
            f"| `{arm}` | {n} | {res_str} | ${sum(costs):.2f} | {cost_cell} | {sec_cell} | "
            f"{statistics.median(secs):.1f}s | {statistics.mean(turns):.1f} | "
            f"{lite_pct:.1f}% | {cache_pct:.1f}% | {j_str} |"
        )

    # Difficulty breakdown
    diffs = [
        d
        for d in ("<15 min fix", "15 min - 1 hour", "1-4 hours")
        if any(task_meta[i]["difficulty"] == d for i in task_order)
    ]
    if diffs:
        lines.extend(["", "## By difficulty", ""])
        lines.append("| Difficulty | " + " | ".join(arms) + " |")
        lines.append("|---|" + "|".join("---" for _ in arms) + "|")
        for d in diffs:
            d_ids = [i for i in task_order if task_meta[i]["difficulty"] == d]
            d_cells: list[str] = []
            for arm in arms:
                sub = [latest[(arm, i)] for i in d_ids if (arm, i) in latest]
                if not sub:
                    d_cells.append("—")
                    continue
                g_sub = [
                    bool(grades[f"{arm}::{r['instance_id']}"]["resolved"])
                    for r in sub
                    if f"{arm}::{r['instance_id']}" in grades
                ]
                res = f"{sum(g_sub)}/{len(g_sub)}" if g_sub else "ungraded"
                d_cells.append(
                    f"{res}, ${statistics.mean(r['cost_usd'] for r in sub):.3f}/t, "
                    f"{statistics.mean(r['wall_seconds'] for r in sub):.0f}s/t"
                )
            lines.append(f"| {d} | " + " | ".join(d_cells) + " |")

    # Paired comparisons
    routed = [a for a in arms if a not in ("opus", "haiku")]
    pairs: list[tuple[str, str]] = []
    for r_arm in routed:
        pairs.append((r_arm, "opus"))
        pairs.append((r_arm, "haiku"))
    if "opus-haiku-t08" in arm_maps and "opus-haiku" in arm_maps:
        pairs.append(("opus-haiku-t08", "opus-haiku"))
    if "opus-haiku-t08-confirm" in arm_maps and "opus-haiku-t08" in arm_maps:
        pairs.append(("opus-haiku-t08-confirm", "opus-haiku-t08"))
    if "opus-haiku-t08-confirm" in arm_maps and "random-t08" in arm_maps:
        pairs.append(("opus-haiku-t08-confirm", "random-t08"))
    pairs.append(("haiku", "opus"))
    pair_lines: list[str] = []
    for a, b in pairs:
        if a not in arm_maps or b not in arm_maps:
            continue
        common = [i for i in task_order if i in arm_maps[a] and i in arm_maps[b]]
        if not common:
            continue
        parts: list[str] = []
        g_common = [i for i in common if f"{a}::{i}" in grades and f"{b}::{i}" in grades]
        if g_common:
            d, lo, hi = newcombe(
                [bool(grades[f"{a}::{i}"]["resolved"]) for i in g_common],
                [bool(grades[f"{b}::{i}"]["resolved"]) for i in g_common],
            )
            ci_s = "" if len(g_common) < MIN_RUNS else _ci(lo, hi, 100.0, "+.1f")
            parts.append(f"resolved {100 * d:+.1f} pp{ci_s}")
        ca = [float(arm_maps[a][i]["cost_usd"]) for i in common]
        cb = [float(arm_maps[b][i]["cost_usd"]) for i in common]
        cd, clo, chi = bootstrap_paired_diff(ca, cb)
        pct_s = f" ({100 * (sum(ca) - sum(cb)) / sum(cb):+.1f}%)" if sum(cb) > 0 else ""
        parts.append(
            f"cost {cd:+.3f} $/task{pct_s}"
            + ("" if len(common) < MIN_RUNS else _ci(clo, chi, 1.0, "+.3f"))
        )
        sa = [float(arm_maps[a][i]["wall_seconds"]) for i in common]
        sb = [float(arm_maps[b][i]["wall_seconds"]) for i in common]
        sd, slo, shi = bootstrap_paired_diff(sa, sb)
        parts.append(
            f"time {sd:+.1f} s/task"
            + ("" if len(common) < MIN_RUNS else _ci(slo, shi, 1.0, "+.1f"))
        )
        pair_lines.append(f"- **`{a}` vs `{b}`** ({len(common)} paired tasks): " + "; ".join(parts))

    if pair_lines:
        lines.extend(["", "## Paired differences (95% CI)", "", *pair_lines])

    return "\n".join(lines) + "\n"


def cmd_report(args: argparse.Namespace) -> None:
    results = Path(args.results)
    tasks_path = results / "tasks.jsonl"
    if not tasks_path.exists():
        raise SystemExit(f"no tasks.jsonl found at {tasks_path}")
    tasks = [
        json.loads(ln) for ln in tasks_path.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    grades_path = results / "grades.json"
    grades = json.loads(grades_path.read_text(encoding="utf-8")) if grades_path.exists() else {}
    md = build_report(tasks, grades)
    print(md)
    if args.markdown:
        out = Path(args.markdown)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="SWE-bench Verified harness for ThetaRelay")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser(
        "preflight", help="Verify tev1 judge, Bedrock tiers, Docker, pi, and swebench"
    )
    p.add_argument("--swebench-python", default=DEFAULT_SWEBENCH_PY)

    r = sub.add_parser("run", help="Run Pi through ThetaRelay on SWE-bench tasks")
    r.add_argument("--arms", default="opus,opus-haiku,haiku")
    r.add_argument("--tasks", default=str(DEFAULT_TASKS))
    r.add_argument("--results", default=str(DEFAULT_RESULTS))
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--timeout", type=int, default=1200)
    r.add_argument(
        "--pi-api",
        default="openai-completions",
        choices=("openai-completions", "anthropic-messages"),
    )
    r.add_argument("--swebench-python", default=DEFAULT_SWEBENCH_PY)

    g = sub.add_parser(
        "grade", help="Grade predictions with official swebench.harness.run_evaluation"
    )
    g.add_argument("--arms", default="opus,opus-haiku,haiku")
    g.add_argument("--results", default=str(DEFAULT_RESULTS))
    g.add_argument("--instance-ids", default="")
    g.add_argument("--max-workers", type=int, default=2)
    g.add_argument("--swebench-python", default=DEFAULT_SWEBENCH_PY)

    rep = sub.add_parser("report", help="Print per-task and aggregate cost, time, and pass report")
    rep.add_argument("--results", default=str(DEFAULT_RESULTS))
    rep.add_argument("--markdown", default="")

    args = parser.parse_args()
    {
        "preflight": cmd_preflight,
        "run": cmd_run,
        "grade": cmd_grade,
        "report": cmd_report,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
