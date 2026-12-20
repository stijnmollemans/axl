#!/usr/bin/env python3
"""Fetch the weights of an open model from Docker Hub, as one GGUF file for llama.cpp.

Docker Hub keeps open models (Llama, Mistral, Gemma, Qwen, Phi) in the namespace `ai/`. No
account and no key are needed. The file is checked against the SHA-256 that the registry names,
and against yours when you give one.

    python sdlc/evals/fetch_model.py ai/llama3.2:3B-Q4_K_M llama.gguf
    python sdlc/evals/fetch_model.py ai/llama3.2:3B-Q4_K_M llama.gguf --sha256 9165...
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.request

AUTH = "https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
REGISTRY = "https://registry-1.docker.io/v2/{repo}/{kind}/{ref}"
GGUF = "application/vnd.docker.ai.gguf"
MANIFESTS = "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"


def _open(url, headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)  # nosec B310: https only, see above


def weights(repo, tag):
    """(digest, size, token) of the GGUF layer of repo:tag."""
    with _open(AUTH.format(repo=repo), {}) as r:
        token = json.load(r)["token"]
    with _open(REGISTRY.format(repo=repo, kind="manifests", ref=tag),
               {"Authorization": "Bearer " + token, "Accept": MANIFESTS}) as r:
        manifest = json.load(r)
    layers = [x for x in manifest.get("layers", ()) if x.get("mediaType", "").startswith(GGUF)]
    if len(layers) != 1:
        raise SystemExit(f"fetch_model: {repo}:{tag} has {len(layers)} GGUF files, expected one")
    return layers[0]["digest"], layers[0]["size"], token


def fetch(repo, tag, out, want=None):
    digest, size, token = weights(repo, tag)
    if want and digest != "sha256:" + want:
        raise SystemExit(f"fetch_model: {repo}:{tag} is {digest}, not the sha256 you asked for")
    if os.path.exists(out) and os.path.getsize(out) == size and _sha256(out) == digest:
        print(f"fetch_model: {out} is already {digest}")
        return digest
    h = hashlib.sha256()
    # the registry answers with a redirect to a store that must not see the registry token
    opener = urllib.request.build_opener(_DropAuthOnRedirect)
    req = urllib.request.Request(REGISTRY.format(repo=repo, kind="blobs", ref=digest),
                                 headers={"Authorization": "Bearer " + token})
    with opener.open(req, timeout=60) as r, open(out + ".part", "wb") as f:
        while True:
            block = r.read(1 << 20)
            if not block:
                break
            h.update(block)
            f.write(block)
    if "sha256:" + h.hexdigest() != digest:
        os.unlink(out + ".part")
        raise SystemExit(f"fetch_model: the download does not match {digest}")
    os.replace(out + ".part", out)
    print(f"fetch_model: {repo}:{tag} -> {out} ({size / 1e9:.1f} GB, {digest})")
    return digest


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header("Authorization")
            new.unredirected_hdrs.pop("Authorization", None)
        return new


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model", help="repository:tag on Docker Hub, for example ai/llama3.2:3B-Q4_K_M")
    ap.add_argument("out", help="where to write the GGUF file")
    ap.add_argument("--sha256", help="refuse any file with another SHA-256")
    args = ap.parse_args(argv)
    repo, _, tag = args.model.partition(":")
    fetch(repo, tag or "latest", args.out, args.sha256)
    return 0


if __name__ == "__main__":
    sys.exit(main())
