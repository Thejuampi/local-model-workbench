#requires -Version 7.5
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Incident,
    [ValidateRange(1,65535)][int]$Port,
    [ValidateRange(0,10000)][int]$MaxRequests = 0,
    [ValidateRange(0,1000000)][int]$MaxTokens = 0
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security.Cryptography.ProtectedData
$send = $PSBoundParameters.ContainsKey('Port')
$incidentPath = (Resolve-Path -LiteralPath $Incident).Path
$files = @('request.dpapi.history.previous','request.dpapi.history') |
    ForEach-Object { Join-Path $incidentPath $_ } | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf }
if (!$files) { throw 'The incident has no request history.' }
$client = [Net.Http.HttpClient]::new()
$client.Timeout = [TimeSpan]::FromMinutes(30)
$sentCount = 0
try {
    :fileLoop foreach ($path in $files) {
        $reader = [IO.BinaryReader]::new([IO.File]::Open($path, 'Open', 'Read', 'ReadWrite'))
        try {
            # Replay only frames saved before this file was opened.
            $end = $reader.BaseStream.Length
            while ($reader.BaseStream.Position -lt $end) {
                if ($end - $reader.BaseStream.Position -lt 4) { throw 'Truncated record length.' }
                $size = $reader.ReadUInt32()
                if (!$size -or $size -gt ($end - $reader.BaseStream.Position) -or $size -gt [int]::MaxValue) {
                    throw 'Incomplete or invalid encrypted record.'
                }
                $raw = [Security.Cryptography.ProtectedData]::Unprotect(
                    $reader.ReadBytes([int]$size), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
                $record = [Text.Encoding]::UTF8.GetString($raw) | ConvertFrom-Json -AsHashtable -Depth 256 -DateKind String
                $result = 'recorded'
                if ($send) {
                    $seed = [uint64]::Parse($record.seed, [Globalization.CultureInfo]::InvariantCulture)
                    if ($seed -gt [long]::MaxValue -or [uint64][double]$seed -ne $seed) {
                        throw "Request $($record.request_id) has a seed that the backend JSON number parser cannot reproduce."
                    }
                    $record.body['seed'] = $seed
                    if ($MaxTokens -gt 0) {
                        $record.body['max_tokens'] = $MaxTokens
                        $record.body['max_completion_tokens'] = $MaxTokens
                    }
                    $json = ConvertTo-Json -InputObject $record.body -Depth 100 -Compress -WarningAction Stop
                    $content = [Net.Http.StringContent]::new($json, [Text.Encoding]::UTF8, 'application/json')
                    $request = [Net.Http.HttpRequestMessage]::new('POST', "http://127.0.0.1:$Port/v1/chat/completions")
                    $request.Content = $content
                    try {
                        $response = $client.Send($request, [Net.Http.HttpCompletionOption]::ResponseHeadersRead)
                        try {
                            [void]$response.EnsureSuccessStatusCode()
                            $stream = [IO.StreamReader]::new($response.Content.ReadAsStream())
                            try {
                                if ($record.body.stream) {
                                    $done = $false
                                    while ($null -ne ($line = $stream.ReadLine())) {
                                        if ($line -eq 'data: [DONE]') { $done = $true; break }
                                        if ($line.StartsWith('data:') -and ($line.Substring(5) | ConvertFrom-Json -AsHashtable -Depth 256).ContainsKey('error')) {
                                            throw "The engine returned an error for request $($record.request_id)."
                                        }
                                    }
                                    if (!$done) { throw "Stream cut short on request $($record.request_id)." }
                                } else {
                                    $answer = $stream.ReadToEnd() | ConvertFrom-Json -AsHashtable -Depth 256
                                    if (!$answer.choices -or $answer.error) { throw "Incomplete response for request $($record.request_id)." }
                                }
                            } finally { $stream.Dispose() }
                        } finally { $response.Dispose() }
                    } finally { $request.Dispose() }
                    $result = 'completed'
                    $sentCount++
                }
                [pscustomobject]@{ Request = $record.request_id; PromptTokens = $record.prompt_tokens; Status = $result }
                if ($MaxRequests -gt 0 -and $sentCount -ge $MaxRequests) { break fileLoop }
            }
        } finally { $reader.Dispose() }
    }
} finally { $client.Dispose() }
