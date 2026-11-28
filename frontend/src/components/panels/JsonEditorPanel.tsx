import { useEffect, useState } from 'react';
import CodeMirror from '@uiw/react-codemirror';
import { json } from '@codemirror/lang-json';
import { FiAlertCircle, FiCheck, FiEdit3, FiX } from 'react-icons/fi';
import { fromReactFlow, useWhiteboardStore } from '../../store/useWhiteboardStore';
import { validateGraphJson } from '../../utils/graphSchema';

export function JsonEditorPanel() {
  const rfNodes = useWhiteboardStore((s) => s.rfNodes);
  const rfEdges = useWhiteboardStore((s) => s.rfEdges);
  const mode = useWhiteboardStore((s) => s.mode);
  const startInterrupt = useWhiteboardStore((s) => s.startInterrupt);
  const resumeWithGraph = useWhiteboardStore((s) => s.resumeWithGraph);
  const cancelInterrupt = useWhiteboardStore((s) => s.cancelInterrupt);

  const [code, setCode] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const current = fromReactFlow(rfNodes, rfEdges);
    setCode(JSON.stringify(current, null, 2));
    setError(null);
  }, [rfNodes, rfEdges, mode]);

  const handleApplyAndResume = () => {
    const result = validateGraphJson(code);
    if (!result.ok) {
      setError(result.error);
      return;
    }
    setError(null);
    resumeWithGraph(result.data.nodes, result.data.edges);
  };

  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Canlı Graf JSON ({mode === 'PAUSED_EDITING' ? 'Düzenleme Açık' : 'Salt Okunur'})
        </span>
        {mode === 'LIVE' ? (
          <button
            onClick={startInterrupt}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 hover:bg-amber-100"
          >
            <FiEdit3 className="h-3.5 w-3.5" />
            Interrupt & Düzenle
          </button>
        ) : (
          <div className="flex items-center gap-1.5">
            <button
              onClick={cancelInterrupt}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-100 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-200"
            >
              <FiX className="h-3.5 w-3.5" />
              İptal
            </button>
            <button
              onClick={handleApplyAndResume}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-500"
            >
              <FiCheck className="h-3.5 w-3.5" />
              Devam Et
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-2 text-xs text-rose-700">
          <FiAlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="flex-1 overflow-auto rounded-lg border border-slate-200 bg-white">
        <CodeMirror
          value={code}
          height="100%"
          theme="light"
          editable={mode === 'PAUSED_EDITING'}
          extensions={[json()]}
          onChange={(val) => {
            setCode(val);
            const check = validateGraphJson(val);
            setError(check.ok ? null : check.error);
          }}
        />
      </div>
    </div>
  );
}
