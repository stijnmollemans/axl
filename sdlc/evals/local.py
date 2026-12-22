#!/usr/bin/env python3
"""Run the primer evals on an open model on this computer. No account and no key.

Fetches the weights from Docker Hub (fetch_model.py), starts the server of llama-cpp-python on
this computer, asks the cases (run.py) and stops the server.

    pip install 'llama-cpp-python[server]'
    python sdlc/evals/local.py ai/llama3.2:3B-Q4_K_M --name "Llama 3.2 3B" --out result.json

Count on 2 to 10 minutes per model on four processor cores, and on as much free memory as the
file is large. Method and limits: docs/models.md.
"""
import argparse
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fetch_model  # noqa: E402
import run  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model", help="repository:tag on Docker Hub, for example ai/llama3.2:3B-Q4_K_M")
    ap.add_argument("--sha256", help="refuse weights with another SHA-256")
    ap.add_argument("--dir", default=os.path.join(os.path.expanduser("~"), ".cache", "axl-evals"), help="where the weights are kept")
    ap.add_argument("--name", help="how to call the model in the result")
    ap.add_argument("--out", help="write the full result here as JSON")
    ap.add_argument("--cases", help="another file of cases than sdlc/evals/cases.json")
    ap.add_argument("--primer", help="see run.py: another text than PRIMER.md")
    ap.add_argument("--chat", action="store_true", help="see run.py: example turns before each question")
    ap.add_argument("--correct", action="store_true", help="see run.py: one correction, graded apart")
    ap.add_argument("--min", default="0.8")
    ap.add_argument("--timeout", default="600")
    args = ap.parse_args(argv)
    repo, _, tag = args.model.partition(":")
    os.makedirs(args.dir, exist_ok=True)
    path = os.path.join(args.dir, (repo + "-" + (tag or "latest")).replace("/", "-") + ".gguf")
    digest = fetch_model.fetch(repo, tag or "latest", path, args.sha256)
    port = free_port()
    server = subprocess.Popen([sys.executable, "-m", "llama_cpp.server", "--model", path, "--model_alias", "local",
                               "--n_ctx", "8192", "--host", "127.0.0.1", "--port", str(port)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            if server.poll() is not None:
                print("local: the model server stopped. Either llama-cpp-python[server] is not installed, or the "
                      "model needs more memory than this computer has free.", file=sys.stderr)
                return 2
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2).close()  # nosec B310: this computer
                break
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        note = f"{args.model} ({digest[:19]}) with llama.cpp on a processor, temperature 0"
        cmd = ["--api", f"http://127.0.0.1:{port}/v1", "--model", "local", "--name", args.name or args.model,
               "--via", "local", "--max-tokens", "700", "--note", note, "--min", args.min, "--timeout", args.timeout]
        cmd += ["--out", args.out] if args.out else []
        cmd += ["--primer", args.primer] if args.primer else []
        cmd += (["--chat"] if args.chat else []) + (["--correct"] if args.correct else [])
        return run.main(cmd + (["--cases", args.cases] if args.cases else []))
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
