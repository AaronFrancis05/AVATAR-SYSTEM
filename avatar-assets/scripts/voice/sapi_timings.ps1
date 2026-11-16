# English test speech with exact phoneme and word timings, from Windows' built-in voice (prompt M5).
#
#   powershell -File scripts/voice/sapi_timings.ps1 -Text "Hello." -Out renders/lipsync/en
#
# Writes <Out>.wav (16 kHz mono) and <Out>.timings.json. Free and local, so the lip-sync test is
# repeatable with no service. The live agent's voice (LiveKit Inference, Cartesia) gives no
# phoneme timing, so this voice stands in for it in the test only.
param(
    [Parameter(Mandatory = $true)][string]$Text,
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Voice = "Microsoft Zira Desktop"
)
Add-Type -AssemblyName System.Speech
Add-Type -ReferencedAssemblies System.Speech -TypeDefinition @"
using System.Collections.Generic;
using System.Speech.Synthesis;
public class TimingRecorder {
    public List<object[]> Phonemes = new List<object[]>();
    public List<object[]> Words = new List<object[]>();
    public void Attach(SpeechSynthesizer s) {
        s.PhonemeReached += (o, e) => Phonemes.Add(new object[] { e.AudioPosition.TotalMilliseconds, e.Duration.TotalMilliseconds, e.Phoneme });
        s.SpeakProgress += (o, e) => Words.Add(new object[] { e.AudioPosition.TotalMilliseconds, e.CharacterPosition, e.CharacterCount, e.Text });
    }
}
"@
$dir = Split-Path -Parent $Out
if ($dir) { New-Item -ItemType Directory -Force $dir | Out-Null }
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice($Voice)
$recorder = New-Object TimingRecorder
$recorder.Attach($synth)
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 16, 1)
$synth.SetOutputToWaveFile("$Out.wav", $format)
$synth.Speak($Text)
$synth.SetOutputToNull()
$synth.Dispose()
$result = [ordered]@{
    source   = "windows-sapi"
    voice    = $Voice
    language = "en"
    text     = $Text
    audio    = (Split-Path -Leaf "$Out.wav")
    units    = "ms"
    # The voice sends SAPI phone IDs as characters, not IPA; lipsync.SAPI_US names them.
    phonemes = @($recorder.Phonemes | ForEach-Object { [ordered]@{ start = [math]::Round($_[0], 1); duration = [math]::Round($_[1], 1); ids = @([int[]][char[]][string]$_[2]) } })
    words    = @($recorder.Words | ForEach-Object { [ordered]@{ start = [math]::Round($_[0], 1); text = [string]$_[3] } })
}
$json = $result | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText("$Out.timings.json", $json, (New-Object System.Text.UTF8Encoding $false))
"wrote $Out.wav and $Out.timings.json: $($recorder.Phonemes.Count) phonemes, $($recorder.Words.Count) words"
