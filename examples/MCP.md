# Optional MCP setup for an approved Dev pilot

This is documentation, **not** an auto-loaded MCP file. Local authoring needs no server. Before enabling live tools, select approved versions and a least-privilege Dev-only account, review tenant policy and require client approval for writes. Never paste tokens into the plugin, a prompt or a repository. Keep unused servers disabled. This package has no credentials or tenant-specific settings.

Illustrative client entries (replace both version placeholders before configuring anything in your client; adapt transport syntax to that client):

```json
{
  "mcpServers": {
    "fabric-core": {
      "type": "http",
      "url": "https://api.fabric.microsoft.com/v1/mcp/core"
    },
    "datafactory": {
      "type": "stdio",
      "command": "dnx",
      "args": ["Microsoft.DataFactory.MCP", "--version", "<approved-nuget-version>", "--yes"]
    },
    "fabric-local": {
      "type": "stdio",
      "command": "npx",
      "args": ["-y", "@microsoft/fabric-mcp@<approved-npm-version>", "server", "start", "--mode", "all"]
    }
  }
}
```

Use Microsoft's [Core remote setup](https://learn.microsoft.com/en-us/rest/api/fabric/articles/mcp-servers/core-remote/get-started-core), [DataFactory.MCP](https://github.com/microsoft/DataFactory.MCP) and [Fabric MCP local setup](https://learn.microsoft.com/en-us/rest/api/fabric/articles/mcp-servers/pro-dev-local/get-started-local) for supported sign-in, tool namespaces and prerequisites. Limit each server to the [operations used](../plugins/medallion/DEV.md) with host policy. The `all` switch controls discovery, not least privilege. Do not enable unrelated administration, delete, scheduling or permission tools. The server must advertise and permit the exact operation in this client. Do not infer access from a server label.

For independent persisted results, also require an approved **Fabric SQL endpoint** integration exposing `execute_query(workspaceId, itemId, query)` for read-only T-SQL on the target Lakehouse. The DataFactory `execute_query` operation is not interchangeable. If any required operation or target-specific permission is absent, preserve the local preview and stop. The job tool must support `Publish` for the CI/CD-enabled Gen2 item; check its actual schema. Verify the M source table is resolvable when publishing. If the service requires an already materialized Bronze input, stop for a separate reviewed bootstrap rather than sending a partial pipeline or bypassing validation.

**Additional v2 prerequisites:** a dedicated read-only SQL Server/Azure SQL source reader, an external approval service, a separate evidence collector and a protected Dev policy. The `Dev.tools` map records each permitted operation and its observed input-schema SHA-256. Neither listing the names nor copying hashes demonstrates access. Follow the [signed protocol](../plugins/medallion/DEV.md); none of these external services is provisioned by this package.

**Client acceptance check:** start with read-only discovery on a synthetic project; verify no new resources or sign-in requests during offline generation. Deny a proposed Dev action and confirm there are no writes. After an independently authorized run, preserve the service's definition, activity and query receipts. Do not consider this checklist executed just because the local compiler accepts a capability inventory.
