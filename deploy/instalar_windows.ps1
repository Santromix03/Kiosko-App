param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Kiosko'),
    [string]$PackageDir = $PSScriptRoot
)

$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $PackageDir).Path
$exe = Join-Path $source 'Kiosko.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw "No se encontró Kiosko.exe en $source. Extrae primero el ZIP del release."
}

$folder = Split-Path -Leaf $source
$tag = $folder -replace '-windows-x64$', ''
if ($tag -notmatch '^Kiosko-(v?\d+\.\d+\.\d+[^/]*)$') {
    throw "No pude obtener la versión del nombre '$folder'. Se esperaba Kiosko-vX.Y.Z-windows-x64."
}
$tag = $Matches[1]
if (-not $tag.StartsWith('v')) { $tag = "v$tag" }

$install = [System.IO.Path]::GetFullPath($InstallDir)
$running = Get-Process -Name 'Kiosko' -ErrorAction SilentlyContinue
if ($running) {
    throw 'Cierra Kiosko antes de instalar o cambiar la versión.'
}
$releases = Join-Path $install 'releases'
$release = Join-Path $releases $tag
$current = Join-Path $install 'current'
New-Item -ItemType Directory -Force -Path $releases | Out-Null

if (Test-Path -LiteralPath $release) {
    throw "Ya existe $release. Elige otro directorio de instalación o elimina esa versión después de cerrar Kiosko."
}
Copy-Item -LiteralPath $source -Destination $release -Recurse

if (Test-Path -LiteralPath $current) {
    $item = Get-Item -LiteralPath $current -Force
    if ($item.LinkType -ne 'Junction') {
        Remove-Item -LiteralPath $release -Recurse -Force
        throw "'$current' ya existe y no es un junction. No lo reemplacé."
    }
    Remove-Item -LiteralPath $current -Force
}
New-Item -ItemType Junction -Path $current -Target $release | Out-Null

$envExample = Join-Path $release '.env.example'
if ((Test-Path -LiteralPath $envExample) -and -not (Test-Path -LiteralPath (Join-Path $install '.env'))) {
    Copy-Item -LiteralPath $envExample -Destination (Join-Path $install '.env.example')
}

$desktop = [Environment]::GetFolderPath('Desktop')
$shortcutPath = Join-Path $desktop 'Kiosko.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = Join-Path $current 'Kiosko.exe'
$shortcut.WorkingDirectory = $install
$shortcut.Save()

Write-Host "Kiosko $tag instalado en $install"
Write-Host "El actualizador conservará .env, cache y tickets en esa carpeta."
if (-not (Test-Path -LiteralPath (Join-Path $install '.env'))) {
    Write-Host "Crea $install\.env usando $install\.env.example antes de iniciar la app."
}
Write-Host "Abre Kiosko desde el acceso directo del escritorio."
