import {
  Background,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from '@xyflow/react';
import type { NodeType } from '../../types/graph';
import { useWhiteboardStore } from '../../store/useWhiteboardStore';
import { nodeTypes } from './CustomNodes';
import { SelectionInspector } from './SelectionInspector';

interface WhiteboardCanvasProps {
  canvasRef: React.RefObject<HTMLDivElement | null>;
}

function WhiteboardCanvasInner({ canvasRef }: WhiteboardCanvasProps) {
  const mode = useWhiteboardStore((s) => s.mode);
  const lockOwner = useWhiteboardStore((s) => s.lockOwner);
  const currentUser = useWhiteboardStore((s) => s.currentUser);
  const aiProcessing = useWhiteboardStore((s) => s.aiProcessing);
  const rfNodes = useWhiteboardStore((s) => s.rfNodes);
  const rfEdges = useWhiteboardStore((s) => s.rfEdges);
  const onNodesChange = useWhiteboardStore((s) => s.onNodesChange);
  const onEdgesChange = useWhiteboardStore((s) => s.onEdgesChange);
  const onConnect = useWhiteboardStore((s) => s.onConnect);
  const addNodeAt = useWhiteboardStore((s) => s.addNodeAt);
  const setSelection = useWhiteboardStore((s) => s.setSelection);
  const { screenToFlowPosition } = useReactFlow();

  const isEditing = mode === 'PAUSED_EDITING' && lockOwner?.userId === currentUser.userId;

  const onDragOver = (event: React.DragEvent) => {
    if (!isEditing) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
  };

  const onDrop = (event: React.DragEvent) => {
    if (!isEditing) return;
    event.preventDefault();
    const nodeType = event.dataTransfer.getData('application/whiteboard-node-type') as NodeType;
    if (!nodeType) return;

    const position = screenToFlowPosition({
      x: event.clientX,
      y: event.clientY,
    });
    addNodeAt(nodeType, position);
  };

  return (
    <div ref={canvasRef} className="relative h-full w-full bg-slate-50">
      {aiProcessing && mode === 'LIVE' && (
        <div className="pointer-events-none absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-2 rounded-full border border-sky-200 bg-white/95 px-3.5 py-1.5 text-xs font-medium text-sky-700 shadow-sm backdrop-blur">
          <span className="h-2 w-2 animate-ping rounded-full bg-sky-500" />
          AI konuşmayı analiz edip şemaya çeviriyor...
        </div>
      )}

      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        onDragOver={onDragOver}
        onDrop={onDrop}
        onNodeClick={(_e, node) => isEditing && setSelection(node.id, null)}
        onEdgeClick={(_e, edge) => isEditing && setSelection(null, edge.id)}
        onPaneClick={() => setSelection(null, null)}
        nodesDraggable={isEditing}
        nodesConnectable={isEditing}
        elementsSelectable={isEditing}
        deleteKeyCode={isEditing ? ['Backspace', 'Delete'] : null}
        proOptions={{ hideAttribution: true }}
        fitView
        colorMode="light"
      >
        <Background gap={20} size={1} color="#cbd5e1" />
        <Controls />
      </ReactFlow>

      <SelectionInspector />
    </div>
  );
}

export function WhiteboardCanvas({ canvasRef }: WhiteboardCanvasProps) {
  return (
    <ReactFlowProvider>
      <WhiteboardCanvasInner canvasRef={canvasRef} />
    </ReactFlowProvider>
  );
}
