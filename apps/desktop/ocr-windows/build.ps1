# Build the local Hindsight OCR sidecar on x64 Windows 10 or 11.
# Requires .NET Framework 4.8, WinRT metadata and a Windows OCR language pack
# for generic text recognition. No downloads, admin access or Visual Studio.
[CmdletBinding()]
param(
    [string]$OutputPath = (Join-Path $PSScriptRoot 'jersey-ocr.exe'),
    [string]$Compiler = (Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe')
)
$ErrorActionPreference='Stop'
if (![Environment]::Is64BitProcess) { throw 'Run this script from a 64-bit PowerShell host.' }
$framework=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$metadata=Join-Path $env:WINDIR 'System32\WinMetadata'
$gac=Join-Path $env:WINDIR 'Microsoft.NET\assembly\GAC_MSIL'
if (!(Test-Path -LiteralPath $Compiler -PathType Leaf)) { throw "C# compiler missing at $Compiler" }
$references=@('/r:System.Drawing.dll','/r:System.Web.Extensions.dll')
$references+=('/r:'+(Join-Path $framework 'System.Runtime.WindowsRuntime.dll'))
foreach ($part in 'Foundation','Media','Storage','Graphics','Globalization','Data','ApplicationModel') {
    $file=Join-Path $metadata "Windows.$part.winmd"
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "WinRT metadata missing at $file" }
    $references+=('/r:'+$file)
}
foreach ($name in 'System.Runtime','System.Runtime.InteropServices.WindowsRuntime') {
    $dll=Get-ChildItem -LiteralPath (Join-Path $gac $name) -Filter "$name.dll" -Recurse -File |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (!$dll) { throw "Missing $name.dll. Install .NET Framework 4.8." }
    $references+=('/r:'+$dll.FullName)
}
$target=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
$sources=@((Join-Path $PSScriptRoot 'JerseyOCR.cs'),(Join-Path $PSScriptRoot 'FieldStencil.cs'))
& $Compiler /nologo /target:exe /optimize+ /platform:x64 "/out:$target" @references @sources
if ($LASTEXITCODE -ne 0) { throw "C# compilation failed with exit code $LASTEXITCODE." }
Write-Output "Built $target"
