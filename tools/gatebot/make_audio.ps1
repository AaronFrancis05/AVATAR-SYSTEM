# Writes the test speech clips with Windows' built-in voice. Rebuildable, so the WAVs stay out of git.
Add-Type -AssemblyName System.Speech
$out = Join-Path $PSScriptRoot "audio"
New-Item -ItemType Directory -Force $out | Out-Null
$lines = @(
    "Hello, can you tell me what you do?",
    "What is the capital of Uganda?",
    "Give me a tip for learning a new language.",
    "How many days are there in a week?",
    "Thanks, that was helpful."
)
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 16, 1)
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$i = 1
foreach ($line in $lines) {
    $voice.SetOutputToWaveFile((Join-Path $out ("{0:d2}.wav" -f $i)), $format)
    $voice.Speak($line)
    $voice.SetOutputToNull()
    $i++
}
$voice.Dispose()
