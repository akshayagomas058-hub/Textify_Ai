const video = document.getElementById('camera');
const capture = document.getElementById('capture');
if (video && capture) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    capture.disabled = true;
    capture.textContent = 'Camera unavailable in this browser';
  } else {
    navigator.mediaDevices.getUserMedia({video: true})
      .then(stream => { video.srcObject = stream; })
      .catch(() => {
        capture.disabled = true;
        capture.textContent = 'Camera permission denied or not found';
      });
  }
  capture.addEventListener('click', async () => {
    if (!video.videoWidth || !video.videoHeight) {
      alert('Camera is not ready yet. Allow camera access and wait a moment.');
      return;
    }
    const canvas = document.getElementById('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    capture.textContent = 'Extracting…';
    try {
      const language = document.getElementById('ocr-language').value;
      const response = await fetch('/process_live_ocr', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({image: canvas.toDataURL('image/png'), language}),
      });
      const data = await response.json();
      if (data.error) {
        alert(data.error);
        return;
      }
      if (!data.text) {
        alert('No readable text detected. Try holding the text closer or selecting the matching language.');
        return;
      }
      const speechMap = {'eng': 'en-US', 'tel+eng': 'te-IN', 'hin+eng': 'hi-IN', 'tam+eng': 'ta-IN', 'fra+eng': 'fr-FR', 'spa+eng': 'es-ES'};
      const speechLanguage = data.speech_language || speechMap[document.getElementById('ocr-language').value] || 'en-US';
      let area = document.getElementById('output');
      if (!area) {
        const section = document.createElement('section');
        section.className = 'result';
        section.innerHTML = '<h2>Extracted text</h2><textarea id="output" rows="14"></textarea><button type="button" id="copy-live">Copy text</button><button type="button" id="speak-live">🔊 Read aloud</button>';
        document.querySelector('main').append(section);
        area = document.getElementById('output');
        document.getElementById('copy-live').addEventListener('click', () => navigator.clipboard.writeText(area.value));
        document.getElementById('speak-live').addEventListener('click', () => speakElement('output', area.dataset.speechLanguage || 'en-US'));
      }
      area.dataset.speechLanguage = speechLanguage;
      area.value = data.text;
    } catch {
      alert('Could not reach the OCR server.');
    } finally {
      capture.textContent = 'Capture & Extract';
    }
  });
}
