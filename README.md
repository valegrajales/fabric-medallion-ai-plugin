# Fabric Medallion AI Plugin

**Fabric Medallion Builder 0.2.1 · Offline preview for GitHub Copilot**

Turn SQL Server or Azure SQL Database documentation into reviewable Bronze, Silver and Gold artifacts for Microsoft Fabric. **Installing the plugin does not deploy data or resources to Fabric.**

## Install with GitHub Copilot CLI

No manual clone is needed. You need Git, a current [GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/plugins-finding-installing) and a signed-in account with **read access to this private repository**. Your organization must allow the marketplace.

Start `copilot` and run these commands **one at a time in Copilot chat**, not in your shell. First, add the repository as a marketplace:

```text
/plugin marketplace add gh-msft-innersource/fabric-medallion-ai-plugin
```

Then install the plugin:

```text
/plugin install fabric-medallion@medallion-tools
```

**Verify:** Look for `fabric-medallion@medallion-tools` in `/plugin list`, `FabricMedallionBuilder` in `/agent` and the [five skills](#use-it-in-your-data-project) in `/skills list`.

If access fails, check your GitHub account (`/login`) and organization SSO authorization. If `medallion-tools` is already registered, check its source with `/plugin marketplace list` and use only one source at a time.

**GitHub Copilot app:** In [Customize → marketplace settings](https://docs.github.com/en/copilot/how-tos/github-copilot-app/customize-github-copilot-app#adding-a-plugin-marketplace), add `https://github.com/gh-msft-innersource/fabric-medallion-ai-plugin`. Find `fabric-medallion`, select **Install**, check **Customize → Installed** and open a new project session.

## Python on first use

**You do not need to create, activate or share a virtual environment.** Installation and conversation alone do not run Python. When a task needs the compiler, the agent or any of the five skills runs the [bundled launcher](plugins/medallion/GUIDE.md#running-the-compiler) with a trusted **Python 3.11** installation on the host.

On first use the launcher creates a private environment under `~/.cache/fabric-medallion` (`~` is your user profile on Windows), outside the project and plugin. It installs only the plugin's pinned requirements. Allow the command, cache write and access to an approved package source if prompted and permitted. The compiler itself is offline. A ready environment needs no installation or network access; changed requirements, a different interpreter or an incomplete environment trigger a fresh setup without overwriting the old one.

The launcher respects pip's package sources and network restrictions, including an offline wheel directory configured with `PIP_NO_INDEX` and `PIP_FIND_LINKS`. It ignores alternate installation targets and extra requirements. If the selected `PIP_CONFIG_FILE` is missing or unreadable, setup stops rather than falling back to another source.

If setup is blocked, check that the host provides Python 3.11 with `venv` and `ensurepip`, can write to the cache and can obtain the required wheels. Resolve the reported prerequisite with your administrator before retrying. The plugin does not install Python, modify global packages or override host permissions.

## Use it in your data project

The plugin reads catalogs, glossaries, transformation DAGs and column mappings. It asks which sources to trust, proposes Bronze, Silver and Gold stages, then waits for design confirmation before generating files.

Open the project that holds the source documents. Select `FabricMedallionBuilder` from `/agent` (CLI: `/agent fabric-medallion:FabricMedallionBuilder`) or invoke the entry skill in **Copilot chat**, not PowerShell. If your client does not list the slash command, start the same prompt with `Use the fabric-medallion skill.`

```text
/fabric-medallion Scan this project read-only. Locate the SQL catalog, glossary,
DAG, workbook mappings for each transformation and independent acceptance data.
Ask me which version to use where files disagree. Recommend orchestration and
engines for Bronze, Silver and Gold. Show dependencies, checks and unresolved
questions. Wait for my decision. Do not connect to Fabric.
```

Review each source selection, column mapping and expected result. Ask why the selected engine differs from the recommendation or request an override within the [v2 templates](plugins/medallion/GUIDE.md#node-language). A step rule alone is not a column mapping. When the design is complete, give Copilot the actual review reference and ask it to generate local files only. A changed design needs a new confirmation.

| Skill | Purpose |
|---|---|
| `fabric-medallion` | Coordinate the workflow from discovery to validation. |
| `discover-data-specs` | Locate evidence, identify competing versions and flag missing mappings. |
| `design-medallion` | Propose engines, verify the graph and request a decision. |
| `generate-fabric-items` | Inspect an existing preview without rebuilding, or compile the approved design and report changes. |
| `verify-fabric-dev` | Assess Dev prerequisites and reconcile independently collected evidence. |

Look for `medallion/design.md`, `medallion/lineage.json`, `medallion/generated.json` and item folders under `fabric/generated/` in the **data project**. `GENERATED_NOT_RUN` means the local files are ready for review, not that a pipeline ran. Do not import unresolved placeholders.

For a read-only review, try: **“Compare the existing preview with the approved mappings. Trace each producer through its validation gate to downstream readers and flag any overwrite of an immutable snapshot. Do not rebuild or contact Fabric.”** The [review checklist](plugins/medallion/skills/generate-fabric-items/SKILL.md) is bundled; no external skills are required.

## Local development

Only clone the repository for development, local installation or the synthetic example. In PowerShell, use an authenticated GitHub CLI outside your data project. If you already have a checkout, start in its root and skip the first two lines.

```powershell
gh repo clone gh-msft-innersource/fabric-medallion-ai-plugin
Set-Location .\fabric-medallion-ai-plugin
$root = (Get-Location).Path
$plugin = Join-Path $root 'plugins\medallion'
```

**Try the plugin for one session** without changing installed plugins:

```powershell
Set-Location 'C:\path\to\your-data-project'  # Replace with your project path
copilot --plugin-dir "$plugin"
```

**Or register a local marketplace** instead of the GitHub source. Check for an existing `medallion-tools` first. Register the repository root, not the [catalog](.github/plugin/marketplace.json) directory, and keep the checkout in place.

```powershell
copilot plugin marketplace list
copilot plugin marketplace add "$root"
copilot plugin install fabric-medallion@medallion-tools
copilot plugin list
```

### Optional developer environment

Only for running the example, tests or `builder.py` directly, use a separate checkout environment with Python 3.11. Keep `$root`, `$plugin` and `$py` in the same PowerShell window. Do not install test packages into the agent's cache. Neither the example nor the tests require registering a marketplace.

```powershell
Set-Location $root
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r "$plugin\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
```

### Try the synthetic example

Use `$root` and `$py` from the [developer environment](#optional-developer-environment) and a new temporary project. No SQL connection or Fabric workspace is required.

```powershell
$cli = Join-Path $root 'plugins\medallion\builder.py'
$project = Join-Path $env:TEMP ("medallion-demo-" + [guid]::NewGuid())
& $py "$root\examples\pilot.py" $project
& $py $cli scan $project
& $py $cli inspect $project --file docs/mappings.xlsx
$proposal = & $py $cli design $project | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$proposal.design -or @($proposal.blocked.PSObject.Properties).Count) { throw 'Design blocked' }
$proposal.steps | Format-Table id,layer,engine,target,status
$proposal.design
```

After reviewing the proposed design, run the following **only if you accept local generation**:

```powershell
$decision = Read-Host 'Enter your local design review reference (leave empty to stop)'
if ([string]::IsNullOrWhiteSpace($decision)) { throw 'Design not confirmed' }
$preview = & $py $cli build $project --design $proposal.design --decision $decision | ConvertFrom-Json
if ($LASTEXITCODE -ne 3 -or $preview.status -ne 'GENERATED_NOT_RUN') { throw 'No usable preview' }
Get-Content "$project\medallion\design.md"
Get-ChildItem "$project\fabric\generated"
```

The [worked example](examples/worked) generates nine items: one pipeline containing two Copy activities, one Gen2 dataflow, two transformation notebooks and five validation notebooks. Use `--adapter azuresql` with `pilot.py` and a new folder for the Azure SQL alternative. The example neither executes the source DDL nor connects to SQL.

| Branch | Expected behavior |
|---|---|
| Order lines | `B_lines` copies four lines, including the cancellation. `S_lines` uses Spark to preserve the exact 40.5000 checksum. |
| Channels | `B_channel` copies one raw channel. `S_channel` uses Gen2 to normalize its code to `W`. Duplicate normalized codes fail validation. |
| Revenue | `G_revenue` waits for both successful Silver checks, requires exactly one channel match per paid line and groups by date, channel and currency. |

The approved synthetic expectations are USD 28.0000 and EUR 7.5000, not observed Fabric results. Omitting the paid-only filter would yield USD 33.0000 with the same row count. The exact-row check catches that error.

For your own project use the [v2 schemas](schemas/v2) and [contract guide](plugins/medallion/GUIDE.md). Never copy synthetic approvals to real projects. Keep document bytes stable across checkouts; changed sources require review. If a rule is unsupported, extend the typed contract and add an independent test rather than executing text from the workbook.

## Before any Fabric deployment

This version has been exercised on synthetic inputs, not a live Fabric tenant.

Read the [Dev runbook](plugins/medallion/DEV.md) and [optional MCP configuration](examples/MCP.md). The compiler is offline. A supervised Dev run requires an isolated workspace and Lakehouse, frozen synthetic input (up to 1,000 exact expected rows per Copy), approved connections, authorized MCP operations, separate approval and evidence collection services, and a protected trust policy. The plugin does not provision them. Never put credentials or sensitive rows in the repository.

Design confirmation is not authorization to write to Dev. Only `verify` with signed live evidence, `PASS` and exit code 0 can confirm a run. A successful `design` also exits with 0, but does not run anything. Simulations and generated or prepared items exit with code 3; blocked, failed or unverified results exit with code 2.

For a supervised Dev deployment, follow the runbook in order: `prepare` the scope, obtain external approval, `authorize`, collect a signed recheck, then `bundle` the bound definitions. The approved host applies the definitions, publishes any Gen2 dataflow and compares re-exported items with the bundle before running the pipeline once on the frozen fixture. Collect the final job status and independent readback for **every** stage before `verify`. A completed pipeline alone is insufficient. Keep signed evidence and environment bindings outside Git. Production scheduling, promotion and recovery belong to a separate [Fabric CI/CD](https://learn.microsoft.com/en-us/fabric/cicd/cicd-overview) process.

## Verify a checkout

Use the same PowerShell window as the [developer environment](#optional-developer-environment).

```powershell
Set-Location $root
& $py -m pip install -r .\requirements-test.txt
& $py -B -m pytest .\tests -q -p no:cacheprovider
```

The offline tests use DuckDB for translated SQL, a substitute for the M projection and a Spark test double. They do not establish live compatibility. See the [conversation evaluations](evals/README.md) for the separate agent checks.

If a build reports drift or an unknown definition part, preserve the file and review the diff. Never retry a timed-out Fabric write without reconciling its operation ID. Keep the previous good snapshot and require a separately authorized cutover.
