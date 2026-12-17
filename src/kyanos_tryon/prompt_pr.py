"""Open a pull request for a versioned try-on prompt through GitHub."""

import base64
import hashlib
import json
import subprocess
from pathlib import Path

import httpx

REPOSITORY = "Kyanos-clothing/frontend-AI_tryOn"
BASE_BRANCH = "main"
PROMPT_FILE = Path(__file__).with_name("prompts") / "try-on.json"
PROMPT_REPO_PATH = "src/kyanos_tryon/prompts/try-on.json"
REPO_API = f"/repos/{REPOSITORY}"
COMMIT_MESSAGE = "Update virtual try-on prompt"


class PromptAlreadyCurrent(Exception):
    """The selected prompt already matches the base branch."""


class PromptPullRequestError(Exception):
    """A GitHub error with a message suitable for the Studio."""


def open_prompt_pull_request(github_cli: str, prompt: str) -> int:
    try:
        auth = subprocess.run(
            [github_cli, "auth", "token", "--hostname", "github.com"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PromptPullRequestError("Sign in with 'gh auth login --hostname github.com' and try again.") from exc

    try:
        with httpx.Client(
            base_url="https://api.github.com",
            headers={"Authorization": f"Bearer {auth.stdout.strip()}", "Accept": "application/vnd.github+json"},
            timeout=httpx.Timeout(20, connect=5),
        ) as client:
            return publish_prompt(client, prompt)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        message = {
            401: "Sign in again with 'gh auth login --hostname github.com'.",
            403: "Check that your GitHub account can create branches and pull requests in the repository.",
            404: f"Check that your GitHub account can access {REPOSITORY}.",
        }.get(status, f"GitHub returned HTTP {status} while opening the prompt PR. Try again.")
        raise PromptPullRequestError(message) from exc
    except httpx.RequestError as exc:
        raise PromptPullRequestError("The Studio could not reach GitHub. Try again.") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise PromptPullRequestError("GitHub returned an unexpected response while opening the prompt PR.") from exc


def read_prompt(client: httpx.Client, ref: str) -> str | None:
    response = client.get(f"{REPO_API}/contents/{PROMPT_REPO_PATH}", params={"ref": ref})
    if response.status_code == 404:
        return None
    content = base64.b64decode(response.raise_for_status().json()["content"])
    return json.loads(content)["prompt"]


def publish_prompt(client: httpx.Client, prompt: str) -> int:
    base = client.get(f"{REPO_API}/git/ref/heads/{BASE_BRANCH}").raise_for_status().json()["object"]["sha"]
    if read_prompt(client, base) == prompt:
        raise PromptAlreadyCurrent

    # Keep a retry on the same branch, including when a previous request committed before timing out.
    fingerprint = hashlib.sha256(f"{base}\0{prompt}".encode()).hexdigest()[:20]
    branch = f"try-on-prompt/{fingerprint}"
    branch_ref = f"{REPO_API}/git/ref/heads/{branch}"
    response = client.get(branch_ref)
    if response.status_code == 404:
        response = client.post(f"{REPO_API}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base})
        if response.status_code in (409, 422):
            existing = client.get(branch_ref)
            if existing.is_success:
                response = existing
    head = response.raise_for_status().json()["object"]["sha"]

    if head == base:
        content = (json.dumps({"prompt": prompt}, ensure_ascii=False, indent=2) + "\n").encode()
        commit = client.post("/graphql", json={
            "query": """
                mutation ($input: CreateCommitOnBranchInput!) {
                    createCommitOnBranch(input: $input) { commit { oid } }
                }
            """,
            "variables": {"input": {
                "branch": {"repositoryNameWithOwner": REPOSITORY, "refName": branch},
                "expectedHeadOid": base,
                "message": {"headline": COMMIT_MESSAGE},
                "fileChanges": {"additions": [{
                    "path": PROMPT_REPO_PATH,
                    "contents": base64.b64encode(content).decode("ascii"),
                }]},
            }},
        }).raise_for_status().json()
        if not (commit.get("data") or {}).get("createCommitOnBranch") and read_prompt(client, branch) != prompt:
            raise PromptPullRequestError("GitHub could not commit the prompt. Check the repository's branch permissions.")
    elif read_prompt(client, branch) != prompt:
        raise PromptPullRequestError("The prompt branch changed on GitHub. Review the branch before trying again.")

    response = client.post(f"{REPO_API}/pulls", json={
        "title": COMMIT_MESSAGE,
        "head": branch,
        "base": BASE_BRANCH,
        "body": "Updates the versioned default try-on prompt from Kyanos Studio.",
    })
    if response.status_code == 422:
        owner = REPOSITORY.split("/", 1)[0]
        existing = client.get(f"{REPO_API}/pulls", params={"head": f"{owner}:{branch}", "base": BASE_BRANCH})
        if existing.is_success and existing.json():
            return existing.json()[0]["number"]
    return response.raise_for_status().json()["number"]
