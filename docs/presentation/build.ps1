$ErrorActionPreference='Stop'
$projectRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$skillRoot=Join-Path $env:USERPROFILE '.codex/skills/slides-skill'
if(!(Test-Path (Join-Path $skillRoot 'scripts/build_deck.js'))){throw 'Install Rich627/slides-skill first'}
$python=Join-Path $projectRoot 'venv/Scripts/python.exe'
if(!(Test-Path $python)){$python='python'}
$buildRoot=Join-Path $projectRoot ('artifacts/presentation-build/'+(Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force -Path $buildRoot|Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'deck.json') -Destination (Join-Path $buildRoot 'deck.json')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'prepare_package.py') -Destination (Join-Path $buildRoot 'prepare_package.py')
& node (Join-Path $skillRoot 'scripts/build_deck.js') (Join-Path $PSScriptRoot 'deck.json') (Join-Path $buildRoot 'draft.pptx')
if($LASTEXITCODE -ne 0){throw 'Renderer failed or reported possible overflow; inspect the content'}
& $python (Join-Path $buildRoot 'prepare_package.py')
if($LASTEXITCODE -ne 0){throw 'Package preparation failed'}
& (Join-Path $PSScriptRoot 'render.ps1') -InputDeck (Join-Path $buildRoot 'prepared.pptx') -OutputRoot (Join-Path $buildRoot 'final') -SpecPath (Join-Path $PSScriptRoot 'deck.json')
Write-Output "Built files: $buildRoot/final. Review all rendered slides before replacing the delivered deck."
