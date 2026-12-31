// PromiseLoop — browser call recorder (MediaRecorder API).
// Records the microphone in the browser and offers the audio back for
// playback/download. Real-microphone recording is NOT YET TESTED on a
// live call — see README ("not yet tested — you can test it yourself").
// Transcription of the recording needs local Whisper or a BYOK key;
// the app never pretends a recording was transcribed.
(function () {
  var startBtn = document.getElementById("rec-start");
  var stopBtn = document.getElementById("rec-stop");
  var statusEl = document.getElementById("rec-status");
  var playback = document.getElementById("rec-playback");
  if (!startBtn) return;
  var recorder = null, chunks = [], stream = null;
  startBtn.addEventListener("click", async function () {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
      recorder.onstop = function () {
        var blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        playback.src = URL.createObjectURL(blob);
        playback.style.display = "block";
        statusEl.textContent = "Recorded " + (blob.size / 1024).toFixed(0) +
          " KB. Download the audio from the player, then paste its transcript below — " +
          "transcription needs local Whisper or a BYOK key (Settings).";
        stream.getTracks().forEach(function (t) { t.stop(); });
      };
      recorder.start();
      statusEl.textContent = "Recording… speak now.";
      startBtn.disabled = true; stopBtn.disabled = false;
    } catch (err) {
      statusEl.textContent = "Microphone unavailable: " + err.message +
        " — paste a transcript instead.";
    }
  });
  stopBtn.addEventListener("click", function () {
    if (recorder && recorder.state !== "inactive") recorder.stop();
    startBtn.disabled = false; stopBtn.disabled = true;
  });
})();
