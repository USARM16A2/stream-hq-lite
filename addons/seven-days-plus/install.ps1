# Puts StreamHQ_SevenDaysPlus into the game's Mods folder, or takes it out with -Remove.
# It touches nothing else in the game. -Game "D:\...\7 Days To Die" skips the search.
param([switch]$Remove, [string]$Game = "")
$ErrorActionPreference = "Stop"
$name = "StreamHQ_SevenDaysPlus"

function Find-Game {
    $steam = @()
    foreach ($key in "HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam") {
        $entry = Get-ItemProperty $key -ErrorAction SilentlyContinue
        if ($entry.SteamPath) { $steam += $entry.SteamPath }
        if ($entry.InstallPath) { $steam += $entry.InstallPath }
    }
    foreach ($root in @($steam)) {
        $list = [IO.Path]::Combine($root, "steamapps", "libraryfolders.vdf")  # Join-Path fails on a drive that is unplugged
        if ([IO.File]::Exists($list)) {
            foreach ($match in [regex]::Matches((Get-Content -LiteralPath $list -Raw), '"path"\s+"([^"]+)"')) {
                $steam += $match.Groups[1].Value.Replace("\\", "\")
            }
        }
    }
    foreach ($root in $steam) {
        $place = [IO.Path]::Combine($root, "steamapps", "common", "7 Days To Die")
        if ([IO.Directory]::Exists([IO.Path]::Combine($place, "7DaysToDie_Data"))) { return $place }
    }
    return ""
}

try {
    if (Get-Process -Name "7DaysToDie", "7DaysToDie_EAC" -ErrorAction SilentlyContinue) {
        throw "7 Days to Die is running. Close it and try again."
    }
    if (-not $Game) { $Game = Find-Game }
    if (-not $Game) {
        Write-Host "The game wasn't found by itself."
        Write-Host "In Steam, right-click 7 Days to Die, choose Manage, then Browse local files, and copy the folder's address."
        $Game = (Read-Host "Paste it here").Trim().Trim('"')
    }
    if (-not $Game -or -not (Test-Path -LiteralPath (Join-Path $Game "7DaysToDie_Data"))) {
        throw "That isn't the 7 Days to Die folder."
    }
    $mods = Join-Path $Game "Mods"
    $target = Join-Path $mods $name
    if ($Remove) {
        if (Test-Path -LiteralPath $target) {
            Remove-Item -LiteralPath $target -Recurse -Force
            Write-Host "The game mod was removed. Your options are kept."
        } else { Write-Host "The game mod wasn't installed." }
        exit 0
    }
    $source = Join-Path $PSScriptRoot $name
    if (-not (Test-Path -LiteralPath (Join-Path $source "StreamHQ.SevenDaysPlus.dll"))) { throw "The mod's files are missing. Add the add-on again." }
    if (-not (Test-Path -LiteralPath $mods)) { New-Item -ItemType Directory -Path $mods | Out-Null }
    if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
    Copy-Item -LiteralPath $source -Destination $target -Recurse
    try { Get-ChildItem -LiteralPath $target -Recurse -File | Unblock-File } catch { }
    Write-Host "Done. The game mod is in $target"
    Write-Host "Start the game without Easy Anti-Cheat, or it won't load the mod."
} catch {
    Write-Host ("Nothing was finished: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
