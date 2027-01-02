# Sets up Afterlight: Python packages, the models, llama.cpp, and shortcuts. About 5.1 GB to download.
# Run it again at any time: finished downloads are checked and kept, and broken ones continue.
#   -ShortcutsOnly   only make the shortcuts again, for example after moving the folder
param([switch]$ShortcutsOnly)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$venv = Join-Path $env:USERPROFILE '.venvs\voice-agent'
$python = Join-Path $venv 'Scripts\python.exe'

function Get-Checked($Url, $To, $Sha) {
    New-Item -ItemType Directory -Force (Split-Path $To) | Out-Null
    if ((Test-Path $To) -and $Sha -and (Get-FileHash $To).Hash -eq $Sha) { "have $To"; return }
    "getting $To"
    curl.exe -fL --retry 5 --retry-delay 3 -C - -o $To $Url
    if ($LASTEXITCODE) { throw "The download of $Url failed. Run setup.ps1 again to continue it." }
    if ($Sha -and (Get-FileHash $To).Hash -ne $Sha) { Remove-Item $To; throw "$To did not arrive intact. Run setup.ps1 again." }
}

if (-not $ShortcutsOnly) {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv is needed first: winget install astral-sh.uv, then open a new terminal.' }
    $env:UV_PROJECT_ENVIRONMENT = $venv
    uv sync --frozen
    if ($LASTEXITCODE) { throw 'Installing the Python packages failed.' }

    $qwen = 'https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main'
    Get-Checked "$qwen/Qwen3.5-4B-Q4_K_M.gguf" 'vendor\llm\Qwen3.5-4B-Q4_K_M.gguf' '00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4'
    Get-Checked "$qwen/mmproj-F16.gguf" 'vendor\llm\mmproj-F16.gguf' 'cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864'

    if (-not (Test-Path 'vendor\llama\cublas64_12.dll') -or -not (Test-Path 'vendor\llama\llama-server.exe')) {
        $llama = 'https://github.com/ggml-org/llama.cpp/releases/download/b13368'
        Get-Checked "$llama/llama-b13368-bin-win-cuda-12.4-x64.zip" 'vendor\tmp\llama.zip' '3295675782a69300436556f588fc56c3bd09200c6c9a259aca1114c0bcd56654'
        Get-Checked "$llama/cudart-llama-bin-win-cuda-12.4-x64.zip" 'vendor\tmp\cudart.zip' '8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6'
        foreach ($z in 'llama', 'cudart') { Expand-Archive "vendor\tmp\$z.zip" 'vendor\llama' -Force }
    }

    Get-Checked 'https://huggingface.co/handy-computer/cohere-transcribe-2.0-nano-gguf/resolve/e964315c3683c5c767418452ccce0819f455ac11/cohere-transcribe-2.0-nano-Q4_K_M.gguf' 'vendor\speech\cohere-transcribe-2.0-nano-Q4_K_M.gguf' '96685bb54510d43e6cd7c729d02931a232466721cc4de3cec5d5d4f3438bcf81'

    $speech = 'vendor\asr\encoder.int8.weights'
    $sum = 'b6678f0e972a038eb45f0f891c3a6be4a810131570e1d4b4702112a7b5aacfbb'
    if (-not (Test-Path $speech) -or (Get-FileHash $speech).Hash -ne $sum) {
        Get-Checked 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2' 'vendor\tmp\asr.tar.bz2'
        New-Item -ItemType Directory -Force 'vendor\asr' | Out-Null
        & "$env:SystemRoot\System32\tar.exe" -xf 'vendor\tmp\asr.tar.bz2' -C 'vendor\asr' --strip-components=1
        if ($LASTEXITCODE -or (Get-FileHash $speech).Hash -ne $sum) { throw 'The speech model did not unpack correctly. Run setup.ps1 again.' }
    }
    if (Test-Path 'vendor\tmp') { Remove-Item 'vendor\tmp' -Recurse -Force }
}
& $python -m afterlight --shortcuts
if ($LASTEXITCODE) { throw 'Making the shortcuts failed.' }
'Ready. Start Afterlight from the Start menu or the desktop.'
