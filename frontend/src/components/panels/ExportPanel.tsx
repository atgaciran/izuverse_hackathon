import { useState } from 'react';
import { FiCode, FiDownload, FiImage } from 'react-icons/fi';
import { fromReactFlow, useWhiteboardStore } from '../../store/useWhiteboardStore';
import { graphToMermaid } from '../../utils/graphToMermaid';
import {
  downloadTextFile,
  exportCanvasToPng,
  exportMermaidToPng,
} from '../../utils/exportHelpers';

interface ExportPanelProps {
  canvasRef: React.RefObject<HTMLDivElement | null>;
}

export function ExportPanel({ canvasRef }: ExportPanelProps) {
  const rfNodes = useWhiteboardStore((s) => s.rfNodes);
  const rfEdges = useWhiteboardStore((s) => s.rfEdges);
  const exportGraphState = useWhiteboardStore((s) => s.exportGraphState);
  const [exportingMermaid, setExportingMermaid] = useState(false);

  const { nodes, edges } = fromReactFlow(rfNodes, rfEdges);
  const mermaidCode = graphToMermaid(nodes, edges);

  const handlePngExport = async () => {
    if (!canvasRef.current) return;
    await exportCanvasToPng(canvasRef.current, 'whiteboard-live.png');
  };

  const handleMermaidPngExport = async () => {
    try {
      setExportingMermaid(true);
      await exportMermaidToPng(mermaidCode, 'whiteboard-live-mermaid.png');
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Mermaid PNG oluşturulamadı');
    } finally {
      setExportingMermaid(false);
    }
  };

  const handleJsonDownload = () => {
    const jsonText = JSON.stringify(exportGraphState(), null, 2);
    downloadTextFile(jsonText, 'whiteboard-live.json', 'application/json');
  };

  const handleMermaidDownload = () => {
    downloadTextFile(mermaidCode, 'whiteboard-live.mmd', 'text/plain');
  };

  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
        Dışa Aktarma
      </div>

      <div className="grid grid-cols-1 gap-2">
        <button
          onClick={handlePngExport}
          className="flex items-center justify-center gap-2 rounded-lg bg-sky-600 px-3 py-2.5 text-xs font-medium text-white hover:bg-sky-500"
        >
          <FiImage className="h-4 w-4" />
          Tuvali PNG Olarak İndir
        </button>

        <button
          onClick={handleMermaidPngExport}
          disabled={exportingMermaid}
          className="flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-3 py-2.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-60"
        >
          <FiImage className="h-4 w-4" />
          {exportingMermaid ? 'Mermaid PNG Hazırlanıyor...' : 'Mermaid Diyagramını PNG İndir'}
        </button>

        <button
          onClick={handleJsonDownload}
          className="flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          <FiCode className="h-4 w-4" />
          JSON Olarak Dışa Aktar
        </button>

        <button
          onClick={handleMermaidDownload}
          className="flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          <FiDownload className="h-4 w-4" />
          Mermaid (.mmd) Dosyası İndir
        </button>
      </div>
    </div>
  );
}
