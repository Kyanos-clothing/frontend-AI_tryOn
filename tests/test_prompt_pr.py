import base64
import json

import httpx
import pytest

from kyanos_tryon.prompt_pr import (
    PROMPT_REPO_PATH,
    REPO_API,
    REPOSITORY,
    PromptAlreadyCurrent,
    publish_prompt,
)


def encoded_prompt(prompt):
    return base64.b64encode(json.dumps({"prompt": prompt}).encode()).decode()


def test_prompt_pr_retries_without_creating_another_commit():
    base = "a" * 40
    commit = "b" * 40
    prompt = "  Preserve the person’s identity.\nKeep the jacket unchanged."
    branch = None
    head = None
    attempts = 0

    def handle(request):
        nonlocal branch, head, attempts
        path = request.url.path
        if path == f"{REPO_API}/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": base}})
        if path == f"{REPO_API}/contents/{PROMPT_REPO_PATH}":
            ref = request.url.params["ref"]
            assert ref == base or (ref == branch and head == commit)
            return httpx.Response(200, json={"content": encoded_prompt("Old prompt" if ref == base else prompt)})
        if path.startswith(f"{REPO_API}/git/ref/heads/try-on-prompt/"):
            if head is None:
                return httpx.Response(404)
            assert path.endswith(branch)
            return httpx.Response(200, json={"object": {"sha": head}})
        if path == f"{REPO_API}/git/refs":
            assert head is None
            data = json.loads(request.content)
            assert data["sha"] == base
            branch = data["ref"].removeprefix("refs/heads/")
            assert branch.startswith("try-on-prompt/")
            head = base
            return httpx.Response(201, json={"object": {"sha": head}})
        if path == "/graphql":
            assert head == base
            data = json.loads(request.content)["variables"]["input"]
            assert data["branch"] == {"repositoryNameWithOwner": REPOSITORY, "refName": branch}
            assert data["expectedHeadOid"] == base
            [file] = data["fileChanges"]["additions"]
            assert file["path"] == PROMPT_REPO_PATH
            assert json.loads(base64.b64decode(file["contents"])) == {"prompt": prompt}
            head = commit
            return httpx.Response(200, json={"data": {"createCommitOnBranch": {"commit": {"oid": commit}}}})
        if path == f"{REPO_API}/pulls" and request.method == "POST":
            data = json.loads(request.content)
            assert data["head"] == branch and data["base"] == "main"
            attempts += 1
            if attempts == 1:
                raise httpx.ReadTimeout("GitHub response did not arrive", request=request)
            return httpx.Response(422)
        if path == f"{REPO_API}/pulls" and request.method == "GET":
            assert request.url.params["head"] == f"Kyanos-clothing:{branch}"
            assert request.url.params["base"] == "main"
            return httpx.Response(200, json=[{"number": 42}])
        raise AssertionError(f"Unexpected GitHub request: {request.method} {path}")

    with httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(httpx.ReadTimeout):
            publish_prompt(client, prompt)
        assert publish_prompt(client, prompt) == 42


def test_matching_prompt_does_not_change_github():
    def handle(request):
        assert request.method == "GET"
        if request.url.path == f"{REPO_API}/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "a" * 40}})
        assert request.url.path == f"{REPO_API}/contents/{PROMPT_REPO_PATH}"
        return httpx.Response(200, json={"content": encoded_prompt("Same prompt")})

    with (
        httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(handle)) as client,
        pytest.raises(PromptAlreadyCurrent),
    ):
        publish_prompt(client, "Same prompt")
