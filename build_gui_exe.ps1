$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root
if ($env:VIRTUAL_ENV) {
    $PythonExe = Join-Path $env:VIRTUAL_ENV 'Scripts/python.exe'
    $PythonArgs = @()
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonExe = 'py'
    $PythonArgs = @('-3.13')
} else {
    $PythonExe = 'python'
    $PythonArgs = @()
}
& $PythonExe @PythonArgs (Join-Path $Root 'maica gui/build_package.py') @args
exit $LASTEXITCODE
