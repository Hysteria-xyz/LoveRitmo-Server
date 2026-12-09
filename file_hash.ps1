function Get-LabFileSha256 {
    param([Parameter(Mandatory=$true)][string]$LiteralPath)
    # Use .NET directly: Get-FileHash may be unavailable in the launcher's
    # inherited PowerShell module environment.
    $algorithm = [System.Security.Cryptography.SHA256]::Create()
    $stream = $null
    try {
        $stream = [System.IO.File]::OpenRead($LiteralPath)
        return [System.BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
    }
    finally {
        if ($stream) { $stream.Dispose() }
        $algorithm.Dispose()
    }
}
