let activeAudio = null;
let activeAudioUrl = null;

function stopSpeech() {
  if ('speechSynthesis' in window) {
    window.speechSynthesis.cancel();
  }
  if (activeAudio) {
    activeAudio.pause();
    activeAudio = null;
  }
  if (activeAudioUrl) {
    URL.revokeObjectURL(activeAudioUrl);
    activeAudioUrl = null;
  }
}

function inferSpeechLanguage(text, preferredLanguage) {
  if (/[\u0C00-\u0C7F]/.test(text)) return 'te-IN';
  if (/[\u0900-\u097F]/.test(text)) return 'hi-IN';
  if (/[\u0B80-\u0BFF]/.test(text)) return 'ta-IN';
  return preferredLanguage || 'en-US';
}

async function speakViaServer(text, language) {
  const response = await fetch('/tts', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text, language}),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.error || 'Could not generate speech audio.');
  }
  const blob = await response.blob();
  activeAudioUrl = URL.createObjectURL(blob);
  activeAudio = new Audio(activeAudioUrl);
  activeAudio.addEventListener('ended', stopSpeech);
  await activeAudio.play();
}

async function speakElement(elementId, language) {
  const element = document.getElementById(elementId);
  const text = element && (element.value || element.textContent).trim();
  if (!text) return;

  stopSpeech();
  const targetLang = inferSpeechLanguage(text, language);
  const langPrefix = targetLang.split('-')[0].toLowerCase();

  if ('speechSynthesis' in window) {
    const voices = window.speechSynthesis.getVoices();
    const matchedVoice = voices.find(v => v.lang.toLowerCase() === targetLang.toLowerCase())
      || voices.find(v => v.lang.toLowerCase().startsWith(langPrefix + '-'))
      || voices.find(v => v.lang.toLowerCase() === langPrefix);

    if (matchedVoice) {
      const speech = new SpeechSynthesisUtterance(text);
      speech.lang = targetLang;
      speech.voice = matchedVoice;
      window.speechSynthesis.speak(speech);
      return;
    }
  }

  try {
    await speakViaServer(text, targetLang);
  } catch (error) {
    alert(error.message || 'Text-to-speech failed for this language.');
  }
}
