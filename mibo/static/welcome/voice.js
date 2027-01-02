"use strict";
// The message box's microphone, as dsh's voice input has it: a press records and draws the measured level, the next press
// stops, and the words the recognizer heard (panels/speech.py) go into the draft at the caret as one edit the person can
// undo; nothing is sent. Cancel, Esc or the page hidden throw the recording away, or the words on their way (Claude Code's
// voice dictation). It shows only while a recognizer is there; a local model not yet on this computer is downloaded at
// the first press, its step and time shown, before anything is recorded (dsh's voice setup). The recording is made as
// dsh's audio.ts makes it.
window.paVoice = (() => {
  const { I, el, svg, iconButton } = window.paKit;
  // The level drawn every 50 ms over the last bars (dsh's Waveform).
  const FRAME_MS = 50;
  const BARS = 20;
  // What a recognizer reads: 16 kHz mono (dsh).
  const RATE = 16000;
  // [own choice] How often a preparation under way is asked after.
  const FOLLOW_MS = 1000;
  // Scripts written without spaces between words: no space goes between them and the words already in the box.
  const UNSPACED = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\u3000-\u303f\uff00-\uffef]/u;

  class RecordingError extends Error {
    constructor(kind) {
      super(kind);
      this.kind = kind;
    }
  }

  // Mono samples as the canonical PCM16 WAV the app accepts (dsh's encodeWave).
  function encodeWave(samples) {
    const bytes = new Uint8Array(44 + samples.length * 2);
    const view = new DataView(bytes.buffer);
    const text = (at, value) => [...value].forEach((letter, i) => (bytes[at + i] = letter.charCodeAt(0)));
    text(0, "RIFF");
    view.setUint32(4, bytes.length - 8, true);
    text(8, "WAVE");
    text(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, RATE, true);
    view.setUint32(28, RATE * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    text(36, "data");
    view.setUint32(40, samples.length * 2, true);
    samples.forEach((sample, i) => {
      const value = Math.max(-1, Math.min(1, sample));
      view.setInt16(44 + i * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
    });
    return bytes;
  }

  // One use of the microphone; `ended` once released, so a permission granted after a cancel lets its tracks go at once.
  class Recording {
    constructor() {
      this.levels = new Float32Array(256);
      this.chunks = [];
      this.ended = false;
    }

    async start(interrupted) {
      const devices = navigator.mediaDevices;
      if (!devices || typeof MediaRecorder === "undefined") throw new RecordingError("unavailable");
      try {
        this.stream = await devices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: false });
      } catch (error) {
        if (error?.name === "NotAllowedError") throw new RecordingError("denied");
        if (error?.name === "NotFoundError" || error?.name === "OverconstrainedError") throw new RecordingError("noMic");
        throw error;
      }
      if (this.ended) {
        this.release();
        throw new RecordingError("cancelled");
      }
      this.context = new AudioContext();
      this.analyser = this.context.createAnalyser();
      this.analyser.fftSize = this.levels.length;
      this.context.createMediaStreamSource(this.stream).connect(this.analyser);
      for (const track of this.stream.getTracks()) track.addEventListener("ended", () => this.ended || interrupted());
      this.recorder = new MediaRecorder(this.stream);
      this.recorder.ondataavailable = (event) => event.data.size && this.chunks.push(event.data);
      this.recorder.onerror = () => this.ended || interrupted();
      this.recorder.start();
    }

    // The measured RMS level now.
    amplitude() {
      this.analyser.getFloatTimeDomainData(this.levels);
      return Math.sqrt(this.levels.reduce((sum, sample) => sum + sample * sample, 0) / this.levels.length);
    }

    // The recording, at most `seconds` of it, as WAV once the recorder's last piece has come.
    async stop(seconds) {
      const { recorder, context } = this;
      try {
        await new Promise((resolve, reject) => {
          recorder.onstop = resolve;
          recorder.onerror = () => reject(new RecordingError("empty"));
          recorder.stop();
        });
        const blob = new Blob(this.chunks, { type: recorder.mimeType });
        if (!blob.size) throw new RecordingError("empty");
        const decoded = await context.decodeAudioData(await blob.arrayBuffer());
        const offline = new OfflineAudioContext(1, Math.max(1, Math.floor(Math.min(decoded.duration, seconds) * RATE)), RATE);
        const source = offline.createBufferSource();
        source.buffer = decoded;
        source.connect(offline.destination);
        source.start();
        return encodeWave((await offline.startRendering()).getChannelData(0));
      } finally {
        this.release();
      }
    }

    release() {
      this.ended = true;
      if (this.recorder?.state === "recording") this.recorder.stop();
      this.stream?.getTracks().forEach((track) => track.stop());
      if (this.context && this.context.state !== "closed") this.context.close();
    }
  }

  const clock = (ms) => {
    const s = Math.floor(ms / 1000);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };

  // `ctx` the shell's, `input` the message box, `speech()` what GET /api/state says of the recognizer (panels/speech.py)
  // or nothing, `tell(words)` a passing word under the box.
  function create({ ctx, input, speech, tell }) {
    const w = () => paI18n.words("voice");
    const node = el("div", "chat-voice");
    const cancel = iconButton("icon-btn chat-voice-cancel", I.x, w().cancel, () => discard());
    const wave = el("span", "chat-wave");
    wave.setAttribute("role", "img");
    const bars = Array.from({ length: BARS }, () => wave.appendChild(el("i")));
    const time = el("span", "chat-voice-time");
    // Told once as the words are on their way; the clock is not read out.
    const status = el("span", "chat-voice-status");
    status.setAttribute("role", "status");
    const mic = iconButton("icon-btn chat-mic", I.mic, "", () =>
      phase === "recording" ? finish() : phase === "idle" && (now()?.ready ? begin() : prepare()));
    node.append(cancel, wave, time, status, mic);
    // idle, preparing (the local model downloaded or loaded), starting (the microphone asked for), recording, transcribing.
    let phase = "idle";
    // GET /api/speech's answer, newer than the chat's state until that state is read again.
    let seen = null;
    let latest = null;
    let following = 0;
    let recording = null;
    let asking = null;
    let frame = 0;
    let limit = 0;
    let began = 0;
    let drawn = 0;
    const levels = new Array(BARS).fill(0);
    // The box is on screen: with another chat or Settings in front, the recording is thrown away and words on their way
    // go nowhere, as dsh drops late results once the session changes.
    const shown = () => input.getClientRects().length > 0;
    function now() {
      if (speech() !== seen) [seen, latest] = [speech(), null];
      return latest || seen;
    }

    function paint() {
      const on = phase !== "idle";
      const preparing = now()?.preparing;
      node.dataset.phase = phase;
      node.hidden = !on && !now()?.recognizer;
      cancel.hidden = wave.hidden = !on || phase === "preparing";
      time.hidden = !on;
      wave.setAttribute("aria-label", w().level);
      const label = w()[phase === "recording" ? "stop" : phase === "idle" && !now()?.ready ? "prepare" : "start"];
      mic.replaceChildren(svg(phase === "recording" ? I.stop : I.mic));
      mic.setAttribute("aria-label", label);
      mic.title = label;
      mic.disabled = ["preparing", "starting", "transcribing"].includes(phase);
      const said = phase === "transcribing" ? w().transcribing : phase === "preparing" && preparing ? w()[preparing.step] : "";
      if (status.textContent !== said) status.textContent = said;
      time.textContent = phase === "preparing" && preparing ? clock(preparing.elapsed * 1000) : on ? time.textContent : "";
    }

    // The local model's download and load, started or joined, followed until it is ready or failed (dsh's follow()).
    async function prepare() {
      phase = "preparing";
      paint();
      try {
        latest = await ctx.api("speech/prepare", {});
      } catch (error) {
        return end(error.message);
      }
      follow();
    }

    function follow() {
      clearTimeout(following);
      phase = "preparing";
      paint();
      const at = now();
      if (at?.preparing) {
        following = setTimeout(async () => {
          latest = await ctx.api("speech").catch(() => latest);
          follow();
        }, FOLLOW_MS);
        return;
      }
      end(at?.failed ? "prepareFailed" : "");
      if (at?.ready) tell(w().ready);
    }

    async function begin() {
      phase = "starting";
      paint();
      const made = (recording = new Recording());
      try {
        await made.start(() => end("interrupted"));
      } catch (error) {
        if (recording === made) end(error.kind || "failed");
        return;
      }
      if (recording !== made) return;
      phase = "recording";
      began = performance.now();
      // Flat, not the last recording's last level.
      levels.fill(0);
      bars.forEach((bar) => (bar.style.transform = ""));
      paint();
      limit = setTimeout(finish, now().seconds * 1000);
      frame = requestAnimationFrame(draw);
    }

    function draw(stamp) {
      if (!shown()) return discard();
      if (stamp - drawn >= FRAME_MS) {
        drawn = stamp;
        levels.shift();
        levels.push(recording.amplitude());
        bars.forEach((bar, i) => (bar.style.transform = `scaleY(${0.1 + Math.min(1, levels[i] * 5) * 0.9})`));
        time.textContent = clock(stamp - began);
      }
      frame = requestAnimationFrame(draw);
    }

    async function finish() {
      if (phase !== "recording") return;
      clearTimeout(limit);
      cancelAnimationFrame(frame);
      const made = recording;
      const mine = (asking = new AbortController());
      phase = "transcribing";
      paint();
      try {
        const wav = await made.stop(now().seconds);
        if (asking !== mine) return;
        if (!shown()) return end();
        const { text } = await ctx.api("speech", new Blob([wav], { type: "audio/wav" }), { signal: mine.signal });
        if (asking !== mine) return;
        if (!shown()) return end();
        end(text ? "" : "unheard");
        if (text) put(text);
      } catch (error) {
        if (asking === mine) end(error.kind || error.message);
      }
    }

    // What was heard at the caret, in place of what is selected, as the one edit an undo takes back.
    function put(text) {
      input.focus();
      const last = input.value.slice(0, input.selectionStart).slice(-1);
      const spaced = /\S/.test(last) && !UNSPACED.test(last) && !UNSPACED.test(text[0]) ? ` ${text}` : text;
      document.execCommand("insertText", false, spaced);
    }

    function end(problem = "") {
      recording?.release();
      recording = asking = null;
      clearTimeout(limit);
      clearTimeout(following);
      cancelAnimationFrame(frame);
      phase = "idle";
      paint();
      if (problem && problem !== "cancelled") tell(w()[problem] || w().failed);
    }

    // A preparation goes on without the page (dsh): only a recording or the words on their way are thrown away.
    function discard() {
      if (phase === "idle" || phase === "preparing") return;
      asking?.abort();
      end("cancelled");
      input.focus();
    }

    // The first Esc is the dictation's, as in Claude Code: it stops no reply and closes nothing else (chat.js, app.js);
    // captured, it comes before the box's own keys. An Esc that closes an input method's list is the input method's.
    for (const where of [input, node])
      where.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || paKit.composing(event) || phase === "idle" || phase === "preparing") return;
        event.preventDefault();
        event.stopImmediatePropagation();
        discard();
      }, true);
    document.addEventListener("visibilitychange", () => document.hidden && discard());
    paint();

    // `sync()` shows or hides the microphone as the recognizer comes or goes while it is not in use, and follows a
    // preparation another chat began.
    return { node, sync: () => phase === "idle" && (now()?.preparing ? follow() : paint()), discard };
  }

  return { create, encodeWave, Recording };
})();
