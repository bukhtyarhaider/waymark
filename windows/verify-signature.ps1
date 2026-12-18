param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][string]$Destination
)
$ErrorActionPreference = 'Stop'
$signature = Get-AuthenticodeSignature -LiteralPath $Source
if ($signature.Status -ne 'Valid' -or $signature.SignatureType -ne 'Authenticode' -or
    -not $signature.TimeStamperCertificate -or
    $signature.SignerCertificate.GetNameInfo('SimpleName', $false) -ne 'SignPath Foundation') {
    throw "Missing trusted timestamped SignPath Foundation signature on $Source"
}
$info = (Get-Item -LiteralPath $Source).VersionInfo
$version = (Get-Content -Raw VERSION).Trim()
if ($info.ProductName.Trim() -cne 'Waymark' -or $info.ProductVersion.Trim() -cne $version -or
    $info.FileDescription.Trim() -cne (Get-Item -LiteralPath $Destination).VersionInfo.FileDescription.Trim()) {
    throw "Unexpected product, version or file description on $Source"
}
Copy-Item -LiteralPath $Source -Destination $Destination -Force
Write-Output "Verified $Destination with certificate $($signature.SignerCertificate.Thumbprint)"
