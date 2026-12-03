<#
  HIMS encrypted backup (Windows / PowerShell).

  Backs up the PostgreSQL database and the encrypted file store into one
  archive, then encrypts the archive with a passphrase (AES-256 via 7-Zip).
  Run daily with Windows Task Scheduler. Keep copies OFF this server.

  Requirements: pg_dump (PostgreSQL client tools) and 7-Zip (7z.exe) on PATH.
  The passphrase is read from the HIMS_BACKUP_PASSPHRASE environment variable.

  Restore: see README.md > "Backups and restore".
#>
param(
    [string]$DatabaseUrl = $env:HIMS_PGDUMP_URL,   # e.g. postgresql://hims:pass@localhost:5432/hims
    [string]$StorageDir = "$PSScriptRoot\..\backend\storage",
    [string]$OutDir = "$PSScriptRoot\..\backups",
    [int]$KeepDays = 30
)
$ErrorActionPreference = "Stop"
if (-not $DatabaseUrl) { throw "Set HIMS_PGDUMP_URL (plain postgresql:// URL for pg_dump)." }
if (-not $env:HIMS_BACKUP_PASSPHRASE) { throw "Set HIMS_BACKUP_PASSPHRASE." }

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$work = Join-Path $env:TEMP "hims-backup-$stamp"
New-Item -ItemType Directory -Force $work, $OutDir | Out-Null
try {
    pg_dump --format=custom --file "$work\hims.dump" $DatabaseUrl
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
    Copy-Item -Recurse $StorageDir "$work\storage"
    $archive = Join-Path $OutDir "hims-backup-$stamp.7z"
    7z a -t7z -mhe=on "-p$($env:HIMS_BACKUP_PASSPHRASE)" $archive "$work\*" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "7z failed" }
    Write-Host "Backup written: $archive"
    Get-ChildItem $OutDir -Filter "hims-backup-*.7z" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) } | Remove-Item
} finally {
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}
