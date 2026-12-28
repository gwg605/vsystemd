#!/usr/bin/env python3
"""Create a Gitea release and upload assets (standard library only)."""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid


def die(msg, code=1):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(code)


def api_request(url, token, method="GET", data=None, headers=None):
    req_headers = {
        "Accept": "application/json",
        "Authorization": "token " + token,
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            body = resp.read()
            return resp.status, body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise RuntimeError("HTTP %s %s %s: %s" % (exc.code, method, url, body))
    except urllib.error.URLError as exc:
        raise RuntimeError("request failed %s %s: %s" % (method, url, exc))


def get_release(api, repo, tag, token):
    url = "%s/repos/%s/releases/tags/%s" % (api, repo, urllib.parse.quote(tag, safe=""))
    try:
        _, body = api_request(url, token)
    except RuntimeError as exc:
        if "HTTP 404 " in str(exc):
            return None
        raise
    return json.loads(body.decode("utf-8"))


def create_release(api, repo, tag, name, body_text, token):
    payload = json.dumps(
        {
            "tag_name": tag,
            "name": name,
            "body": body_text,
            "draft": False,
            "prerelease": False,
        }
    ).encode("utf-8")
    _, body = api_request(
        "%s/repos/%s/releases" % (api, repo),
        token,
        method="POST",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    return json.loads(body.decode("utf-8"))


def upload_asset(api, repo, release_id, path, token):
    filename = os.path.basename(path)
    boundary = "----gitea-release-" + uuid.uuid4().hex
    with open(path, "rb") as fh:
        content = fh.read()
    head = (
        "--%s\r\n"
        'Content-Disposition: form-data; name="attachment"; filename="%s"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n" % (boundary, filename)
    ).encode("utf-8")
    tail = ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    data = head + content + tail
    url = "%s/repos/%s/releases/%s/assets?name=%s" % (
        api,
        repo,
        release_id,
        urllib.parse.quote(filename, safe=""),
    )
    _, resp_body = api_request(
        url,
        token,
        method="POST",
        data=data,
        headers={"Content-Type": "multipart/form-data; boundary=" + boundary},
    )
    return json.loads(resp_body.decode("utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Create a Gitea release and upload assets.")
    parser.add_argument("--url", default=os.environ.get("GITEA_URL", ""), help="Gitea base URL")
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITEA_REPOSITORY") or os.environ.get("GITHUB_REPOSITORY", ""),
        help="owner/repo",
    )
    parser.add_argument("--token", default=os.environ.get("GITEA_TOKEN", ""), help="API token")
    parser.add_argument("--tag", required=True, help="release tag")
    parser.add_argument("--name", default=None, help="release name (default: tag)")
    parser.add_argument("--body", default="", help="release body")
    parser.add_argument("--asset", action="append", default=[], help="file to upload (repeatable)")
    args = parser.parse_args(argv)

    url = (args.url or "").rstrip("/")
    if not url:
        die("Gitea URL is not set (--url or GITEA_URL)")
    if not args.repo:
        die("repository is not set (--repo or GITEA_REPOSITORY)")
    if not args.token:
        die("token is not set (--token or GITEA_TOKEN)")
    if not args.asset:
        die("no assets specified (--asset)")
    for path in args.asset:
        if not os.path.isfile(path):
            die("asset not found: " + path)
    api = url + "/api/v1"
    try:
        release = get_release(api, args.repo, args.tag, args.token)
        if release is None:
            print("creating release " + args.tag)
            release = create_release(
                api, args.repo, args.tag, args.name or args.tag, args.body, args.token
            )
        else:
            print("release already exists: " + args.tag)
        existing = set(a.get("name") for a in release.get("assets", []))
        release_id = release.get("id")
        if not release_id:
            die("release response has no id")
        for path in args.asset:
            name = os.path.basename(path)
            if name in existing:
                print("skipping existing asset: " + name)
                continue
            upload_asset(api, args.repo, release_id, path, args.token)
            print("uploaded: " + name)
    except RuntimeError as exc:
        die(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
