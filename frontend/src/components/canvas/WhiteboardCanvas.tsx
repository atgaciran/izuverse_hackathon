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
