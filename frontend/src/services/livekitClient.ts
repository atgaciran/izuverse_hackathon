import { Room, RoomEvent, Track, type RemoteTrack } from 'livekit-client';

export type LiveKitStatus = 'disconnected' | 'connecting' | 'connected' | 'error';

export class LiveKitAudioClient {
  private room: Room | null = null;
  private audioElements = new Set<HTMLMediaElement>();
  private onStatus?: (status: LiveKitStatus, message?: string) => void;

  constructor(onStatus?: (status: LiveKitStatus, message?: string) => void) {
    this.onStatus = onStatus;
  }

  async connect(url: string, token: string, enableMic = false) {
    await this.disconnect();
    this.onStatus?.('connecting');

    const room = new Room({
      adaptiveStream: true,
      dynacast: true,
    });

    room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
      if (track.kind === Track.Kind.Audio) {
        const el = track.attach();
        el.autoplay = true;
        document.body.appendChild(el);
        this.audioElements.add(el);
      }
    });

    room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
      if (track.kind === Track.Kind.Audio) {
        track.detach().forEach((el) => {
          el.remove();
          this.audioElements.delete(el);
        });
      }
    });

    room.on(RoomEvent.Disconnected, () => {
      this.cleanupAudioElements();
      this.onStatus?.('disconnected');
    });

    try {
      await room.connect(url, token);
      this.room = room;
      if (enableMic) {
        await room.localParticipant.setMicrophoneEnabled(true);
      }
      this.onStatus?.('connected');
    } catch (err) {
      this.onStatus?.('error', err instanceof Error ? err.message : 'LiveKit bağlantısı kurulamadı');
      await this.disconnect();
    }
  }

  async setMicrophoneEnabled(enabled: boolean) {
    if (!this.room) return;
    await this.room.localParticipant.setMicrophoneEnabled(enabled);
  }

  private cleanupAudioElements() {
    this.audioElements.forEach((el) => el.remove());
    this.audioElements.clear();
  }

  async disconnect() {
    this.cleanupAudioElements();
    if (this.room) {
      await this.room.disconnect();
      this.room = null;
    }
    this.onStatus?.('disconnected');
  }
}
