"""Web application adapters, loaded lazily to keep optional integrations isolated."""

from importlib import import_module
from typing import Any


_EXPORTS = {
    "AirtableAdapter": "airtable_adapter",
    "AsanaAdapter": "asana_adapter",
    "BrowserAdapter": "browser_adapter",
    "GoogleWorkspaceAdapter": "google_workspace_adapter",
    "JiraAdapter": "jira_adapter",
    "LinearAdapter": "linear_adapter",
    "MakeAdapter": "make_adapter",
    "Microsoft365Adapter": "microsoft365_adapter",
    "NotionAdapter": "notion_adapter",
    "RestApiAdapter": "rest_api_adapter",
    "TrelloAdapter": "trello_adapter",
    "ZapierAdapter": "zapier_adapter",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(f".{module_name}", __name__)
    value = getattr(module, name)
    globals()[name] = value
    return value
