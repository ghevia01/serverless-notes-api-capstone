# DynamoDB Single-Table Design

## Table: SnippetsTable

| Access Pattern | PK | SK | Notes |
|---|---|---|---|
| Get snippet by user + id | `USER#<sub>` | `SNIP#<timestamp>#<id>` | Main item |
| List snippets by user (sorted by time) | `USER#<sub>` | begins_with(`SNIP#`) | Query on PK, SK sorted |
| Snippet counter (global) | `COUNTER#global` | `COUNTER#snippets` | Atomic counter |

## Attribute Schema

| Attribute | Type | Description |
|---|---|---|
| PK | S | Partition key: `USER#<cognito_sub>` or `COUNTER#global` |
| SK | S | Sort key: `SNIP#<iso_timestamp>#<uuid>` or `COUNTER#snippets` |
| snippetId | S | UUID of the snippet |
| title | S | User-provided title |
| language | S | Programming language |
| s3Key | S | S3 object key for the snippet body |
| size | N | Size of the snippet in bytes |
| createdAt | S | ISO 8601 timestamp |
| count | N | Atomic counter value (counter items only) |

## Key Design Decisions

- **No GSI needed**: PK = user identity, SK sorted by timestamp gives chronological listing via Query with `begins_with("SNIP#")`.
- **Single table**: Snippet metadata and counters share the same table using different PK/SK patterns.
- **PAY_PER_REQUEST billing**: No capacity planning needed for a dev/demo workload.
- **Counter pattern**: Uses `ADD` expression for atomic increment, avoids race conditions.
