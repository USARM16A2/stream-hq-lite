# Makes a private Minecraft server in a new folder and tells the add-on where it is.
# It only listens on this PC, so nobody else can join or reach its console. Nothing outside the two folders below is changed.
param([string]$Place = "", [string]$Java = "", [string]$Manifest = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
if (-not $Place) { $Place = Join-Path $env:USERPROFILE "Stream HQ Minecraft test" }
$settings = Join-Path (Split-Path (Split-Path $PSScriptRoot)) "Minecraft"
$plain = New-Object Text.UTF8Encoding $false

function Find-Java($component, $least) {
    # The Minecraft Launcher brings the right Java with it, once that version of the game has been played.
    $places = @()
    if ($env:LOCALAPPDATA) { $places += Join-Path $env:LOCALAPPDATA "Packages\Microsoft.4297127D64EC6_8wekyb3d8bbwe\LocalCache\Local\runtime" }
    if (${env:ProgramFiles(x86)}) { $places += Join-Path ${env:ProgramFiles(x86)} "Minecraft Launcher\runtime" }
    if ($env:APPDATA) { $places += Join-Path $env:APPDATA ".minecraft\runtime" }
    foreach ($root in $places) {
        $found = [IO.Path]::Combine($root, $component, "windows-x64", $component, "bin", "java.exe")
        if ([IO.File]::Exists($found)) { return $found }
    }
    $own = Get-Command java -ErrorAction SilentlyContinue
    if ($own) {
        $ErrorActionPreference = "Continue"  # java writes its version to the error stream
        $text = (& $own.Source -version 2>&1 | Out-String)
        if ($text -match 'version "(\d+)' -and [int]$Matches[1] -ge $least) { return $own.Source }
    }
    return ""
}

function Write-Start($file, $java) {
    $lines = "@echo off", "chcp 65001 >nul", "title Minecraft test world - keep this window open", "cd /d `"%~dp0`"",
             "echo This window IS the test world. Keep it open while you play.", "echo Wait for the word Done below. Then, in Minecraft: Multiplayer, Direct Connection, localhost:25570",
             "echo To close the world, type stop here and press Enter.", "echo.", "`"$java`" -Xmx2G -jar server.jar nogui",
             "echo.", "echo The test world is closed.", "pause"
    [IO.File]::WriteAllText($file, ($lines -join "`r`n") + "`r`n", $plain)
}

function Test-World {  # the console opens last, once the world has loaded
    $client = New-Object Net.Sockets.TcpClient
    try { $client.Connect("127.0.0.1", 25580); return $true } catch { return $false } finally { $client.Close() }
}

try {
    $properties = Join-Path $Place "server.properties"
    $start = Join-Path $Place "Start test world.cmd"
    if (-not (Test-Path -LiteralPath $start)) {
        if ((Test-Path -LiteralPath $Place) -and (Get-ChildItem -LiteralPath $Place -Force | Select-Object -First 1)) {
            throw "The folder $Place already has other files in it. Move or rename it first."
        }
        Write-Host "This makes a new, private Minecraft world in:"
        Write-Host "  $Place"
        Write-Host "Your own worlds and servers are not touched."
        Write-Host ""
        Write-Host "A Minecraft server needs you to agree to Mojang's End User License Agreement:"
        Write-Host "  https://aka.ms/MinecraftEULA"
        if ((Read-Host "Type YES if you have read it and agree") -cne "YES") { throw "You didn't agree, so nothing was made." }

        Write-Host "Getting the newest Minecraft server from Mojang..."
        $all = Invoke-RestMethod -UseBasicParsing $Manifest
        $version = $all.versions | Where-Object { $_.id -eq $all.latest.release } | Select-Object -First 1
        $about = Invoke-RestMethod -UseBasicParsing $version.url
        if (-not $Java) { $Java = Find-Java $about.javaVersion.component $about.javaVersion.majorVersion }
        if (-not $Java) {
            throw "Java $($about.javaVersion.majorVersion) wasn't found. Play Minecraft $($version.id) once in the Minecraft Launcher, which brings it along, then run this again."
        }
        $work = "$Place.new"
        if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
        New-Item -ItemType Directory -Path $work | Out-Null
        $download = Join-Path $work "server.jar"
        Invoke-WebRequest -UseBasicParsing $about.downloads.server.url -OutFile $download
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA1).Hash -ne $about.downloads.server.sha1) { throw "The download was damaged. Run this again." }

        $bytes = New-Object byte[] 24
        $random = [Security.Cryptography.RandomNumberGenerator]::Create(); $random.GetBytes($bytes)
        $password = -join ($bytes | ForEach-Object { $_.ToString("x2") })
        $lines = "server-ip=127.0.0.1", "server-port=25570", "enable-rcon=true", "rcon.port=25580", "rcon.password=$password",
                 "broadcast-rcon-to-ops=false", "difficulty=easy", "gamemode=survival", "max-players=5", "white-list=false", "motd=Stream HQ test world", "level-name=test-world"
        [IO.File]::WriteAllText((Join-Path $work "server.properties"), ($lines -join "`n") + "`n", $plain)
        [IO.File]::WriteAllText((Join-Path $work "eula.txt"), "# Agreed to by typing YES in Make a test world.`neula=true`n", $plain)
        Write-Start (Join-Path $work "Start test world.cmd") $Java
        if (Test-Path -LiteralPath $Place) { Remove-Item -LiteralPath $Place }  # empty, checked above
        Move-Item -LiteralPath $work -Destination $Place
        Write-Host "Made a Minecraft $($version.id) test world."
    } else {
        Write-Host "The test world is already there, so it was kept."
        if (-not (Test-World)) {  # one made by an earlier version: same world, clearer window, and its owner can get in
            if ((Get-Content -LiteralPath $start -Raw -Encoding UTF8) -match '(?m)^"(.+?)" -Xmx') { Write-Start $start $Matches[1] }
            $text = [IO.File]::ReadAllText($properties)
            if ($text -match '(?m)^white-list=true') { [IO.File]::WriteAllText($properties, ($text -replace '(?m)^white-list=true', 'white-list=false'), $plain) }
        }
    }

    if (-not (Test-Path -LiteralPath $settings)) { New-Item -ItemType Directory -Path $settings | Out-Null }
    $options = Join-Path $settings "options.txt"
    $keep = @()
    if (Test-Path -LiteralPath $options) { $keep = @(Get-Content -LiteralPath $options -Encoding UTF8 | Where-Object { $_ -notmatch '^\s*server_folder\s*=' }) }
    else { $keep = @("# player=YourName is only needed when more than one person is on the server.", "most_mobs=25") }
    [IO.File]::WriteAllText($options, ((@("server_folder=$Place") + $keep) -join "`r`n") + "`r`n", $plain)

    $again = "open `"Start test world`" in $Place"
    try {
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Minecraft test world.lnk"))
        $link.TargetPath = $start; $link.WorkingDirectory = $Place; $link.Save()
        $again = "open `"Minecraft test world`" on your desktop"
    } catch { }

    Write-Host ""
    if (Test-World) { Write-Host "The test world is already running." }
    else {
        Write-Host "Starting the test world in a second window. KEEP THAT WINDOW OPEN: closing it closes the world."
        Write-Host "Please wait. The first start can take a few minutes..."
        Start-Process -FilePath $start -WorkingDirectory $Place
        $end = (Get-Date).AddMinutes(5)
        while (-not (Test-World)) {
            if ((Get-Date) -gt $end) {
                Write-Host "The world isn't ready yet. Look at the second window: if it shows an error, take a picture of it." -ForegroundColor Yellow
                exit 1
            }
            Start-Sleep -Seconds 1
        }
    }
    Write-Host ""
    Write-Host "READY. Minecraft can connect now:" -ForegroundColor Green
    Write-Host "  1. In Minecraft choose Multiplayer, then Direct Connection."
    Write-Host "  2. Type this, with the colon and no space:  localhost:25570"
    Write-Host "  3. In Stream HQ Lite, open the Minecraft profile and turn rewards on."
    Write-Host ""
    Write-Host "Another day: $again and wait for the word Done."
} catch {
    Write-Host ("Nothing was finished: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
