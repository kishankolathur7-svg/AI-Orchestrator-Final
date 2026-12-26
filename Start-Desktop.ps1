# Launch AI Orchestrator in an Edge app window, when Edge is installed.
# This script does not install anything or change execution policy.
Set-Location $PSScriptRoot
$python = if (Test-Path ".venv\Scripts\python.exe") { (Resolve-Path ".venv\Scripts\python.exe").Path } else { "python" }
$server = Start-Process -FilePath $python -ArgumentList @("app.py","--no-browser") -PassThru
$url = "http://127.0.0.1:8765/"
$ready = $false
for ($i=0; $i -lt 50; $i++) {
  if ($server.HasExited) { break }
  try { $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 1; if($r.StatusCode -eq 200) { $ready=$true; break } } catch {}
  Start-Sleep -Milliseconds 250
}
if (-not $ready) { Write-Error "AI Orchestrator did not start. Run Start-Nexus.cmd for diagnostics."; exit 1 }
$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe","$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object {Test-Path $_} | Select-Object -First 1
if ($edge) { Start-Process -FilePath $edge -ArgumentList "--app=$url" } else { Start-Process $url }
Write-Host "AI Orchestrator is running locally. Close the Python server window to stop it."
