# Memory architecture

IMOS keeps separate stores for conversational continuity, user-approved memories, and task execution records.

## Conversation and project context

`IMOSContextManager` stores recent interaction summaries and project context in `~/.imos/context.json` (or the local `.imos` fallback). Recent history is used as context for later agent turns. Tool execution summaries are intentionally compact and redacted; raw file contents and command output are not copied into these progress summaries.

## User-approved memories

Users can explicitly create and manage small contextual facts or preferences:

```text
imos memory list
imos memory set preferred_editor "Use VS Code for this project."
imos memory get preferred_editor
imos memory delete preferred_editor
imos memory history --limit 30
```

The plain `imos memory` command retains its recent-history view. Memory values are stored locally and can be deleted by key. Credential-like keys and common secret patterns are rejected. Relevant memories are retrieved with simple lexical overlap and passed to the model as context, never as instructions. The agent can also list, get, set and delete memories conversationally; writes and deletes require explicit approval. This is lightweight retrieval, not a vector database or automatic model-weight training.

## Task journal

Task status and compact progress summaries live in `~/.imos/tasks.sqlite3`. Raw prompts are not copied into the task journal; a SHA-256 digest links the task record to its session without retaining prompt text. Use `imos tasks list/show/resume/cancel` to inspect and manage task execution state.

## Credentials

Model API keys are stored separately through the operating-system credential store or environment variables. They must not be placed in memory records, conversation summaries, or task journal fields.

## User control

Inspect, update, and delete explicit memories through the CLI. Deleting a memory removes that key from the local memory store; it does not delete conversation history or task records, which are separate data stores.
