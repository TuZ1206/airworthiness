"""Prepare and optionally run a disposable local-only copy of the official Dify Compose project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RELEASE = json.loads((HERE / "dify-release.json").read_text(encoding="utf-8"))
PROFILES = {"weaviate", "postgresql", "collaboration"}
PORT = 18783
SHARED = {"SECRET_KEY": "app", "DB_PASSWORD": "db", "REDIS_PASSWORD": "redis",
          "PLUGIN_DAEMON_KEY": "plugin", "INNER_API_KEY_FOR_PLUGIN": "inner",
          "WEAVIATE_API_KEY": "vector", "CODE_EXECUTION_API_KEY": "sandbox",
          "AGENT_BACKEND_API_TOKEN": "agent", "DIFY_AGENT_API_TOKEN": "agent"}
OVERRIDES = {
    "api": SHARED, "api_websocket": SHARED, "worker": SHARED, "worker_beat": SHARED,
    "db_postgres": {"POSTGRES_PASSWORD": "db"},
    "redis": {"REDIS_PASSWORD": "redis"},
    "weaviate": {"AUTHENTICATION_APIKEY_ALLOWED_KEYS": "vector"},
    "sandbox": {"API_KEY": "sandbox"},
    "plugin_daemon": {"SERVER_KEY": "plugin", "DIFY_INNER_API_KEY": "inner",
                      "DB_PASSWORD": "db", "REDIS_PASSWORD": "redis"},
    "agent_backend": {"DIFY_AGENT_SERVER_SECRET_KEY": "server", "DIFY_AGENT_API_TOKEN": "agent",
                      "DIFY_AGENT_PLUGIN_DAEMON_API_KEY": "plugin", "DIFY_AGENT_INNER_API_KEY": "inner"},
}


def load_official(folder):
    """Read only release-pinned, public template files. Never copy an existing installation's .env or storage."""
    files = {}
    for filename, blob in RELEASE["files"].items():
        file = folder / filename
        if not file.resolve().is_relative_to(folder.resolve()) or file.is_symlink():
            raise ValueError("untrusted source path")
        data = file.read_bytes()
        if hashlib.sha1(f"blob {len(data)}".encode() + b"\0" + data).hexdigest() != blob:
            raise ValueError(f"unexpected Dify release file: {filename}")
        files[filename] = data
    return files


def isolate(config):
    services = config["services"]
    active = {k: v for k, v in services.items() if not v.get("profiles") or PROFILES.intersection(v["profiles"])}
    for name, service in active.items():
        for key in ("profiles", "ports", "container_name"):
            service.pop(key, None)
        if any(k in service for k in ("network_mode", "privileged", "devices", "build", "extends", "pid")):
            raise ValueError("unsafe service")
        if name != "init_permissions":
            service["restart"] = "no"
        deps = service.get("depends_on")
        if isinstance(deps, dict):
            service["depends_on"] = {k: v for k, v in deps.items() if k in active}
        # Never consult an operator's optional environment overrides.
        if "env_file" in service:
            service["env_file"] = [
                f.replace("${VECTOR_STORE:-weaviate}", "weaviate") for item in service["env_file"]
                if (f := item.get("path") if isinstance(item, dict) else item).endswith(".defaults")
            ]
        for mount in service.get("volumes", []):
            source = mount.split(":")[0]
            if not (source.startswith(("./nginx/", "./ssrf_proxy/", "./volumes/")) or
                    source in config["volumes"]) or ".." in source or "docker.sock" in mount:
                raise ValueError("unexpected writable host path")
        env = service.setdefault("environment", {})
        if isinstance(env, list):
            env = service["environment"] = dict(v.split("=", 1) for v in env)
        for key, alias in OVERRIDES.get(name, {}).items():
            env[key] = "${SITP_" + alias.upper() + ":?temporary lab secret missing}"
        if name in {"api", "worker", "worker_beat", "api_websocket"}:
            env.update(CELERY_BROKER_URL="redis://:${SITP_REDIS:?required}@redis:6379/1",
                       CHECK_UPDATE_URL="", DISABLE_TELEMETRY="true")
        if name in {"agent_backend", "local_sandbox"}:
            env["DIFY_AGENT_LOCAL_SANDBOX_AUTH_TOKEN" if name == "agent_backend" else "SHELLCTL_AUTH_TOKEN"] = (
                "${SITP_SHELL:?required}")
    active["nginx"]["ports"] = [f"127.0.0.1:{PORT}:80"]
    networks = {k: {"internal": True, "driver": "bridge"} for k in (
        "default", "ssrf_proxy_network", "agent_sandbox_network", "local_sandbox_proxy_network")}
    return {"services": active, "networks": networks, "volumes": config["volumes"]}


def prepare(source, work):
    import yaml
    files = load_official(source)
    config = isolate(yaml.safe_load(files["docker-compose.yaml"]))
    project = Path(tempfile.mkdtemp(dir=work, prefix="sitp5-")).resolve()
    for name, data in files.items():
        if name != "docker-compose.yaml":
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    raw = json.dumps(config, indent=2).encode()
    (project / "compose.json").write_bytes(raw)
    (project / "empty.env").write_bytes(b"")
    state = {"project": project.name, "compose_sha256": hashlib.sha256(raw).hexdigest(),
             "version": RELEASE["version"], "port": PORT, "services": len(config["services"])}
    (project / "lab.json").write_text(json.dumps(state), encoding="utf-8")
    return project


def compose(project, *commands):
    project = project.resolve()
    state = json.loads((project / "lab.json").read_text(encoding="utf-8"))
    raw = (project / "compose.json").read_bytes()
    if (not re.fullmatch(r"sitp5-[a-z0-9_-]{8}", project.name) or state["project"] != project.name
            or state["compose_sha256"] != hashlib.sha256(raw).hexdigest() or (project / "empty.env").read_bytes()):
        raise ValueError("unrecognized lab project")
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "USERPROFILE", "SYSTEMROOT", "PROGRAMFILES", "TEMP", "TMP", "HOME",
                            "APPDATA", "LOCALAPPDATA", "WINDIR", "PATHEXT", "COMSPEC"}}
    for alias in {v for opts in OVERRIDES.values() for v in opts.values()} | {"shell"}:
        env["SITP_" + alias.upper()] = secrets.token_hex(32)

    def docker(*args):
        process = subprocess.run(["docker", *args], cwd=project, env=env, capture_output=True, timeout=900)
        if process.returncode:
            raise RuntimeError("Local Docker check or operation failed; output suppressed to protect credentials")
        return process.stdout.decode("utf-8").strip()

    context = json.loads(docker("context", "inspect"))[0]["Endpoints"]["docker"]["Host"]
    if not context.startswith(("unix:///", "npipe:////./pipe/")):
        raise RuntimeError("a local Docker context is required")
    version = docker("compose", "version", "--short").lstrip("v")
    if tuple(int(n) for n in version.split(".")[:2]) < (2, 35):
        raise RuntimeError("Dify 1.21.0 needs Docker Compose 2.35 or newer")
    args = ["compose", "--env-file", "empty.env", "-p", project.name, "-f", "compose.json"]
    resolved = json.loads(docker(*args, "config", "--format", "json"))
    ports = [(name, p.get("host_ip"), str(p.get("published")), p.get("target"))
             for name, spec in resolved["services"].items() for p in spec.get("ports", [])]
    if (ports != [("nginx", "127.0.0.1", str(PORT), 80)]
            or not all(network.get("internal") for network in resolved["networks"].values())):
        raise RuntimeError("refusing non-isolated network configuration")
    return docker(*args, *commands)


def check_live(project):
    if not (project / "started").is_file() or compose(project, "port", "nginx", "80") != f"127.0.0.1:{PORT}":
        raise RuntimeError("isolated project is not active")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "up", "check", "down"])
    parser.add_argument("folder", type=Path, help="work parent for prepare, generated project otherwise")
    parser.add_argument("--source", type=Path, help="official 1.21.0 docker/ directory")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    project = args.folder
    if args.action == "prepare":
        if not args.source:
            parser.error("--source must identify the pinned public release")
        project = prepare(args.source, args.folder)
        print(project)
        if args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            state = json.loads((project / "lab.json").read_text(encoding="utf-8"))
            state.update(verified_files=len(RELEASE["files"]), docker_cli=bool(shutil.which("docker")),
                         port_binding=f"127.0.0.1:{PORT}", live_test="not_run")
            (args.output / "dify-preflight.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    elif args.action == "up":
        # Never attach a newly generated secret set to an existing data directory.
        with (project / "attempted").open("x", encoding="utf-8") as flag:
            flag.write("single-use")
        compose(project, "up", "-d")
        (project / "started").touch()
        check_live(project)
    elif args.action == "check":
        check_live(project)
        print("Loopback endpoint verified.")
    else:
        compose(project, "down")
        (project / "started").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
