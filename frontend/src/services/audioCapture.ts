// Tarayıcı mikrofonundan ses paketleri (chunk) yakalar.
// Her kullanıcı kendi cihazından bağlandığı için user_id WebSocket bağlantısından otomatik bilinir.

export interface AudioCaptureCallbacks {
  onAudioChunk: (audioBase64: string, mimeType: string, seq: number) => void;
  onError?: (message: string) => void;
}

export class MicrophoneCapture {
  private mediaRecorder: MediaRecorder | null = null;
  private stream: MediaStream | null = null;
  private seq = 0;

  async start(callbacks: AudioCaptureCallbacks, timesliceMs = 2000) {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : 'audio/webm';

      this.mediaRecorder = new MediaRecorder(this.stream, { mimeType });
      this.seq = 0;

      this.mediaRecorder.ondataavailable = async (event) => {
        if (event.data.size === 0) return;
        const buffer = await event.data.arrayBuffer();
        const bytes = new Uint8Array(buffer);
        let binary = '';
        for (let i = 0; i < bytes.byteLength; i++) {
          binary += String.fromCharCode(bytes[i]);
        }
        callbacks.onAudioChunk(btoa(binary), mimeType, ++this.seq);
      };

      this.mediaRecorder.start(timesliceMs);
    } catch (err) {
      callbacks.onError?.(err instanceof Error ? err.message : 'Mikrofon erişimi alınamadı.');
    }
  }

  stop() {
    if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
      this.mediaRecorder.stop();
    }
    this.stream?.getTracks().forEach((track) => track.stop());
    this.mediaRecorder = null;
    this.stream = null;
  }
}
