import { useState } from 'react';
import { FiLogIn, FiPlusCircle, FiShield } from 'react-icons/fi';
import { createSession, getSession } from '../../services/api';

interface JoinSessionModalProps {
  initialRoomCode?: string;
  onJoined: (params: {
    sessionId: string;
    roomCode: string;
    userId: string;
    userName: string;
    password?: string;
  }) => void;
}

export function JoinSessionModal({ initialRoomCode = '', onJoined }: JoinSessionModalProps) {
  const [userName, setUserName] = useState('');
  const [roomCode, setRoomCode] = useState(initialRoomCode);
  const [customRoomCode, setCustomRoomCode] = useState('');
  const [roomTitle, setRoomTitle] = useState('');
  const [roomPassword, setRoomPassword] = useState('');
  const [mode, setMode] = useState<'join' | 'create'>(initialRoomCode ? 'join' : 'create');
  const [kvkkAccepted, setKvkkAccepted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = userName.trim();
    if (!cleanName) {
      setError('Lütfen ad ve soyadınızı girin.');
      return;
    }
    if (!kvkkAccepted) {
      setError('Devam etmek için KVKK Aydınlatma Metnini onaylamanız gerekir.');
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const userId = `u_${Math.random().toString(36).slice(2, 10)}`;

      if (mode === 'create') {
        const created = await createSession(
          roomTitle.trim() || 'Canlı Oturum',
          customRoomCode.trim() || undefined,
          roomPassword.trim() || undefined
        );
        onJoined({
          sessionId: created.session_id,
          roomCode: created.room_code,
          userId,
          userName: cleanName,
          password: roomPassword.trim() || undefined,
        });
      } else {
        const cleanCode = roomCode.trim().toUpperCase();
        if (!cleanCode) {
          setError('Lütfen oda kodunu girin (örn: WB-4821).');
          setLoading(false);
          return;
        }
        const existing = await getSession(cleanCode, roomPassword.trim() || undefined);
        onJoined({
          sessionId: existing.session_id,
          roomCode: existing.room_code,
          userId,
          userName: cleanName,
          password: roomPassword.trim() || undefined,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Odaya bağlanılamadı.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-xl">
        <div className="mb-5">
          <h1 className="text-xl font-bold text-slate-900">Whiteboard-Live</h1>
          <p className="mt-1 text-xs text-slate-500">
            Konuşurken kendi kendini çizen çok kullanıcılı canlı diyagram tuvali
          </p>
        </div>

        <div className="mb-4 grid grid-cols-2 gap-2 rounded-xl bg-slate-100 p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => {
              setMode('create');
              setError(null);
            }}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-2 transition ${
              mode === 'create'
                ? 'bg-white text-sky-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <FiPlusCircle className="h-3.5 w-3.5" />
            Yeni Oda Oluştur
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('join');
              setError(null);
            }}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-2 transition ${
              mode === 'join'
                ? 'bg-white text-sky-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <FiLogIn className="h-3.5 w-3.5" />
            Oda Koduyla Katıl
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label htmlFor="wb-username" className="mb-1 block text-xs font-medium text-slate-700">
              Ad Soyad
            </label>
            <input
              id="wb-username"
              name="userName"
              value={userName}
              onChange={(e) => setUserName(e.target.value)}
              placeholder="Ad Soyad"
              autoFocus
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none"
            />
          </div>

          {mode === 'create' ? (
            <>
              <div>
                <label htmlFor="wb-title" className="mb-1 block text-xs font-medium text-slate-700">
                  Oturum Başlığı
                </label>
                <input
                  id="wb-title"
                  name="roomTitle"
                  value={roomTitle}
                  onChange={(e) => setRoomTitle(e.target.value)}
                  placeholder="Oturum Başlığı (opsiyonel)"
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="wb-custom-code"
                  className="mb-1 block text-xs font-medium text-slate-700"
                >
                  Özel Oda Kodu <span className="font-normal text-slate-400">(opsiyonel)</span>
                </label>
                <input
                  id="wb-custom-code"
                  name="customRoomCode"
                  value={customRoomCode}
                  onChange={(e) => setCustomRoomCode(e.target.value.toUpperCase())}
                  placeholder="Boş bırakılırsa rastgele üretilir (WB-XXXX)"
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-sm uppercase text-slate-900 placeholder:font-sans placeholder:normal-case placeholder:text-slate-400 focus:border-sky-500 focus:outline-none"
                />
              </div>
            </>
          ) : (
            <div>
              <label htmlFor="wb-room-code" className="mb-1 block text-xs font-medium text-slate-700">
                Oda Kodu
              </label>
              <input
                id="wb-room-code"
                name="roomCode"
                value={roomCode}
                onChange={(e) => setRoomCode(e.target.value.toUpperCase())}
                placeholder="Örn: WB-4821"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-sm uppercase text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label htmlFor="wb-password" className="mb-1 block text-xs font-medium text-slate-700">
              Oda Şifresi{' '}
              <span className="font-normal text-slate-400">
                {mode === 'create' ? '(opsiyonel — koruma için)' : '(oda şifreliyse)'}
              </span>
            </label>
            <input
              id="wb-password"
              name="roomPassword"
              type="password"
              value={roomPassword}
              onChange={(e) => setRoomPassword(e.target.value)}
              placeholder={mode === 'create' ? 'İsteğe bağlı oda şifresi' : 'Oda şifresi (varsa)'}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={kvkkAccepted}
              onChange={(e) => {
                setKvkkAccepted(e.target.checked);
                if (e.target.checked) setError(null);
              }}
              className="cursor-pointer"
            />
            <span className="inline-flex flex-wrap items-center gap-1">
              <FiShield className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
              <a
                href="https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=6698&MevzuatTur=1&MevzuatTertip=5"
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => e.stopPropagation()}
                className="font-semibold text-sky-700 underline hover:text-sky-600"
              >
                KVKK Aydınlatma Metnini
              </a>
              <span>okudum, onaylıyorum.</span>
            </span>
          </label>

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || !kvkkAccepted}
            className="w-full rounded-lg bg-sky-600 py-2.5 text-sm font-semibold text-white transition hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading
              ? 'Bağlanılıyor...'
              : mode === 'create'
              ? 'Oda Oluştur ve Başla'
              : 'Odaya Katıl'}
          </button>
        </form>
      </div>
    </div>
  );
}
