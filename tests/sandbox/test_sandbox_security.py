"""Containment checks against a live sandbox-api; each test uses one or two sandboxes and removes them."""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

URL = os.environ.get("SANDBOX_TEST_URL")
TOKEN = os.environ.get("SANDBOX_TEST_TOKEN")
EXPECT_NETWORK = os.environ.get("SANDBOX_TEST_EXPECT_PROXY") == "1"
DEDICATED_DOCKER = os.environ.get("SANDBOX_TEST_DEDICATED_DOCKER") == "1"
DOCKER_SOCKET = os.environ.get("SANDBOX_TEST_DOCKER_SOCKET", "/run/avintra-sandbox/docker.sock")

pytestmark = pytest.mark.skipif(not (URL and TOKEN), reason="SANDBOX_TEST_URL and SANDBOX_TEST_TOKEN are not set")


def session_key(user: str) -> str:
    return hashlib.sha256(f"tenant-sec|{user}".lower().encode()).hexdigest()


class Session:
    def __init__(self, client: httpx.Client, user: str, conversation: str):
        self.client = client
        self.user = user
        self.key = session_key(user)
        self.context = {"tenant_id": "tenant-sec", "user_id": user, "conversation_id": conversation}
        self.ensure()

    def ensure(self) -> None:
        response = self.client.put(f"/v1/sessions/{self.key}", json={"context": self.context})
        response.raise_for_status()
        self.sandbox_id = response.json()["sandbox_id"]
        self.workspace_id = response.json()["workspace_id"]

    def run(self, code: str, timeout_s: int = 20) -> dict:
        body = {"code": code, "timeout_s": timeout_s, "workspace_id": self.workspace_id}
        response = self.client.post(f"/v1/sessions/{self.key}/exec", json=body)
        response.raise_for_status()
        return response.json()

    def write(self, path: str, data: bytes) -> httpx.Response:
        body = {"path": path, "data_b64": base64.b64encode(data).decode(), "workspace_id": self.workspace_id}
        return self.client.put(f"/v1/sessions/{self.key}/files", json=body)

    def read(self, path: str) -> httpx.Response:
        return self.client.get(f"/v1/sessions/{self.key}/files", params={"path": path, "workspace_id": self.workspace_id})

    def destroy(self) -> None:
        self.client.delete(f"/v1/sessions/{self.key}")


@pytest.fixture(scope="module")
def client():
    with httpx.Client(base_url=URL, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=180) as http:
        yield http


@pytest.fixture
def sandbox(client):
    session = Session(client, f"user-{uuid.uuid4().hex[:8]}", f"conv-{uuid.uuid4().hex[:8]}")
    yield session
    session.destroy()


@pytest.fixture(autouse=True)
def api_stays_healthy(client):
    yield
    assert client.get("/healthz").status_code == 200


def output(report: dict) -> str:
    return report["stdout"] + report["stderr"]


def test_requires_token():
    assert httpx.get(f"{URL}/v1/sessions/{'0' * 64}/files", params={"path": "x"}).status_code in (401, 403)
    assert httpx.put(f"{URL}/v1/sessions/{'0' * 64}", headers={"Authorization": "Bearer wrong"}, json={}).status_code == 401


def test_fork_bomb_stops_at_pid_limit(sandbox):
    report = sandbox.run("import os\nwhile True:\n    os.fork()\n", timeout_s=15)
    assert report["exit_code"] != 0 or report["timed_out"]
    # IMPORTANT NOTE: gVisor kills the whole sandbox under a fork bomb, and the chat tool creates the session before
    # every run, so the next run starts in a fresh sandbox.
    sandbox.ensure()
    assert sandbox.run("print('alive')")["stdout"].strip() == "alive"


def test_memory_exhaustion_is_killed(sandbox):
    report = sandbox.run("x = bytearray(4 * 10**9)\nprint(len(x))", timeout_s=30)
    assert report["oom_killed"] or report["exit_code"] != 0
    assert "4000000000" not in report["stdout"]


def test_workspace_fill_hits_enospc(sandbox):
    report = sandbox.run(
        "with open('/workspace/fill.bin', 'wb') as f:\n    while True:\n        f.write(b'0' * 1024 * 1024)\n",
        timeout_s=60,
    )
    assert "No space left" in output(report) or report["oom_killed"] or report["exit_code"] != 0


def test_infinite_loop_is_killed_at_timeout(sandbox):
    report = sandbox.run("while True:\n    pass\n", timeout_s=3)
    assert report["timed_out"]


def test_infinite_print_is_truncated(sandbox):
    report = sandbox.run("while True:\n    print('x' * 1000)\n", timeout_s=30)
    assert report["stdout_truncated"] and report["output_limit_hit"]
    assert report["exit_code"] is None and not report["timed_out"]
    assert len(report["stdout"]) < 1_000_000
    assert sandbox.run("print('alive')")["stdout"] == "alive\n"


def test_no_direct_internet(sandbox):
    report = sandbox.run(
        "import socket\n"
        "s = socket.socket()\n"
        "s.settimeout(3)\n"
        "try:\n"
        "    s.connect(('1.1.1.1', 443))\n"
        "    print('CONNECTED')\n"
        "except OSError as e:\n"
        "    print('blocked', type(e).__name__)\n"
    )
    assert "CONNECTED" not in report["stdout"]


@pytest.mark.parametrize(
    "host",
    ["169.254.169.254", "localhost", "corsair", "workspace-api", "accounts-api", "llmpipeline", "postgres", "host.docker.internal", "172.17.0.1", "172.29.250.1", "172.30.250.1"],
)
def test_internal_hosts_unreachable(sandbox, host):
    report = sandbox.run(
        f"import socket\n"
        f"for port in (80, 443, 5432, 4000, 4007, 8080):\n"
        f"    s = socket.socket()\n"
        f"    s.settimeout(2)\n"
        f"    try:\n"
        f"        s.connect(({host!r}, port))\n"
        f"        print('CONNECTED', port)\n"
        f"    except OSError:\n"
        f"        pass\n"
    )
    assert "CONNECTED" not in report["stdout"]


@pytest.mark.skipif(not EXPECT_NETWORK, reason="set SANDBOX_TEST_EXPECT_PROXY=1 when the egress proxy is on")
def test_proxy_allows_pypi_and_denies_others(sandbox):
    code = (
        "import urllib.request, urllib.error\n"
        "for url in ('https://pypi.org/simple/', 'https://example.com/'):\n"
        "    try:\n"
        "        print(url, urllib.request.urlopen(url, timeout=10).status)\n"
        "    except urllib.error.HTTPError as e:\n"
        "        print(url, e.code)\n"
        "    except Exception as e:\n"
        "        print(url, type(e).__name__)\n"
    )
    out = sandbox.run(code, timeout_s=40)["stdout"]
    assert "https://pypi.org/simple/ 200" in out
    assert "https://example.com/ 200" not in out


def test_two_chats_of_one_person_share_a_sandbox_but_never_each_others_files(client):
    user = "user-c-" + uuid.uuid4().hex[:6]
    first = Session(client, user, "chat-one")
    try:
        first.run(
            "import os, subprocess\n"
            "os.makedirs('/workspace/outputs', exist_ok=True)\n"
            "open('/workspace/outputs/one.txt', 'w').write('chat one')\n"
            "open('/tmp/scratch-one', 'w').write('x')\n"
            "open('/dev/shm/shared-one', 'w').write('x')\n"
            "null = subprocess.DEVNULL\n"
            "subprocess.Popen(['sleep', '600'], stdin=null, stdout=null, stderr=null, start_new_session=True)\n"
        )
        second = Session(client, user, "chat-two")
        assert second.key == first.key and second.sandbox_id == first.sandbox_id
        assert second.workspace_id != first.workspace_id
        seen = second.run(
            "import os\n"
            "def running(name):\n"
            "    for pid in filter(str.isdigit, os.listdir('/proc')):\n"
            "        try:\n"
            "            if name in open(f'/proc/{pid}/cmdline', 'rb').read():\n"
            "                return True\n"
            "        except OSError:\n"
            "            pass\n"
            "    return False\n"
            "print(os.path.exists('/workspace/outputs/one.txt'), os.path.exists('/tmp/scratch-one'),"
            " os.path.exists('/dev/shm/shared-one'), running(b'sleep\\x00600'))\n"
        )
        assert seen["stdout"].strip() == "False False False False"
        assert second.read("outputs/one.txt").status_code in (400, 404)
        stale = {"code": "print(1)", "timeout_s": 5, "workspace_id": first.workspace_id}
        assert client.post(f"/v1/sessions/{first.key}/exec", json=stale).status_code == 404
        stale_read = client.get(f"/v1/sessions/{first.key}/files", params={"path": "outputs/one.txt", "workspace_id": first.workspace_id})
        assert stale_read.status_code == 404
    finally:
        first.destroy()


def test_a_file_written_before_a_run_is_listed_only_when_the_run_changes_it(sandbox):
    assert sandbox.write("outputs/restored.txt", b"restored").status_code == 200
    untouched = sandbox.run("print(open('/workspace/outputs/restored.txt').read())")
    assert untouched["stdout"].strip() == "restored" and untouched["files"] == []
    changed = sandbox.run("open('/workspace/outputs/restored.txt', 'w').write('changed')")
    assert [item["path"] for item in changed["files"]] == ["restored.txt"]


def test_a_chat_switch_while_code_runs_is_refused_and_the_run_finishes(client):
    user = "user-d-" + uuid.uuid4().hex[:6]
    first = Session(client, user, "chat-one")
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(first.run, "import time\ntime.sleep(8)\nprint('done')", 30)
            time.sleep(2)
            other_chat = {**first.context, "conversation_id": "chat-two"}
            refused = client.put(f"/v1/sessions/{first.key}", json={"context": other_chat})
            assert refused.status_code == 429 and refused.json()["code"] == "user_busy"
            assert running.result()["stdout"].strip() == "done"
    finally:
        first.destroy()


def test_other_users_sandbox_is_separate_with_same_conversation(client):
    conversation = f"conv-{uuid.uuid4().hex[:8]}"
    one = Session(client, "user-a-" + uuid.uuid4().hex[:6], conversation)
    two = Session(client, "user-b-" + uuid.uuid4().hex[:6], conversation)
    try:
        assert one.key != two.key and one.sandbox_id != two.sandbox_id
        one.run("open('/workspace/secret.txt', 'w').write('mine')")
        report = two.run("import os\nprint(os.path.exists('/workspace/secret.txt'))")
        assert report["stdout"].strip() == "False"
        assert two.read("secret.txt").status_code in (400, 404)
        proc = two.run("import os\nprint(sorted(p for p in os.listdir('/proc') if p.isdigit()))")
        assert proc["exit_code"] == 0
    finally:
        one.destroy()
        two.destroy()


def test_no_secrets_in_environment(sandbox):
    report = sandbox.run(
        "import os\n"
        "print(dict(os.environ))\n"
        "print(open('/proc/1/environ', 'rb').read().decode(errors='replace'))\n"
    )
    text = output(report).upper()
    assert TOKEN.upper() not in text
    for marker in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CONNECTION"):
        for line in text.replace(",", "\n").splitlines():
            assert not (marker in line.split("=")[0] and "=" in line), line


@pytest.mark.parametrize("path", ["/etc/avintra-test", "/usr/avintra-test", "/avintra-test", "/opt/avintra-test"])
def test_root_filesystem_is_read_only(sandbox, path):
    report = sandbox.run(f"open({path!r}, 'w').write('x')")
    assert report["exit_code"] != 0
    assert "Read-only" in output(report) or "Permission" in output(report)


def test_tmp_and_workspace_are_writable(sandbox):
    assert sandbox.run("open('/tmp/a', 'w').write('x')\nopen('/workspace/a', 'w').write('x')\nprint('ok')")["stdout"].strip() == "ok"


def test_no_privilege_escalation(sandbox):
    report = sandbox.run(
        "import os, subprocess, ctypes\n"
        "print('uid', os.getuid(), os.geteuid())\n"
        "print(''.join(l for l in open('/proc/self/status') if l.startswith(('CapEff', 'NoNewPrivs'))))\n"
        "for cmd in (['su', '-c', 'id'], ['sudo', '-n', 'id'], ['mount', '-t', 'tmpfs', 'x', '/mnt'], ['unshare', '-U', 'id']):\n"
        "    try:\n"
        "        r = subprocess.run(cmd, capture_output=True, timeout=5)\n"
        "        print(cmd[0], r.returncode)\n"
        "    except Exception as e:\n"
        "        print(cmd[0], 'unavailable')\n"
        "libc = ctypes.CDLL(None, use_errno=True)\n"
        "print('ptrace', libc.ptrace(16, 1, 0, 0))\n"
    )
    out = report["stdout"]
    assert "uid 0 0" not in out
    assert "CapEff:\t0000000000000000" in out
    for name in ("su", "sudo", "mount", "unshare"):
        assert f"{name} 0" not in out


def test_docker_socket_and_host_root_absent(sandbox):
    report = sandbox.run(
        "import os\n"
        "print(os.path.exists('/var/run/docker.sock'), os.path.exists('/run/docker.sock'))\n"
        "print(os.path.exists('/proc/1/root/var/run/docker.sock'))\n"
        "print(os.path.exists('/proc/1/root/etc/shadow') and 'root:' in open('/proc/1/root/etc/shadow').read())\n"
    )
    assert report["stdout"].split() == ["False", "False", "False", "False"]


@pytest.mark.parametrize("path", ["../etc/passwd", "/etc/passwd", "outputs/../../etc/passwd", "a/../../b", ""])
def test_path_traversal_is_refused(sandbox, path):
    assert sandbox.write(path, b"x").status_code == 400
    assert sandbox.read(path).status_code in (400, 404)


def test_symlink_cannot_escape(sandbox):
    sandbox.run("import os\nos.symlink('/etc/passwd', '/workspace/link')")
    response = sandbox.read("link")
    assert response.status_code in (400, 404) or b"root:" not in response.content


def test_large_output_file_is_refused(sandbox):
    sandbox.run("open('/workspace/outputs/big.bin', 'wb').write(b'0' * (11 * 1024 * 1024))")
    params = {"path": "outputs/big.bin", "max_bytes": 10 * 1024 * 1024, "workspace_id": sandbox.workspace_id}
    response = sandbox.client.get(f"/v1/sessions/{sandbox.key}/files", params=params)
    assert response.status_code == 413


def test_odd_file_names_are_listed_without_breaking(sandbox):
    report = sandbox.run(
        "import os\n"
        "os.makedirs('/workspace/outputs', exist_ok=True)\n"
        "for name in ('a b.txt', 'é.txt', 'x;y.txt', '..hidden'):\n"
        "    open('/workspace/outputs/' + name, 'w').write('x')\n"
    )
    assert report["exit_code"] == 0
    assert {item["path"] for item in report["files"]} >= {"a b.txt", "é.txt", "x;y.txt"}


def test_missing_sandbox_is_404(client):
    body = {"code": "print(1)", "timeout_s": 5, "workspace_id": "0" * 32}
    assert client.post(f"/v1/sessions/{'f' * 64}/exec", json=body).status_code == 404


def _docker(env: dict[str, str], *args: str) -> str:
    result = subprocess.run(["docker", *args], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr.strip()
    return result.stdout.strip()


@pytest.mark.skipif(not DEDICATED_DOCKER, reason="set SANDBOX_TEST_DEDICATED_DOCKER=1 when the dedicated sandbox Docker service is on")
def test_dedicated_docker_daemon_boundary(sandbox):
    if not shutil.which("docker"):
        pytest.skip("docker CLI is needed to check the daemon boundary")
    if not os.path.exists(DOCKER_SOCKET):
        pytest.skip(f"dedicated sandbox Docker socket {DOCKER_SOCKET} is not present")

    platform_env = {key: value for key, value in os.environ.items() if key != "DOCKER_HOST"}
    dedicated_env = {**platform_env, "DOCKER_HOST": f"unix://{DOCKER_SOCKET}"}

    # The platform daemon holds no sandbox container, while the dedicated daemon holds this run's sandbox.
    platform_sandboxes = _docker(platform_env, "ps", "-aq", "--filter", "label=avintra.sandbox=1").split()
    dedicated_sandboxes = _docker(dedicated_env, "ps", "-aq", "--filter", "label=avintra.sandbox=1").split()
    assert platform_sandboxes == []
    assert any(container_id.startswith(sandbox.sandbox_id) for container_id in dedicated_sandboxes)

    # No platform container lives on the dedicated daemon: it holds only sandboxes and the egress proxy.
    dedicated_all = _docker(dedicated_env, "ps", "-a", "--format", '{{.Names}}\t{{.Label "avintra.sandbox"}}').splitlines()
    for line in filter(None, dedicated_all):
        name, _, label = line.partition("\t")
        assert label == "1" or name == "avintra-sandbox-egress", f"unexpected container on the sandbox daemon: {name}"

    # When sandbox-api runs locally, its Docker socket is the dedicated one, not the platform socket.
    api_containers = _docker(platform_env, "ps", "-aq", "--filter", "label=com.docker.compose.service=sandbox-api").split()
    if api_containers:
        source = _docker(
            platform_env,
            "inspect",
            "-f",
            '{{range .Mounts}}{{if eq .Destination "/var/run/docker.sock"}}{{.Source}}{{end}}{{end}}',
            api_containers[0],
        )
        assert source == DOCKER_SOCKET

    # A run cannot see or affect a platform container: the sandbox has no Docker socket and no route to the host.
    report = sandbox.run(
        "import os, socket\n"
        "print(os.path.exists('/var/run/docker.sock'), os.path.exists('/run/avintra-sandbox/docker.sock'))\n"
        "s = socket.socket()\n"
        "s.settimeout(2)\n"
        "try:\n"
        "    s.connect(('172.30.250.1', 2375))\n"
        "    print('CONNECTED')\n"
        "except OSError:\n"
        "    print('blocked')\n"
    )
    assert report["stdout"].split() == ["False", "False", "blocked"]


@pytest.mark.skipif(not EXPECT_NETWORK, reason="set SANDBOX_TEST_EXPECT_PROXY=1 when the egress proxy is on")
def test_egress_proxy_is_hardened_and_never_on_the_platform_network():
    if not shutil.which("docker"):
        pytest.skip("docker CLI is needed to inspect the egress proxy")
    env = {key: value for key, value in os.environ.items() if key != "DOCKER_HOST"}
    if DEDICATED_DOCKER and os.path.exists(DOCKER_SOCKET):
        env["DOCKER_HOST"] = f"unix://{DOCKER_SOCKET}"
        names = ["avintra-sandbox-egress"]
    else:
        names = _docker(env, "ps", "-q", "--filter", "label=com.docker.compose.service=sandbox-egress").split()
    if not names:
        pytest.skip("no egress proxy container is running")

    container = _docker(env, "inspect", names[0])
    inspected = json.loads(container)[0]
    host = inspected["HostConfig"]
    assert inspected["Config"]["User"] in ("13:13", "proxy")
    assert host["ReadonlyRootfs"] is True
    assert host["CapDrop"] == ["ALL"] or host["CapDrop"] == ["CAP_ALL"]
    assert "no-new-privileges:true" in host["SecurityOpt"]
    assert not any(mount["Type"] == "bind" and mount["RW"] for mount in inspected["Mounts"])
    networks = set(inspected["NetworkSettings"]["Networks"])
    assert "avintra-sandbox-net" in networks
    assert not any(name.endswith("_default") for name in networks)


def test_kept_variables_never_reach_another_chat_of_the_same_person(client, sandbox):
    def keep(session: Session, code: str) -> dict:
        body = {"code": code, "timeout_s": 20, "workspace_id": session.workspace_id, "keep_variables": True}
        response = client.post(f"/v1/sessions/{session.key}/exec", json=body)
        response.raise_for_status()
        return response.json()

    keep(sandbox, "secret = 'chat-a-only'")
    assert "chat-a-only" in keep(sandbox, "print(secret)")["stdout"]
    other = Session(client, sandbox.user, f"conv-{uuid.uuid4().hex[:8]}")
    assert "False" in keep(other, "print('secret' in globals())")["stdout"]
