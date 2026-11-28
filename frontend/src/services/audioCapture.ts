// Tarayıcı mikrofonundan bağımsız, geçerli WebM başlıklı ses klipleri yakalar.
// - Groq ücretsiz planı (20 istek/dk) için 4.5 sn pencere + sessizlik filtresi (VAD) kullanır.
// - Konuşma yoksa sunucuya / Groq'a hiç istek atmaz.

export interface AudioCaptureCallbacks {
  onAudioChunk: (audioBase64: string, mimeType: string, seq: number) => void;
  onError?: (message: string) => void;
}

const SILENCE_RMS_THRESHOLD = 0.015;

export class MicrophoneCapture {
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

      // Sessizlik filtresi (VAD) için Web Audio Analyser kur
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
