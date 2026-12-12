"""Builds and writes the generated GitHub statistics summary."""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from stats.data_processor import code_language_edges


def build_summary(
    username: str,
    overview: Dict[str, Any],
    languages: Dict[str, Dict[str, Any]],
    top_repos: List[Tuple[str, str]],
    repos_data: List[Optional[Dict[str, Any]]],
    code_changes: Dict[str, Any],
) -> Dict[str, Any]:
    """Create the versioned public data representation of generated statistics."""
    total_language_bytes = sum(item.get("size", 0) for item in languages.values())
    language_summary = {}
    for name, item in sorted(
        languages.items(), key=lambda language: language[1].get("size", 0), reverse=True
    ):
        size = item.get("size", 0)
        language_summary[name] = {
            "bytes": size,
            "color": item.get("color"),
            "percentage": round(size / total_language_bytes * 100, 2)
            if total_language_bytes
            else 0.0,
        }

    featured_repositories = []
    for (owner, name), repository in zip(top_repos, repos_data):
        if not repository:
            featured_repositories.append(
                {"name_with_owner": f"{owner}/{name}", "available": False}
            )
            continue
        edges = code_language_edges(
            repository.get("languages", {}).get("edges", [])
        )
        language_bytes = sum(edge.get("size", 0) for edge in edges)
        featured_repositories.append(
            {
                "name_with_owner": f"{owner}/{name}",
                "available": True,
                "description": repository.get("description"),
                "languages": [
                    {
                        "name": edge["node"]["name"],
                        "color": edge["node"].get("color"),
                        "bytes": edge.get("size", 0),
                        "percentage": round(
                            edge.get("size", 0) / language_bytes * 100, 2
                        )
                        if language_bytes
                        else 0.0,
                    }
                    for edge in edges
                ],
            }
        )

    return {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": code_changes["status"],
        "profile": {"username": username, "public_only": True},
        "overview": overview,
        "language_statistics": {
            "unit": "bytes",
            "total": total_language_bytes,
            "languages": language_summary,
        },
        "code_changes": code_changes,
        "featured_repositories": featured_repositories,
    }


def write_summary(summary: Dict[str, Any], path: str = "data/stats.json") -> None:
    """Write formatted JSON, creating the root-level data directory as needed."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as summary_file:
        json.dump(summary, summary_file, indent=2, sort_keys=True)
        summary_file.write("\n")


def carry_over_failed_repos(
    code_changes: Dict[str, Any], previous_path: str = "data/stats.json"
) -> Dict[str, Any]:
    """Reuse the last published counts for repositories GitHub did not return.

    GitHub computes contributor statistics lazily, so a run can miss a repository
    while its cache is cold. Counts from the previous summary keep that
    repository's numbers in place; it is listed under ``carried_over`` instead of
    ``failures``, and the run is partial only if some repository has no counts.
    """
    if not code_changes.get("failures"):
        return code_changes
    try:
        with open(previous_path, encoding="utf-8") as previous_file:
            previous = json.load(previous_file)
    except (OSError, json.JSONDecodeError):
        return code_changes

    previous_counts = {
        repo["name_with_owner"]: repo
        for repo in previous.get("code_changes", {}).get("repositories", [])
    }
    totals = dict(code_changes["totals"])
    repositories = list(code_changes["repositories"])
    failures = []
    carried_over = list(code_changes.get("carried_over", []))
    for failure in code_changes["failures"]:
        old = previous_counts.get(failure["name_with_owner"])
        if not old:
            failures.append(failure)
            continue
        counts = {key: int(old.get(key, 0)) for key in totals}
        repositories.append({"name_with_owner": failure["name_with_owner"], **counts})
        for key in totals:
            totals[key] += counts[key]
        carried_over.append(
            {
                "name_with_owner": failure["name_with_owner"],
                "from": previous.get("generated_at"),
                "error": failure.get("error"),
            }
        )

    return {
        **code_changes,
        "status": "partial" if failures else "complete",
        "repositories_counted": len(repositories),
        "repositories_failed": len(failures),
        "totals": totals,
        "repositories": repositories,
        "failures": failures,
        "carried_over": carried_over,
    }
