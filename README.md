# Fabric Medallion AI Plugin

**Fabric Medallion Builder 0.2.0 · Offline preview for GitHub Copilot**

Turn SQL Server or Azure SQL Database documentation into reviewable Microsoft Fabric Lakehouse artifacts. The plugin reads catalogs, glossaries, transformation DAGs and column mappings. It asks which sources to trust, proposes Bronze, Silver and Gold stages, then waits for design confirmation before generating files.

The output can include a Fabric Data pipeline with Copy activities, Dataflow Gen2 definitions, Spark notebooks, per-step validation notebooks and field-level lineage. **Installing the plugin does not deploy data or resources to Fabric.** This version has been exercised on synthetic inputs, not a live Fabric tenant.

## 1. Get the plugin and prepare Python

You need read access to this private repository, Git, GitHub CLI authenticated to `github.com`, Python 3.11 and GitHub Copilot CLI or the Copilot app. Use an account allowed to access `gh-msft-innersource`. The commands below use PowerShell and do not require administrator rights.

While the initial pull request is open, use the review branch. After it merges, omit `-- --branch feat/fabric-medallion-v0.2.0` to clone the default branch. Run this once in a directory where you keep tools, **not inside the project you plan to transform**.

```powershell
gh repo clone gh-msft-innersource/fabric-medallion-ai-plugin -- --branch feat/fabric-medallion-v0.2.0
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

Open the project that holds the source documents. Select `FabricMedallionBuilder` from `/agent` if your client lists it, or invoke the entry skill in the **Copilot chat**, not PowerShell:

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

The example generates nine items: one pipeline containing two Copy activities, one Gen2 dataflow, two transformation notebooks and five validation notebooks. Gold waits for both Silver checks. The approved synthetic expectations are USD 28.0000 and EUR 7.5000, not observed Fabric results.

## 5. Before any Fabric deployment

Read `plugins/medallion/GUIDE.md`, `plugins/medallion/DEV.md` and `examples/MCP.md` in the plugin checkout. The compiler is offline. A supervised Dev run requires an isolated workspace and Lakehouse, frozen synthetic input, approved connections, authorized MCP operations, separate approval and evidence collection services, and a protected trust policy. The plugin does not provision them. Never put credentials or sensitive rows in the repository.

Design confirmation is not authorization to write to Dev. Only `verify` with signed live evidence, `PASS` and exit code 0 can confirm a run. Simulations and intermediate results exit with code 3; blocked, failed or unverified results exit with code 2. Production scheduling, promotion and recovery belong to a separate CI/CD process.
