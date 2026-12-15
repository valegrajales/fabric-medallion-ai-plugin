# Fabric Medallion AI Plugin

**Fabric Medallion Builder 0.2.0 · Offline preview for GitHub Copilot**

Turn SQL Server or Azure SQL Database documentation into reviewable Microsoft Fabric Lakehouse artifacts. The plugin reads catalogs, glossaries, transformation DAGs and column mappings. It asks which sources to trust, proposes Bronze, Silver and Gold stages, then waits for design confirmation before generating files.

The output can include a Fabric Data pipeline with Copy activities, Dataflow Gen2 definitions, Spark notebooks, per-step validation notebooks and field-level lineage. **Installing the plugin does not deploy data or resources to Fabric.** This version has been exercised on synthetic inputs, not a live Fabric tenant.

## 1. Get the plugin and prepare Python

You need read access to this private repository, Git, GitHub CLI authenticated to `github.com`, Python 3.11 and GitHub Copilot CLI or the Copilot app. Use an account allowed to access `gh-msft-innersource`. The commands below use PowerShell and do not require administrator rights.

Run this once in a directory where you keep tools, **not inside the project you plan to transform**. If you are reviewing the initial pull request before it merges, append `-- --branch feat/fabric-medallion-v0.2.0` to the clone command.

```powershell
gh repo clone gh-msft-innersource/fabric-medallion-ai-plugin
Set-Location .\fabric-medallion-ai-plugin
$root = (Get-Location).Path
if (!(Test-Path .\marketplace.json)) { throw 'Check out the branch containing the plugin first.' }
python -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r .\plugins\medallion\requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
$py
```

Keep the printed interpreter path. Copilot may need it when running the compiler. The environment is local; do not commit it.

## 2. Choose one installation method

**Try the review branch without changing your installed plugins.** In the same PowerShell window, switch to the repository containing your data specifications and start Copilot with the plugin mounted for this session:

```powershell
Set-Location 'C:\path\to\your-data-project'  # Replace with your project path
copilot --plugin-dir "$root\plugins\medallion"
```

**Install persistently in Copilot CLI.** Register a stable checkout that contains `marketplace.json`. The marketplace is named `medallion-tools`; the plugin is named `fabric-medallion`. If you already have a local marketplace with that name, check its source before registering another copy. Do not delete or move a registered local checkout.

```powershell
copilot plugin marketplace list
copilot plugin marketplace add "$root"
copilot plugin install fabric-medallion@medallion-tools
copilot plugin list
copilot skill list | Select-String 'fabric-medallion'
```

**Install from GitHub after the plugin reaches `main`.** Instead of registering the local path, use `copilot plugin marketplace add gh-msft-innersource/fabric-medallion-ai-plugin` and the same `copilot plugin install` command. In the **GitHub Copilot app**, open **Customize → marketplace settings**, add `https://github.com/gh-msft-innersource/fabric-medallion-ai-plugin`, find `fabric-medallion`, and select **Install**. Check **Customize → Installed** and open a new project session. If access is blocked, check the selected account and organization policy. See [GitHub's app setup guide](https://docs.github.com/en/copilot/how-tos/github-copilot-app/customize-github-copilot-app).

## 3. Use it in your data project

Open the project that holds the source documents. Select `fabric-medallion:FabricMedallionBuilder` from `/agent` if your client lists it, or invoke the entry skill in **Copilot chat**, not PowerShell. If your client does not list the slash command, start the same prompt with `Use the fabric-medallion skill.`

```text
/fabric-medallion Scan this project read-only. Locate the SQL catalog, glossary,
DAG, workbook mappings for each transformation and independent acceptance data.
Ask me which version to use where files disagree. Recommend orchestration and
engines for Bronze, Silver and Gold. Show dependencies, checks and unresolved
questions. Wait for my decision. Do not connect to Fabric.
```

Supply the interpreter path from step 1 if prompted. Review each source selection, column mapping and expected result. You can override the engine for an individual step. When the design is complete, give Copilot the actual review reference and ask it to generate local files only. A changed design needs a new confirmation.

| Skill | Purpose |
|---|---|
| `fabric-medallion` | Coordinate the workflow from discovery to validation. |
| `discover-data-specs` | Locate evidence, identify competing versions and flag missing mappings. |
| `design-medallion` | Propose engines, verify the graph and request a decision. |
| `generate-fabric-items` | Compile the approved design and report changes. |
| `verify-fabric-dev` | Assess Dev prerequisites and reconcile independently collected evidence. |

Look for `medallion/design.md`, `medallion/lineage.json`, `medallion/generated.json` and item folders under `fabric/generated/` in the **data project**. `GENERATED_NOT_RUN` means the local files are ready for review, not that a pipeline ran. Do not import unresolved placeholders.

## 4. Try the synthetic example

From a PowerShell window with `$root` and `$py` set as above, use a new temporary project. No SQL connection or Fabric workspace is required.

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

## 5. Before any Fabric deployment

Read the [Dev runbook](plugins/medallion/DEV.md) and [optional MCP configuration](examples/MCP.md). The compiler is offline. A supervised Dev run requires an isolated workspace and Lakehouse, frozen synthetic input (up to 1,000 exact expected rows per Copy), approved connections, authorized MCP operations, separate approval and evidence collection services, and a protected trust policy. The plugin does not provision them. Never put credentials or sensitive rows in the repository.

Design confirmation is not authorization to write to Dev. Only `verify` with signed live evidence, `PASS` and exit code 0 can confirm a run. A successful `design` also exits with 0, but does not run anything. Simulations and generated or prepared items exit with code 3; blocked, failed or unverified results exit with code 2.

For a supervised Dev deployment, follow the runbook in order: `prepare` the scope, obtain external approval, `authorize`, collect a signed recheck, then `bundle` the bound definitions. The approved host applies the definitions, publishes any Gen2 dataflow and compares re-exported items with the bundle before running the pipeline once on the frozen fixture. Collect the final job status and independent readback for **every** stage before `verify`. A completed pipeline alone is insufficient. Keep signed evidence and environment bindings outside Git. Production scheduling, promotion and recovery belong to a separate [Fabric CI/CD](https://learn.microsoft.com/en-us/fabric/cicd/cicd-overview) process.

## Verify a checkout

```powershell
Set-Location $root
& $py -m pip install -r .\requirements-test.txt
& $py -B -m pytest .\tests -q -p no:cacheprovider
```

The offline tests use DuckDB for translated SQL, a substitute for the M projection and a Spark test double. They do not establish live compatibility. See the [conversation evaluations](evals/README.md) for the separate agent checks.

If a build reports drift or an unknown definition part, preserve the file and review the diff. Never retry a timed-out Fabric write without reconciling its operation ID. Keep the previous good snapshot and require a separately authorized cutover.
