"""Provision, bootstrap, sync, and tear down a temporary g6.xlarge EC2 benchmark host on AWS."""

from __future__ import annotations

import argparse
import json
import secrets
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
STATE_PATH = HERE / ".aws-state.json"
SSH_DIR = HERE / ".ssh"

DEFAULT_PROFILE = "thetaterm"
DEFAULT_REGION = "us-east-1"
DEFAULT_VPC = "vpc-03d364fdf8b8ed563"
DEFAULT_AMI = "ami-01361368f5691f020"  # Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 24.04)
DEFAULT_INSTANCE_TYPE = "g6.xlarge"
DEFAULT_VOLUME_GB = 150
PROJECT_TAG = "thetarelay-swebench-eval"

BOOTSTRAP_SCRIPT = r"""#!/usr/bin/env bash
set -euo pipefail

echo "=== 1. Check GPU and Docker ==="
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
sudo usermod -aG docker ubuntu || true
sudo systemctl enable --now docker

echo "=== 2. Install Ollama and pull tev1 (pinned in GPU VRAM) ==="
if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
fi
sudo mkdir -p /etc/systemd/system/ollama.service.d
printf '[Service]\nEnvironment="OLLAMA_KEEP_ALIVE=24h"\n' | \
  sudo tee /etc/systemd/system/ollama.service.d/override.conf >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now ollama
for _ in $(seq 1 30); do
  curl -sf http://127.0.0.1:11434/api/tags >/dev/null && break
  sleep 1
done
ollama pull tev1
curl -sf http://127.0.0.1:11434/api/generate \
  -d '{"model":"tev1","prompt":"warmup","stream":false}' >/dev/null || true

echo "=== 3. Install uv ==="
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

echo "=== 4. Build /opt/bench-tools (Node 22 + pi + static rtk) ==="
sudo mkdir -p /opt/bench-tools
sudo chown -R ubuntu:ubuntu /opt/bench-tools
if [ ! -x /opt/bench-tools/bin/node ]; then
  NODE_VER="v22.14.0"
  curl -fsSL "https://nodejs.org/dist/${NODE_VER}/node-${NODE_VER}-linux-x64.tar.xz" | \
    tar -xJ --strip-components=1 -C /opt/bench-tools
fi
export PATH="/opt/bench-tools/bin:$PATH"
if [ ! -x /opt/bench-tools/bin/pi ]; then
  /opt/bench-tools/bin/npm install -g --prefix /opt/bench-tools @earendil-works/pi-coding-agent
fi
if [ ! -x /opt/bench-tools/bin/rtk ]; then
  RTK_URL=$(curl -fsSL https://api.github.com/repos/rtk-ai/rtk/releases/latest | \
    python3 -c "import json,sys; d=json.load(sys.stdin); \
print(next(a['browser_download_url'] for a in d['assets'] \
if 'x86_64-unknown-linux-musl' in a['name'] and a['name'].endswith('.tar.gz')))")
  curl -fsSL "$RTK_URL" | tar -xz -C /opt/bench-tools/bin rtk || true
  if [ ! -x /opt/bench-tools/bin/rtk ]; then
    TMP_RTK=$(mktemp -d)
    curl -fsSL "$RTK_URL" | tar -xz -C "$TMP_RTK"
    find "$TMP_RTK" -name rtk -type f -exec cp {} /opt/bench-tools/bin/rtk \;
    rm -rf "$TMP_RTK"
  fi
  chmod +x /opt/bench-tools/bin/rtk
fi

echo "=== 5. Create /opt/swebench-venv (swebench + datasets) ==="
sudo mkdir -p /opt/swebench-venv
sudo chown -R ubuntu:ubuntu /opt/swebench-venv
if [ ! -x /opt/swebench-venv/bin/python ]; then
  uv venv /opt/swebench-venv --python 3.12
fi
uv pip install --python /opt/swebench-venv/bin/python swebench datasets

echo "=== 6. Sync thetarelay environment ==="
cd /home/ubuntu/thetarelay
uv sync --python 3.13 --locked --extra headroom --extra bedrock
echo "=== Bootstrap complete ==="
"""


def _aws(profile: str, region: str, *cmd: str, parse_json: bool = True) -> Any:
    full = ["aws", "--profile", profile, "--region", region, *cmd]
    if parse_json:
        full.extend(["--output", "json"])
    out = subprocess.check_output(full, text=True)
    if not parse_json:
        return out.strip()
    return json.loads(out) if out.strip() else {}


def _load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        raise SystemExit(f"no AWS state file at {STATE_PATH}; run `up` first")
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def _save_state(state: dict[str, Any]) -> None:
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def _ssh_base(state: dict[str, Any]) -> list[str]:
    return [
        "ssh",
        "-i",
        state["key_path"],
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-o",
        "ConnectTimeout=10",
        f"ubuntu@{state['public_ip']}",
    ]


def cmd_up(args: argparse.Namespace) -> None:
    if STATE_PATH.exists():
        state = _load_state()
        print(
            f"Existing state found: instance {state.get('instance_id')} ({state.get('public_ip')})"
        )
        return

    profile, region = args.profile, args.region
    run_id = secrets.token_hex(3)
    my_ip = httpx.get("https://checkip.amazonaws.com", timeout=10.0).text.strip()
    print(f"Detected public IP: {my_ip}/32")

    role_name = f"{PROJECT_TAG}-role-{run_id}"
    profile_name = f"{PROJECT_TAG}-profile-{run_id}"
    key_name = f"{PROJECT_TAG}-key-{run_id}"
    sg_name = f"{PROJECT_TAG}-sg-{run_id}"

    # 1. Temporary IAM Role + Instance Profile (Bedrock Invoke only)
    trust_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "ec2.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
    )
    bedrock_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "bedrock:InvokeModel",
                        "bedrock:InvokeModelWithResponseStream",
                    ],
                    "Resource": "*",
                }
            ],
        }
    )
    print(f"Creating IAM role {role_name} and instance profile {profile_name}...")
    _aws(
        profile,
        region,
        "iam",
        "create-role",
        "--role-name",
        role_name,
        "--assume-role-policy-document",
        trust_policy,
    )
    _aws(
        profile,
        region,
        "iam",
        "put-role-policy",
        "--role-name",
        role_name,
        "--policy-name",
        "BedrockInvokeOnly",
        "--policy-document",
        bedrock_policy,
        parse_json=False,
    )
    _aws(profile, region, "iam", "create-instance-profile", "--instance-profile-name", profile_name)
    _aws(
        profile,
        region,
        "iam",
        "add-role-to-instance-profile",
        "--instance-profile-name",
        profile_name,
        "--role-name",
        role_name,
        parse_json=False,
    )

    # 2. Local ED25519 SSH keypair
    SSH_DIR.mkdir(parents=True, exist_ok=True)
    key_path = SSH_DIR / f"id_ed25519_{run_id}"
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(key_path), "-q"], check=True)
    key_path.chmod(0o600)
    pub_path = SSH_DIR / f"id_ed25519_{run_id}.pub"
    if not pub_path.read_text(encoding="utf-8").strip():
        raise SystemExit(f"empty public key generated at {pub_path}")
    _aws(
        profile,
        region,
        "ec2",
        "import-key-pair",
        "--key-name",
        key_name,
        "--public-key-material",
        f"fileb://{pub_path}",
    )

    # 3. Temporary Security Group (SSH 22 from current IP only)
    sg = _aws(
        profile,
        region,
        "ec2",
        "create-security-group",
        "--group-name",
        sg_name,
        "--description",
        "Temporary SSH access for ThetaRelay SWE-bench eval",
        "--vpc-id",
        args.vpc_id,
    )
    sg_id = sg["GroupId"]
    _aws(
        profile,
        region,
        "ec2",
        "authorize-security-group-ingress",
        "--group-id",
        sg_id,
        "--protocol",
        "tcp",
        "--port",
        "22",
        "--cidr",
        f"{my_ip}/32",
    )

    state: dict[str, Any] = {
        "run_id": run_id,
        "profile": profile,
        "region": region,
        "role_name": role_name,
        "profile_name": profile_name,
        "key_name": key_name,
        "key_path": str(key_path),
        "sg_id": sg_id,
        "instance_id": "",
        "public_ip": "",
    }
    _save_state(state)

    # Wait briefly for IAM instance profile propagation before RunInstances.
    print("Waiting 12s for IAM instance profile propagation...")
    time.sleep(12)

    bdm = json.dumps(
        [
            {
                "DeviceName": "/dev/sda1",
                "Ebs": {
                    "VolumeSize": args.volume_gb,
                    "VolumeType": "gp3",
                    "DeleteOnTermination": True,
                },
            }
        ]
    )
    tags = json.dumps(
        [
            {
                "ResourceType": "instance",
                "Tags": [
                    {"Key": "Name", "Value": PROJECT_TAG},
                    {"Key": "Project", "Value": PROJECT_TAG},
                ],
            }
        ]
    )
    print(f"Launching {args.instance_type} ({args.ami})...")
    run_res = _aws(
        profile,
        region,
        "ec2",
        "run-instances",
        "--image-id",
        args.ami,
        "--instance-type",
        args.instance_type,
        "--key-name",
        key_name,
        "--security-group-ids",
        sg_id,
        "--iam-instance-profile",
        f"Name={profile_name}",
        "--block-device-mappings",
        bdm,
        "--metadata-options",
        "HttpTokens=required,HttpPutResponseHopLimit=1",
        "--instance-initiated-shutdown-behavior",
        "terminate",
        "--tag-specifications",
        tags,
    )
    instance_id = run_res["Instances"][0]["InstanceId"]
    state["instance_id"] = instance_id
    _save_state(state)
    print(f"Instance launched: {instance_id}. Waiting for running state...")

    subprocess.run(
        [
            "aws",
            "--profile",
            profile,
            "--region",
            region,
            "ec2",
            "wait",
            "instance-running",
            "--instance-ids",
            instance_id,
        ],
        check=True,
    )
    desc = _aws(profile, region, "ec2", "describe-instances", "--instance-ids", instance_id)
    public_ip = desc["Reservations"][0]["Instances"][0]["PublicIpAddress"]
    state["public_ip"] = public_ip
    _save_state(state)
    print(f"Instance running at {public_ip}. Waiting for SSH...")

    for _ in range(40):
        res = subprocess.run(
            [*_ssh_base(state), "echo ready"], capture_output=True, text=True, check=False
        )
        if res.returncode == 0 and "ready" in res.stdout:
            print(f"SSH ready on ubuntu@{public_ip}")
            return
        time.sleep(5)
    raise SystemExit(f"SSH did not become ready on {public_ip}")


def _rsync_code(state: dict[str, Any]) -> None:
    ssh_cmd = (
        f"ssh -i {shlex.quote(state['key_path'])} "
        "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null"
    )
    subprocess.run(
        [
            "rsync",
            "-az",
            "--delete",
            "--exclude",
            ".git/",
            "--exclude",
            ".venv/",
            "--exclude",
            "__pycache__/",
            "--exclude",
            "scripts/swebench_eval/results/",
            "--exclude",
            "scripts/swebench_eval/.ssh/",
            "--exclude",
            "scripts/swebench_eval/.aws-state.json",
            "-e",
            ssh_cmd,
            f"{REPO}/",
            f"ubuntu@{state['public_ip']}:/home/ubuntu/thetarelay/",
        ],
        check=True,
    )


def cmd_bootstrap(_: argparse.Namespace) -> None:
    state = _load_state()
    print(f"Syncing repo to ubuntu@{state['public_ip']}...")
    _rsync_code(state)
    print("Running bootstrap script on EC2...")
    subprocess.run(
        [*_ssh_base(state), "bash -s"],
        input=BOOTSTRAP_SCRIPT,
        text=True,
        check=True,
    )


def cmd_push_results(_: argparse.Namespace) -> None:
    """Push local scripts/swebench_eval/results/ up to EC2 to preserve prior arms before running."""
    state = _load_state()
    local_results = HERE / "results"
    if not local_results.exists():
        raise SystemExit(f"no local results directory at {local_results}")
    subprocess.run(
        [*_ssh_base(state), "mkdir -p /home/ubuntu/thetarelay/scripts/swebench_eval/results"],
        check=True,
    )
    ssh_cmd = (
        f"ssh -i {shlex.quote(state['key_path'])} "
        "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null"
    )
    subprocess.run(
        [
            "rsync",
            "-az",
            "--exclude",
            "swebench_runs/",
            "--exclude",
            "*.baseline60.*",
            "-e",
            ssh_cmd,
            f"{local_results}/",
            f"ubuntu@{state['public_ip']}:/home/ubuntu/thetarelay/scripts/swebench_eval/results/",
        ],
        check=True,
    )
    print(f"Pushed local results from {local_results} to ubuntu@{state['public_ip']}")


def cmd_sync(_: argparse.Namespace) -> None:
    state = _load_state()
    local_results = HERE / "results"
    local_results.mkdir(parents=True, exist_ok=True)
    ssh_cmd = (
        f"ssh -i {shlex.quote(state['key_path'])} "
        "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null"
    )
    subprocess.run(
        [
            "rsync",
            "-az",
            "-e",
            ssh_cmd,
            f"ubuntu@{state['public_ip']}:/home/ubuntu/thetarelay/scripts/swebench_eval/results/",
            f"{local_results}/",
        ],
        check=True,
    )
    print(f"Synced results to {local_results}")


def cmd_ssh(args: argparse.Namespace) -> None:
    state = _load_state()
    subprocess.run([*_ssh_base(state), args.command], check=True)


def cmd_link_bedrock(args: argparse.Namespace) -> None:
    """Create a temporary cross-account Bedrock role in `--bedrock-profile` for the EC2 host."""
    state = _load_state()
    ec2_profile, region = state["profile"], state["region"]
    bedrock_profile = args.bedrock_profile
    run_id = state["run_id"]
    ec2_role_name = state["role_name"]

    ec2_acct = str(_aws(ec2_profile, region, "sts", "get-caller-identity", "--query", "Account"))
    bedrock_acct = str(
        _aws(bedrock_profile, region, "sts", "get-caller-identity", "--query", "Account")
    )
    ec2_role_arn = f"arn:aws:iam::{ec2_acct}:role/{ec2_role_name}"
    bedrock_role_name = f"{PROJECT_TAG}-bedrock-role-{run_id}"
    bedrock_role_arn = f"arn:aws:iam::{bedrock_acct}:role/{bedrock_role_name}"

    trust_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": ec2_role_arn},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
    )
    bedrock_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "bedrock:InvokeModel",
                        "bedrock:InvokeModelWithResponseStream",
                    ],
                    "Resource": "*",
                }
            ],
        }
    )
    assume_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "sts:AssumeRole",
                    "Resource": bedrock_role_arn,
                }
            ],
        }
    )

    print(f"Creating cross-account Bedrock role {bedrock_role_name} in {bedrock_profile}...")
    _aws(
        bedrock_profile,
        region,
        "iam",
        "create-role",
        "--role-name",
        bedrock_role_name,
        "--assume-role-policy-document",
        trust_policy,
    )
    _aws(
        bedrock_profile,
        region,
        "iam",
        "put-role-policy",
        "--role-name",
        bedrock_role_name,
        "--policy-name",
        "BedrockInvokeOnly",
        "--policy-document",
        bedrock_policy,
        parse_json=False,
    )
    print(f"Granting sts:AssumeRole on {ec2_role_name} in {ec2_profile}...")
    _aws(
        ec2_profile,
        region,
        "iam",
        "put-role-policy",
        "--role-name",
        ec2_role_name,
        "--policy-name",
        "AssumeBedrockRole",
        "--policy-document",
        assume_policy,
        parse_json=False,
    )

    state["bedrock_profile"] = bedrock_profile
    state["bedrock_role_name"] = bedrock_role_name
    state["bedrock_role_arn"] = bedrock_role_arn
    _save_state(state)

    aws_cfg = (
        f"[profile bedrock_hara]\n"
        f"role_arn = {bedrock_role_arn}\n"
        f"credential_source = Ec2InstanceMetadata\n"
        f"region = {region}\n"
    )
    subprocess.run(
        [*_ssh_base(state), "mkdir -p ~/.aws && cat > ~/.aws/config"],
        input=aws_cfg,
        text=True,
        check=True,
    )
    _rsync_code(state)
    print("Waiting 12s for cross-account IAM trust propagation...")
    time.sleep(12)
    print(f"Configured AWS_PROFILE=bedrock_hara -> {bedrock_role_arn} on EC2.")


def cmd_down(_: argparse.Namespace) -> None:
    state = _load_state()
    profile, region = state["profile"], state["region"]

    if iid := state.get("instance_id"):
        print(f"Terminating instance {iid}...")
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "ec2",
                "terminate-instances",
                "--instance-ids",
                iid,
            ],
            check=False,
        )
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "ec2",
                "wait",
                "instance-terminated",
                "--instance-ids",
                iid,
            ],
            check=False,
        )

    if sg_id := state.get("sg_id"):
        print(f"Deleting security group {sg_id}...")
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "ec2",
                "delete-security-group",
                "--group-id",
                sg_id,
            ],
            check=False,
        )

    if key_name := state.get("key_name"):
        print(f"Deleting EC2 key pair {key_name}...")
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "ec2",
                "delete-key-pair",
                "--key-name",
                key_name,
            ],
            check=False,
        )

    profile_name = state.get("profile_name")
    role_name = state.get("role_name")
    if profile_name and role_name:
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "iam",
                "remove-role-from-instance-profile",
                "--instance-profile-name",
                profile_name,
                "--role-name",
                role_name,
            ],
            check=False,
        )
    if profile_name:
        print(f"Deleting instance profile {profile_name}...")
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "iam",
                "delete-instance-profile",
                "--instance-profile-name",
                profile_name,
            ],
            check=False,
        )
    if role_name:
        print(f"Deleting IAM role {role_name}...")
        for pname in ("BedrockInvokeOnly", "AssumeBedrockRole"):
            subprocess.run(
                [
                    "aws",
                    "--profile",
                    profile,
                    "--region",
                    region,
                    "iam",
                    "delete-role-policy",
                    "--role-name",
                    role_name,
                    "--policy-name",
                    pname,
                ],
                check=False,
            )
        subprocess.run(
            [
                "aws",
                "--profile",
                profile,
                "--region",
                region,
                "iam",
                "delete-role",
                "--role-name",
                role_name,
            ],
            check=False,
        )

    b_role = state.get("bedrock_role_name")
    b_prof = state.get("bedrock_profile")
    if b_role and b_prof:
        print(f"Deleting cross-account Bedrock IAM role {b_role} in {b_prof}...")
        subprocess.run(
            [
                "aws",
                "--profile",
                b_prof,
                "--region",
                region,
                "iam",
                "delete-role-policy",
                "--role-name",
                b_role,
                "--policy-name",
                "BedrockInvokeOnly",
            ],
            check=False,
        )
        subprocess.run(
            [
                "aws",
                "--profile",
                b_prof,
                "--region",
                region,
                "iam",
                "delete-role",
                "--role-name",
                b_role,
            ],
            check=False,
        )

    for p in (Path(state.get("key_path", "")), Path(state.get("key_path", "") + ".pub")):
        if p.is_file():
            p.unlink()
    STATE_PATH.unlink(missing_ok=True)

    rem = _aws(
        profile,
        region,
        "ec2",
        "describe-instances",
        "--filters",
        f"Name=tag:Project,Values={PROJECT_TAG}",
        "Name=instance-state-name,Values=pending,running,stopping,stopped",
        "--query",
        "Reservations[].Instances[].InstanceId",
    )
    print(f"Teardown complete. Active {PROJECT_TAG} instances remaining: {rem}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage temporary EC2 host for SWE-bench eval")
    sub = parser.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("up", help="Launch temporary g6.xlarge EC2 instance")
    u.add_argument("--profile", default=DEFAULT_PROFILE)
    u.add_argument("--region", default=DEFAULT_REGION)
    u.add_argument("--vpc-id", default=DEFAULT_VPC)
    u.add_argument("--ami", default=DEFAULT_AMI)
    u.add_argument("--instance-type", default=DEFAULT_INSTANCE_TYPE)
    u.add_argument("--volume-gb", type=int, default=DEFAULT_VOLUME_GB)

    sub.add_parser("bootstrap", help="Sync code and install Ollama/tev1, pi, rtk, swebench")
    lb = sub.add_parser(
        "link-bedrock", help="Attach temporary cross-account Bedrock role to EC2 host"
    )
    lb.add_argument("--bedrock-profile", required=True)
    sub.add_parser(
        "push-results", help="Push local scripts/swebench_eval/results/ up to EC2 before running"
    )
    sub.add_parser("sync", help="Sync results/ from EC2 to local scripts/swebench_eval/results/")
    s = sub.add_parser("ssh", help="Run a command on the EC2 host over SSH")
    s.add_argument("command")
    sub.add_parser("down", help="Terminate EC2 and delete temporary SG, keypair, and IAM roles")

    args = parser.parse_args()
    {
        "up": cmd_up,
        "bootstrap": cmd_bootstrap,
        "link-bedrock": cmd_link_bedrock,
        "push-results": cmd_push_results,
        "sync": cmd_sync,
        "ssh": cmd_ssh,
        "down": cmd_down,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
