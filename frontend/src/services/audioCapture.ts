// İki katmanlı Türkçe STT ses yakalama:
// 1. Birincil (Chrome / Edge): Tarayıcı Web Speech API (`tr-TR`) -> Cümle bazlı, sıfır kesilme, sıfır halüsinasyon, sıfır rate-limit.
// 2. Yedek (Firefox / Safari): Bağımsız 4.5 sn WebM klipleri + Web Audio VAD -> Backend Groq Whisper STT.

export interface AudioCaptureCallbacks {
  onAudioChunk: (audioBase64: string, mimeType: string, seq: number) => void;
  onTranscript?: (text: string) => void;
  onError?: (message: string) => void;
}

const SILENCE_RMS_THRESHOLD = 0.028;

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

export class MicrophoneCapture {
  private recognition: SpeechRecognitionLike | null = null;
  private stream: MediaStream | null = null;
  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private mediaRecorder: MediaRecorder | null = null;
  private cycleTimer: number | null = null;
  private vadTimer: number | null = null;
  private peakRmsInWindow = 0;
  private running = false;
  private seq = 0;
  private mimeType = 'audio/webm';

  async start(callbacks: AudioCaptureCallbacks, windowMs = 4500) {
    const SpeechRec = getSpeechRecognitionCtor();

    // 1. Chrome/Edge üzerinde Web Speech API (tr-TR) varsa birincil olarak kullan
    if (SpeechRec && callbacks.onTranscript) {
      this.running = true;
      const rec = new SpeechRec();
      rec.lang = 'tr-TR';
      rec.continuous = true;
      rec.interimResults = false;

      rec.onresult = (event) => {
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const res = event.results[i];
          if (res.isFinal) {
            const text = res[0]?.transcript?.trim();
            if (text && text.length >= 2) {
              callbacks.onTranscript?.(text);
            }
          }
        }
      };

      rec.onerror = (event) => {
        if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
          this.running = false;
          callbacks.onError?.('Mikrofon izni reddedildi. Tarayıcı ayarlarından izin verin.');
        }
      };

      rec.onend = () => {
        // Chrome belirli sessizlikten sonra durdurur; kullanıcı kapatmadıysa otomatik devam et
        if (this.running) {
          try {
            rec.start();
          } catch {
            // Yeniden başlatma yarışını yoksay
          }
        }
      };

      this.recognition = rec;
      try {
        rec.start();
        return;
      } catch {
        this.recognition = null;
      }
    }

    // 2. Yedek: MediaRecorder (4.5 sn bağımsız WebM + VAD) -> Backend Groq Whisper
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      this.mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : 'audio/webm';

      this.audioCtx = new AudioContext();
      const source = this.audioCtx.createMediaStreamSource(this.stream);
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 1024;
      source.connect(this.analyser);

      const timeData = new Uint8Array(this.analyser.fftSize);
      this.vadTimer = window.setInterval(() => {
        if (!this.analyser) return;
        this.analyser.getByteTimeDomainData(timeData);
        let sumSq = 0;
        for (let i = 0; i < timeData.length; i++) {
          const norm = (timeData[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / timeData.length);
        if (rms > this.peakRmsInWindow) {
          this.peakRmsInWindow = rms;
        }
      }, 120);

      this.running = true;
      this.seq = 0;
      this.recordWindow(callbacks, windowMs);
    } catch (err) {
      callbacks.onError?.(err instanceof Error ? err.message : 'Mikrofon erişimi alınamadı.');
    }
  }

  private recordWindow(callbacks: AudioCaptureCallbacks, windowMs: number) {
    if (!this.running || !this.stream) return;

    const chunks: Blob[] = [];
    this.peakRmsInWindow = 0;

    const recorder = new MediaRecorder(this.stream, { mimeType: this.mimeType });
    this.mediaRecorder = recorder;

    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        chunks.push(event.data);
      }
    };

    recorder.onstop = async () => {
      const hadSpeech = this.peakRmsInWindow >= SILENCE_RMS_THRESHOLD;
      if (hadSpeech && chunks.length > 0) {
        const blob = new Blob(chunks, { type: this.mimeType });
        const buffer = await blob.arrayBuffer();
        const bytes = new Uint8Array(buffer);
        let binary = '';
        for (let i = 0; i < bytes.byteLength; i++) {
          binary += String.fromCharCode(bytes[i]);
        }
        callbacks.onAudioChunk(btoa(binary), this.mimeType, ++this.seq);
      }

      if (this.running) {
        this.recordWindow(callbacks, windowMs);
      }
    };

    recorder.start();
    this.cycleTimer = window.setTimeout(() => {
      if (recorder.state !== 'inactive') {
        recorder.stop();
      }
    }, windowMs);
  }

  stop() {
    this.running = false;
    if (this.recognition) {
      try {
        this.recognition.stop();
      } catch {
        // ignore
      }
      this.recognition = null;
    }
    if (this.cycleTimer) {
      window.clearTimeout(this.cycleTimer);
      this.cycleTimer = null;
    }
    if (this.vadTimer) {
      window.clearInterval(this.vadTimer);
      this.vadTimer = null;
    }
    if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
      this.mediaRecorder.stop();
    }
    this.audioCtx?.close().catch(() => {});
    this.audioCtx = null;
    this.analyser = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.mediaRecorder = null;
    this.stream = null;
  }
}
