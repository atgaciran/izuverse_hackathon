import dagre from '@dagrejs/dagre';
import { Position, type Edge, type Node } from '@xyflow/react';

const DEFAULT_NODE_WIDTH = 220;
const DEFAULT_NODE_HEIGHT = 84;

export function applyDagreLayout(
  nodes: Node[],
  edges: Edge[],
  direction: 'TB' | 'LR' = 'TB',
  respectPinned = true
): Node[] {
  const isHorizontal = direction === 'LR';
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: direction, ranksep: 70, nodesep: 50 });

  const dimensions = new Map<string, { width: number; height: number }>();

  nodes.forEach((node) => {
    const width = node.measured?.width ?? DEFAULT_NODE_WIDTH;
    const height = node.measured?.height ?? DEFAULT_NODE_HEIGHT;
    dimensions.set(node.id, { width, height });
    g.setNode(node.id, { width, height });
  });

  edges.forEach((edge) => {
    g.setEdge(edge.source, edge.target);
  });

  dagre.layout(g);

  return nodes.map((node) => {
    const isPinned = Boolean(node.data?.pinned);
    if (respectPinned && isPinned) {
      return node;
    }

    const pos = g.node(node.id);
    const dim = dimensions.get(node.id);
    if (!pos || !dim) return node;

    // Dagre düğümün MERKEZ (center) koordinatını döner;
    // React Flow (nodeOrigin=[0,0]) ise SOL ÜST KÖŞE (top-left) bekler.
    return {
      ...node,
      targetPosition: isHorizontal ? Position.Left : Position.Top,
      sourcePosition: isHorizontal ? Position.Right : Position.Bottom,
      position: {
        x: pos.x - dim.width / 2,
        y: pos.y - dim.height / 2,
      },
    };
  });
}
