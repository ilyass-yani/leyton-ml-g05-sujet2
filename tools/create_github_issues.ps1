<#
Crée les labels, milestones et issues du backlog Sujet 2 dans un dépôt GitHub.

Prérequis :
  - GitHub CLI installée et authentifiée : gh auth login
  - issues.json généré : python build_issues.py

Exemples :
  .\create_github_issues.ps1 -Repo "mon-org/leyton-ml-g07-sujet2" -DryRun
  .\create_github_issues.ps1 -Repo "mon-org/leyton-ml-g07-sujet2"

Le script est idempotent pour les labels et les milestones (il ignore ce qui
existe déjà). Les issues, elles, seraient recréées en double : ne relancez la
partie issues qu'une seule fois, ou utilisez -SkipIssues.
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$IssuesFile = "issues.json",
    [switch]$DryRun,
    [switch]$SkipLabels,
    [switch]$SkipMilestones,
    [switch]$SkipIssues
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI (gh) introuvable. Installez-la puis lancez 'gh auth login'."
}
if (-not (Test-Path $IssuesFile)) {
    throw "$IssuesFile introuvable. Lancez d'abord : python build_issues.py"
}

$data = Get-Content $IssuesFile -Raw -Encoding UTF8 | ConvertFrom-Json

function Invoke-Step {
    param([string]$Label, [scriptblock]$Action)
    if ($DryRun) { Write-Host "[dry-run] $Label"; return }
    try { & $Action | Out-Null; Write-Host "  ok   $Label" }
    catch { Write-Host "  skip $Label  ($($_.Exception.Message.Split([char]10)[0]))" }
}

# ---------------------------------------------------------------- labels
if (-not $SkipLabels) {
    Write-Host "`n== Labels ($($data.labels.Count)) =="
    foreach ($l in $data.labels) {
        Invoke-Step "label $($l.name)" {
            gh label create $l.name --repo $Repo --color $l.color --description $l.description --force
        }
    }
}

# ------------------------------------------------------------ milestones
if (-not $SkipMilestones) {
    Write-Host "`n== Milestones ($($data.milestones.Count)) =="
    foreach ($m in $data.milestones) {
        $due = "$($m.due_on)T23:59:59Z"
        Invoke-Step "milestone $($m.title)" {
            gh api --method POST "repos/$Repo/milestones" `
                -f title="$($m.title)" `
                -f description="$($m.description)" `
                -f due_on="$due"
        }
    }
}

# ---------------------------------------------------------------- issues
if (-not $SkipIssues) {
    Write-Host "`n== Issues ($($data.issues.Count)) =="
    $i = 0
    foreach ($issue in $data.issues) {
        $i++
        $bodyFile = Join-Path $env:TEMP ("issue_body_{0}.md" -f $i)
        # UTF-8 SANS BOM : un BOM en tete de corps casse le rendu du bloc de
        # citation "> En tant que..." sur GitHub (PowerShell 5.1 en ajoute un
        # avec Out-File -Encoding utf8).
        [System.IO.File]::WriteAllText(
            $bodyFile, $issue.body, (New-Object System.Text.UTF8Encoding $false))

        $ghArgs = @("issue", "create", "--repo", $Repo,
                  "--title", $issue.title, "--body-file", $bodyFile)
        foreach ($l in $issue.labels) { $ghArgs += @("--label", $l) }
        if ($issue.milestone) { $ghArgs += @("--milestone", $issue.milestone) }

        if ($DryRun) {
            Write-Host ("[dry-run] {0,2}/{1} {2}  [{3}]  {4}" -f `
                $i, $data.issues.Count, $issue.title, ($issue.labels -join ","), $issue.milestone)
        }
        else {
            try { gh @ghArgs | ForEach-Object { Write-Host ("  {0,2}/{1} {2}" -f $i, $data.issues.Count, $_) } }
            catch { Write-Host "  ECHEC $($issue.title) : $($_.Exception.Message.Split([char]10)[0])" }
            Start-Sleep -Milliseconds 700   # respecte la limite de débit de l'API
        }
        Remove-Item $bodyFile -ErrorAction SilentlyContinue
    }
}

Write-Host "`nTermine."
if ($DryRun) { Write-Host "Aucune modification envoyee (mode -DryRun)." }
else {
    Write-Host "Etape suivante : creez un tableau GitHub Projects, ajoutez-y toutes les issues,"
    Write-Host "puis assignez une personne par story."
}
