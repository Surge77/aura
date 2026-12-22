# Speaks each line of a JSON manifest into a 16 kHz mono WAV with the Windows speech voices.
# Called by make_utterances.py: [{"text": "...", "voice": "...", "path": "..."}, ...]
param([Parameter(Mandatory)][string]$Manifest)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
    16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
foreach ($item in (Get-Content -Raw -Encoding utf8 $Manifest | ConvertFrom-Json)) {
    $synth.SelectVoice($item.voice)
    $synth.SetOutputToWaveFile($item.path, $format)
    $synth.Speak($item.text)
    $synth.SetOutputToNull()
}
$synth.Dispose()
