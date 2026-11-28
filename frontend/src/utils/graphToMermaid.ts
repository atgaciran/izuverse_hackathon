import type { GraphEdge, GraphNode } from '../types/graph';

function formatMermaidNode(node: GraphNode): string {
  const safeLabel = node.label.replace(/"/g, "'");
  switch (node.type) {
    case 'start':
    case 'end':
      return `${node.id}(["${safeLabel}"])`;
    case 'decision':
      return `${node.id}{"${safeLabel}"}`;
    case 'actor':
      return `${node.id}[["${safeLabel}"]]`;
    default:
      return `${node.id}["${safeLabel}"]`;
  }
}

export function graphToMermaid(nodes: GraphNode[], edges: GraphEdge[]): string {
  const lines: string[] = ['flowchart TD'];

  for (const node of nodes) {
    lines.push(`  ${formatMermaidNode(node)}`);
  }

  for (const edge of edges) {
    if (edge.label) {
      const safeEdgeLabel = edge.label.replace(/"/g, "'");
      lines.push(`  ${edge.source} -->|"${safeEdgeLabel}"| ${edge.target}`);
    } else {
      lines.push(`  ${edge.source} --> ${edge.target}`);
    }
  }

  return lines.join('\n');
}
