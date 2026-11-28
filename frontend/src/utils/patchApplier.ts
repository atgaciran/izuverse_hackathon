import type { GraphEdge, GraphNode, PatchOp } from '../types/graph';

export function applyPatchOps(
  nodes: GraphNode[],
  edges: GraphEdge[],
  ops: PatchOp[]
): { nodes: GraphNode[]; edges: GraphEdge[] } {
  let nextNodes = [...nodes];
  let nextEdges = [...edges];

  for (const op of ops) {
    const resolvedTargetId = op.targetId ?? op.target_id;
    switch (op.op) {
      case 'add_node':
        if (op.node && !nextNodes.some((n) => n.id === op.node!.id)) {
          nextNodes.push(op.node);
        }
        break;
      case 'update_node':
        if (op.node) {
          nextNodes = nextNodes.map((n) => (n.id === op.node!.id ? { ...n, ...op.node } : n));
        }
        break;
      case 'delete_node':
        if (resolvedTargetId) {
          nextNodes = nextNodes.filter((n) => n.id !== resolvedTargetId);
          nextEdges = nextEdges.filter(
            (e) => e.source !== resolvedTargetId && e.target !== resolvedTargetId
          );
        }
        break;
      case 'add_edge':
        if (op.edge && !nextEdges.some((e) => e.id === op.edge!.id)) {
          nextEdges.push(op.edge);
        }
        break;
      case 'delete_edge':
        if (resolvedTargetId) {
          nextEdges = nextEdges.filter((e) => e.id !== resolvedTargetId);
        }
        break;
    }
  }

  return { nodes: nextNodes, edges: nextEdges };
}
