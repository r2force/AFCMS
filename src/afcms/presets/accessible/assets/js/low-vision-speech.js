export function mountSpeech(panel) {
  const synthesis = window.speechSynthesis;
  const audio = panel.querySelector('[data-low-vision-audio]');
  const status = panel.querySelector('[data-speech-status]');

  if (!synthesis || typeof window.SpeechSynthesisUtterance !== 'function') {
    audio.hidden = true;
    status.textContent = 'Озвучивание недоступно в этом браузере.';
    return () => {};
  }

  const play = audio.querySelector('[data-read-page]');
  const stopButton = audio.querySelector('[data-stop-reading]');
  const rate = audio.querySelector('[name="rate"]');
  const volume = audio.querySelector('[name="volume"]');
  const main = document.querySelector('main');
  let current;

  function finish(message) {
    const restoreFocus = document.activeElement === stopButton;
    current = undefined;
    play.disabled = false;
    stopButton.disabled = true;
    status.textContent = message;
    if (restoreFocus) play.focus({ preventScroll: true });
  }

  function stop() {
    const wasReading = Boolean(current);
    finish('');
    if (wasReading) synthesis.cancel();
  }

  play.addEventListener('click', () => {
    const content = main.querySelector(':scope > article:only-child') ?? main;
    const text = content.innerText.replace(/\s+/g, ' ').trim();
    const chunks = text.match(/\S.{0,159}(?=\s|$)|\S.{0,159}/gu);
    if (!chunks) {
      status.textContent = 'На этой странице нет текста для озвучивания.';
      return;
    }

    const language = document.documentElement.lang || 'ru';
    const primaryLanguage = language.toLowerCase().split('-')[0];
    const voices = synthesis.getVoices().filter(voice => voice.lang.toLowerCase().split('-')[0] === primaryLanguage);
    const voice = voices.find(item => item.default) ?? voices[0];
    let nextChunk = 0;
    const moveFocus = document.activeElement === play;
    play.disabled = true;
    stopButton.disabled = false;
    status.textContent = 'Идёт озвучивание страницы.';
    if (moveFocus) stopButton.focus({ preventScroll: true });

    function speakNext() {
      const utterance = new SpeechSynthesisUtterance(chunks[nextChunk++]);
      utterance.lang = language;
      if (voice) utterance.voice = voice;
      utterance.rate = Number(rate.value);
      utterance.volume = Number(volume.value);
      utterance.onend = () => {
        if (current !== utterance) return;
        if (nextChunk < chunks.length) {
          speakNext();
        } else {
          finish('Озвучивание завершено.');
        }
      };
      utterance.onerror = () => {
        if (current !== utterance) return;
        finish('Не удалось озвучить страницу. Проверьте настройки синтеза речи в браузере или на устройстве.');
      };
      current = utterance;
      synthesis.speak(utterance);
    }

    speakNext();
  });

  stopButton.addEventListener('click', stop);
  addEventListener('pagehide', stop);
  return stop;
}
