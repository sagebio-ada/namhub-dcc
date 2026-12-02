"""Look up NAMhub JSON schemas registered in Synapse."""

import requests

SCHEMA_ORG = "NAMhub"
REPO_ENDPOINT = "https://repo-prod.prod.sagebase.org/repo/v1"


def _version_key(version: str):
    return tuple(int(part) for part in version.split("."))


def list_schema_versions(schema_name: str, organization: str = SCHEMA_ORG) -> list[str]:
    """Return every registered semantic version of a schema, oldest first."""
    versions, token = [], None
    while True:
        body = {"organizationName": organization, "schemaName": schema_name}
        if token:
            body["nextPageToken"] = token
        response = requests.post(f"{REPO_ENDPOINT}/schema/version/list", json=body, timeout=30)
        response.raise_for_status()
        page = response.json()
        versions += [v["semanticVersion"] for v in page.get("page", []) if v.get("semanticVersion")]
        token = page.get("nextPageToken")
        if not token:
            break
    return sorted(versions, key=_version_key)


def schema_uri(
    schema_name: str, version: str | None = None, organization: str = SCHEMA_ORG
) -> str:
    """Return the registered URI for a schema, e.g. ``NAMhub-Landscape-4.1.0``.

    Uses the newest registered version when ``version`` is not given.
    """
    if version is None:
        versions = list_schema_versions(schema_name, organization)
        if not versions:
            raise ValueError(f"No registered versions found for {organization}-{schema_name}")
        version = versions[-1]
    return f"{organization}-{schema_name}-{version}"


def list_schema_names(organization: str = SCHEMA_ORG) -> list[str]:
    """Return the names of every schema registered under an organization."""
    names, token = [], None
    while True:
        body = {"organizationName": organization}
        if token:
            body["nextPageToken"] = token
        response = requests.post(f"{REPO_ENDPOINT}/schema/list", json=body, timeout=30)
        response.raise_for_status()
        page = response.json()
        names += [s["schemaName"] for s in page.get("page", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    return names
