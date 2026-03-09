#!/usr/bin/env python3
"""
GitHub Repository Contributor Analyser

Usage:
    python github_contributors.py --repos repos.txt --since 2024-01-01 --token ghp_xxx
    python github_contributors.py --repos repos.txt --since 2024-01-01 --token ghp_xxx --exclude team.txt
    python github_contributors.py --repos repos.txt --since 2024-01-01 --token ghp_xxx --verbose
    python github_contributors.py --repos repos.txt --since 2024-01-01 --token ghp_xxx --quiet
"""

import argparse
import csv
import logging
import sys
import time
from datetime import datetime, timezone  # timezone used for --since parsing

import requests

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

LOG = logging.getLogger("gh_contributors")


def configure_logging(verbose: bool, quiet: bool) -> None:
    if quiet:
        level = logging.ERROR
    elif verbose:
        level = logging.DEBUG
    else:
        level = logging.WARNING

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(level)


# ---------------------------------------------------------------------------
# GitHub API client
# ---------------------------------------------------------------------------

GITHUB_API = "https://api.github.com"
REQUEST_INTERVAL = 1.0  # seconds between requests


class GitHubClient:
    def __init__(self, token: str) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )
        self._last_request: float = 0.0

    def _wait(self) -> None:
        elapsed = time.monotonic() - self._last_request
        if elapsed < REQUEST_INTERVAL:
            time.sleep(REQUEST_INTERVAL - elapsed)

    def get(self, url: str, **kwargs) -> requests.Response:
        self._wait()
        LOG.debug("GET %s params=%s", url, kwargs.get("params"))
        response = self.session.get(url, **kwargs)
        self._last_request = time.monotonic()
        return response

    def paginate(self, url: str, **kwargs):
        """Yield all items across paginated responses."""
        params = dict(kwargs.pop("params", {}))
        params.setdefault("per_page", 100)
        page = 1
        while True:
            params["page"] = page
            response = self.get(url, params=params, **kwargs)
            if response.status_code == 404:
                LOG.warning("404 Not Found: %s", url)
                return
            response.raise_for_status()
            items = response.json()
            if not items:
                break
            yield from items
            if "next" not in response.links:
                break
            page += 1


# ---------------------------------------------------------------------------
# Data-gathering helpers
# ---------------------------------------------------------------------------

def get_contribution_counts(
    client: GitHubClient,
    owner: str,
    repo: str,
    since: datetime,
    excluded_users: set[str],
) -> tuple[int, int]:
    """
    In a single pass over all issues, issue comments, and PR review comments,
    return a tuple of:
      (total_contributors, new_sustained_contributors_since_date)

    total_contributors:
      Count of unique handles who have ever opened or commented on an issue
      or PR, excluding excluded_users.

    new_sustained_contributors_since_date:
      Count of unique handles (excluding excluded_users) whose 2nd such
      contribution falls on or after `since`.
    """
    # Map each handle to a sorted list of contribution timestamps.
    contributions: dict[str, list[datetime]] = {}

    def record(handle: str, dt: datetime) -> None:
        if handle not in excluded_users:
            contributions.setdefault(handle, []).append(dt)

    # Issues and PRs (the issues endpoint returns both).
    LOG.debug("Fetching issues for %s/%s", owner, repo)
    try:
        for issue in client.paginate(
            f"{GITHUB_API}/repos/{owner}/{repo}/issues",
            params={"state": "all", "sort": "created", "direction": "asc"},
        ):
            handle = (issue.get("user") or {}).get("login")
            created = issue.get("created_at")
            if handle and created:
                record(handle, datetime.fromisoformat(created.replace("Z", "+00:00")))
    except requests.HTTPError as exc:
        LOG.warning("Could not fetch issues for %s/%s: %s", owner, repo, exc)

    # Issue comments.
    LOG.debug("Fetching issue comments for %s/%s", owner, repo)
    try:
        for comment in client.paginate(
            f"{GITHUB_API}/repos/{owner}/{repo}/issues/comments",
            params={"sort": "created", "direction": "asc"},
        ):
            handle = (comment.get("user") or {}).get("login")
            created = comment.get("created_at")
            if handle and created:
                record(handle, datetime.fromisoformat(created.replace("Z", "+00:00")))
    except requests.HTTPError as exc:
        LOG.warning("Could not fetch issue comments for %s/%s: %s", owner, repo, exc)

    # PR review comments.
    LOG.debug("Fetching PR review comments for %s/%s", owner, repo)
    try:
        for comment in client.paginate(
            f"{GITHUB_API}/repos/{owner}/{repo}/pulls/comments",
            params={"sort": "created", "direction": "asc"},
        ):
            handle = (comment.get("user") or {}).get("login")
            created = comment.get("created_at")
            if handle and created:
                record(handle, datetime.fromisoformat(created.replace("Z", "+00:00")))
    except requests.HTTPError as exc:
        LOG.warning(
            "Could not fetch PR review comments for %s/%s: %s", owner, repo, exc
        )

    # Single pass over collected contributions to compute both counts.
    total_contributors = 0
    new_sustained = 0
    for handle, timestamps in contributions.items():
        total_contributors += 1
        timestamps.sort()
        if len(timestamps) >= 2 and timestamps[1] >= since:
            new_sustained += 1
            LOG.debug(
                "%s qualifies as sustained (2nd contribution: %s)",
                handle,
                timestamps[1].date(),
            )

    LOG.debug(
        "Total contributors for %s/%s: %d", owner, repo, total_contributors
    )
    LOG.debug(
        "New sustained contributors since %s: %d", since.date(), new_sustained
    )
    return total_contributors, new_sustained


def get_maintainer_count(
    client: GitHubClient,
    owner: str,
    repo: str,
    excluded_users: set[str],
) -> int:
    """
    Return the current count of collaborators with Maintain or Admin permission,
    excluding excluded_users.
    """
    url = f"{GITHUB_API}/repos/{owner}/{repo}/collaborators"
    maintainers: set[str] = set()
    try:
        for collab in client.paginate(url, params={"permission": "maintain"}):
            perm = collab.get("role_name", "")
            if perm in ("maintain", "admin"):
                maintainers.add(collab["login"])
        # The permission filter isn't always respected; also fetch admin explicitly.
        for collab in client.paginate(url, params={"permission": "admin"}):
            maintainers.add(collab["login"])
    except requests.HTTPError as exc:
        LOG.warning("Could not fetch collaborators for %s/%s: %s", owner, repo, exc)
    maintainers -= excluded_users
    LOG.debug("Maintainer count for %s/%s: %d", owner, repo, len(maintainers))
    return len(maintainers)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Count contributors for a list of GitHub repositories."
    )
    parser.add_argument(
        "--repos",
        required=True,
        metavar="FILE",
        help="Path to text file containing repos (one per line, org/repo format).",
    )
    parser.add_argument(
        "--since",
        required=True,
        metavar="DATE",
        help="Start date for the analysis window (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--token",
        required=True,
        metavar="TOKEN",
        help="GitHub personal access token.",
    )
    parser.add_argument(
        "--exclude",
        metavar="FILE",
        default=None,
        help="Optional path to a text file of GitHub handles to exclude (one per line).",
    )

    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose logging.",
    )
    verbosity.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Suppress all non-error log output.",
    )

    return parser.parse_args()


def load_repos(path: str) -> list[tuple[str, str]]:
    repos = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("/")
            if len(parts) != 2:
                LOG.warning("Skipping malformed repo line: %r", line)
                continue
            repos.append((parts[0], parts[1]))
    return repos


def load_excluded_users(path: str) -> set[str]:
    excluded = set()
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                excluded.add(line)
    return excluded


def main() -> None:
    args = parse_args()
    configure_logging(args.verbose, args.quiet)

    try:
        since = datetime.strptime(args.since, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        LOG.error("--since must be in YYYY-MM-DD format, got: %s", args.since)
        sys.exit(1)

    try:
        repos = load_repos(args.repos)
    except OSError as exc:
        LOG.error("Could not read repos file: %s", exc)
        sys.exit(1)

    if not repos:
        LOG.error("No valid repositories found in %s", args.repos)
        sys.exit(1)

    excluded_users: set[str] = set()
    if args.exclude:
        try:
            excluded_users = load_excluded_users(args.exclude)
            LOG.debug("Excluding %d handles: %s", len(excluded_users), excluded_users)
        except OSError as exc:
            LOG.error("Could not read exclusion file: %s", exc)
            sys.exit(1)

    client = GitHubClient(args.token)

    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=[
            "repository_url",
            "total_contributors",
            "new_sustained_contributors_since_date",
            "maintainer_count",
        ],
    )
    writer.writeheader()

    for owner, repo in repos:
        repo_url = f"https://github.com/{owner}/{repo}"
        LOG.debug("Processing %s", repo_url)

        try:
            total, new_sustained = get_contribution_counts(
                client, owner, repo, since, excluded_users
            )
        except Exception as exc:
            LOG.warning("Skipping %s due to error: %s", repo_url, exc)
            continue

        try:
            maintainers = get_maintainer_count(
                client, owner, repo, excluded_users
            )
        except Exception as exc:
            LOG.warning("Skipping %s due to error: %s", repo_url, exc)
            continue

        writer.writerow(
            {
                "repository_url": repo_url,
                "total_contributors": total,
                "new_sustained_contributors_since_date": new_sustained,
                "maintainer_count": maintainers,
            }
        )
        sys.stdout.flush()
        LOG.debug("Done with %s", repo_url)


if __name__ == "__main__":
    main()