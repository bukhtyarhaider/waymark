param([Parameter(Mandatory=$true)][string]$ScanPath)
$ErrorActionPreference = 'Stop'
$resolved = (Resolve-Path -LiteralPath $ScanPath).Path
$status = Get-MpComputerStatus
if (-not $status.AMServiceEnabled -or -not $status.AntivirusEnabled) {
    throw 'Microsoft Defender is unavailable. Build is not cleared for distribution.'
}
# Reuse signatures updated within the last day. Repeated update requests can
# restart Defender's service on hosted runners and fail with an RPC error.
if ($status.AntivirusSignatureLastUpdated -lt (Get-Date).AddDays(-1)) {
    Update-MpSignature
    $status = Get-MpComputerStatus
}
if ($status.AntivirusSignatureLastUpdated -lt (Get-Date).AddDays(-1)) {
    throw 'Defender signatures are stale. Build is not cleared for distribution.'
}
Start-MpScan -ScanType CustomScan -ScanPath $resolved
$detections = @(Get-MpThreatDetection | Where-Object {
    @($_.Resources | Where-Object { $_.IndexOf($resolved, [StringComparison]::OrdinalIgnoreCase) -ge 0 }).Count -gt 0
})
if ($detections.Count -gt 0) {
    $detections | Format-List ThreatID, Resources, InitialDetectionTime, ActionSuccess
    throw 'Defender detected a threat in the build. Do not distribute or allowlist it.'
}
Write-Output "Defender custom scan completed: $resolved"
Write-Output "Engine: $($status.AMEngineVersion); signatures: $($status.AntivirusSignatureVersion); updated: $($status.AntivirusSignatureLastUpdated.ToUniversalTime().ToString('o'))"
