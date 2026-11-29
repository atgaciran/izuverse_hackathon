import { toPng } from 'html-to-image';
import mermaid from 'mermaid';

let mermaidInitialized = false;

export async function exportCanvasToPng(element: HTMLElement, fileName = 'whiteboard-live.png') {
  const dataUrl = await toPng(element, {
    backgroundColor: '#f8fafc',
    pixelRatio: 2,
  });

  const link = document.createElement('a');
  link.download = fileName;
  link.href = dataUrl;
  link.click();
}

function svgToBase64DataUrl(svgString: string): string {
  const utf8Bytes = new TextEncoder().encode(svgString);
  let binary = '';
  for (let i = 0; i < utf8Bytes.length; i++) {
    binary += String.fromCharCode(utf8Bytes[i]);
  }
  return `data:image/svg+xml;base64,${btoa(binary)}`;
}

export async function exportMermaidToPng(
  mermaidCode: string,
  fileName = 'whiteboard-live-mermaid.png'
) {
  if (!mermaidInitialized) {
    mermaid.initialize({
      startOnLoad: false,
      theme: 'default',
      securityLevel: 'strict',
      flowchart: {
        htmlLabels: false, // <foreignObject> olmadan saf SVG <text> üretir -> Canvas taint olmaz!
      },
    });
    mermaidInitialized = true;
  }

  const renderId = `mermaid_export_${Date.now()}`;
  let svg: string;
  try {
    const rendered = await mermaid.render(renderId, mermaidCode);
    svg = rendered.svg;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    if (msg.includes('dynamically imported module') || msg.includes('Importing a module script failed')) {
      throw new Error('Uygulama sunucuda güncellendi. Lütfen sayfayı yenileyip (F5) tekrar deneyin.');
    }
    throw err;
  }

  const parser = new DOMParser();
  const doc = parser.parseFromString(svg, 'image/svg+xml');
  const svgEl = doc.documentElement;

  let width = parseFloat(svgEl.getAttribute('width') || '0');
  let height = parseFloat(svgEl.getAttribute('height') || '0');

  const viewBox = svgEl.getAttribute('viewBox');
  if (viewBox) {
    const parts = viewBox.trim().split(/[\s,]+/).map(Number);
    if (parts.length === 4 && parts[2] > 0 && parts[3] > 0) {
      width = parts[2];
      height = parts[3];
    }
  }

  if (!width || !height) {
    width = 800;
    height = 600;
  }

  svgEl.setAttribute('width', String(width));
  svgEl.setAttribute('height', String(height));
  svgEl.setAttribute('xmlns', 'http://www.w3.org/2000/svg');

  const serializedSvg = new XMLSerializer().serializeToString(svgEl);
  const dataUrl = svgToBase64DataUrl(serializedSvg);

  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('Mermaid SVG görsele dönüştürülemedi'));
    image.src = dataUrl;
  });

  const scale = 2;
  const padding = 32;
  const canvas = document.createElement('canvas');
  canvas.width = Math.ceil((width + padding * 2) * scale);
  canvas.height = Math.ceil((height + padding * 2) * scale);

  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas bağlamı oluşturulamadı');

  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.scale(scale, scale);
  ctx.drawImage(img, padding, padding, width, height);

  const pngUrl = canvas.toDataURL('image/png');
  const link = document.createElement('a');
  link.download = fileName;
  link.href = pngUrl;
  link.click();
}

export function downloadTextFile(content: string, fileName: string, mime = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.download = fileName;
  link.href = url;
  link.click();
  URL.revokeObjectURL(url);
}
