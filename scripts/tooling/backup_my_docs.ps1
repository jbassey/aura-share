#!/usr/bin/env powershell
<#
.SYNOPSIS
    Backup Script for AURA Project Documentation
    
.DESCRIPTION
    Creates timestamped local backup copies of my docs/copilot directory.
    Maintains multiple versions for disaster recovery against disk failures.
    
.EXAMPLE
    # Manual backup (one-time)
    .\scripts\tooling\backup_my_docs.ps1
    
    # Scheduled automated backup (via Task Scheduler)
    # Schedule this script to run daily or weekly

.NOTES
    - Creates timestamped backup folder: backups/aura-docs-YYYY-MM-DD_HHmmss/
    - Preserves all files and directory structure
    - Safe to run multiple times (creates new backup each time)
    - Requires: PowerShell 5.0+
    - No credentials needed (runs with current user permissions)
#>

param(
    [string]$SourceDir = "my docs/copilot",
    [string]$BackupParent = "backups",
    [int]$RetentionDays = 30
)

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$SourcePath = Join-Path $ProjectRoot $SourceDir
$BackupPath = Join-Path $ProjectRoot $BackupParent
$Timestamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$BackupName = "aura-docs-$Timestamp"
$BackupDest = Join-Path $BackupPath $BackupName

Write-Host "AURA Documentation Backup" -ForegroundColor Green
Write-Host "===============================================" -ForegroundColor Gray
Write-Host "Source:       $SourcePath" -ForegroundColor Cyan
Write-Host "Destination:  $BackupDest" -ForegroundColor Cyan
Write-Host ""

if (-not (Test-Path $SourcePath -PathType Container)) {
    Write-Host "[ERROR] Source directory not found: $SourcePath" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $BackupPath -PathType Container)) {
    Write-Host "Creating backup parent directory..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Path $BackupPath -Force | Out-Null
}

try {
    Write-Host "Starting backup... " -NoNewline
    Copy-Item -Path $SourcePath -Destination $BackupDest -Recurse -Force
    Write-Host "[OK] Complete" -ForegroundColor Green
    
    $FileCount = (Get-ChildItem $BackupDest -Recurse -File).Count
    $TotalSize = (Get-ChildItem $BackupDest -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB
    
    Write-Host ""
    Write-Host "Backup Summary:" -ForegroundColor Green
    Write-Host "  Files:     $FileCount"
    Write-Host "  Size:      $([math]::Round($TotalSize, 2)) MB"
    Write-Host "  Location:  $BackupDest"
    Write-Host ""
}
catch {
    Write-Host "[ERROR] Backup failed" -ForegroundColor Red
    Write-Host "  $($_)" -ForegroundColor Red
    exit 1
}

if ($RetentionDays -gt 0) {
    Write-Host "Cleaning old backups (retention: $RetentionDays days)..." -ForegroundColor Yellow
    
    $Cutoff = (Get-Date).AddDays(-$RetentionDays)
    $OldBackups = Get-ChildItem $BackupPath -Directory | Where-Object { $_.LastWriteTime -lt $Cutoff }
    
    if ($OldBackups) {
        foreach ($Backup in $OldBackups) {
            Write-Host "  Removing: $($Backup.Name)" -ForegroundColor Gray
            Remove-Item $Backup.FullName -Recurse -Force
        }
        Write-Host "  [OK] Cleanup complete" -ForegroundColor Green
    }
    else {
        Write-Host "  (no old backups to remove)" -ForegroundColor Gray
    }
}

Write-Host ""
Write-Host "[OK] Backup succeeded" -ForegroundColor Green
Write-Host "===============================================" -ForegroundColor Gray
