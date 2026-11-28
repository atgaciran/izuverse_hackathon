"""PatchOp işlemlerini GraphState üzerine güvenli şekilde uygulayan motor."""

from typing import Optional

from app.models.graph import GraphEdge, GraphNode, GraphState, PatchOp, SpeakerInfo


def sanitize_graph_state(graph: GraphState) -> GraphState:
    """Var olmayan düğümlere işaret eden kırık kenarları (orphan edges) temizler."""
    valid_node_ids = {n.id for n in graph.nodes}
    clean_edges = [
        e for e in graph.edges if e.source in valid_node_ids and e.target in valid_node_ids
    ]
    return graph.model_copy(update={"edges": clean_edges})


def apply_patch_operations(
    graph: GraphState,
    operations: list[PatchOp],
    speaker: Optional[SpeakerInfo] = None,
) -> tuple[GraphState, list[PatchOp]]:
    """PatchOp listesini graf üzerine uygular ve yalnızca geçerli uygulanan ops'u döner."""
    nodes_by_id: dict[str, GraphNode] = {n.id: n for n in graph.nodes}
    edges_by_id: dict[str, GraphEdge] = {e.id: e for e in graph.edges}
    applied: list[PatchOp] = []

    for op in operations:
        raw_node = (
            op.node.model_dump(by_alias=True)
            if hasattr(op.node, "model_dump")
            else (dict(op.node) if op.node else None)
        )
        raw_edge = (
            op.edge.model_dump(by_alias=True)
            if hasattr(op.edge, "model_dump")
            else (dict(op.edge) if op.edge else None)
        )

        if op.op == "add_node" and raw_node:
            node_data = dict(raw_node)
            if speaker and not node_data.get("speaker"):
                node_data["speaker"] = speaker.model_dump(by_alias=True)
            node = GraphNode.model_validate(node_data)
            nodes_by_id[node.id] = node
            applied.append(PatchOp(op="add_node", node=node.model_dump(by_alias=True)))

        elif op.op == "update_node" and raw_node:
            target_id = op.target_id or raw_node.get("id")
            if target_id and target_id in nodes_by_id:
                existing = nodes_by_id[target_id].model_dump(by_alias=True)
                existing.update(raw_node)
                updated = GraphNode.model_validate(existing)
                nodes_by_id[updated.id] = updated
                applied.append(
                    PatchOp(
                        op="update_node",
                        target_id=updated.id,
                        node=updated.model_dump(by_alias=True),
                    )
                )

        elif op.op == "delete_node":
            target_id = op.target_id or (raw_node.get("id") if raw_node else None)
            if target_id and target_id in nodes_by_id:
                del nodes_by_id[target_id]
                # Silinen düğüme bağlı kenarları da temizle
                edges_by_id = {
                    eid: e
                    for eid, e in edges_by_id.items()
                    if e.source != target_id and e.target != target_id
                }
                applied.append(PatchOp(op="delete_node", target_id=target_id))

        elif op.op == "add_edge" and raw_edge:
            edge = GraphEdge.model_validate(raw_edge)
            if edge.source in nodes_by_id and edge.target in nodes_by_id:
                edges_by_id[edge.id] = edge
                applied.append(PatchOp(op="add_edge", edge=edge.model_dump(by_alias=True)))

        elif op.op == "delete_edge":
            target_id = op.target_id or (raw_edge.get("id") if raw_edge else None)
            if target_id and target_id in edges_by_id:
                del edges_by_id[target_id]
                applied.append(PatchOp(op="delete_edge", target_id=target_id))

    new_graph = graph.model_copy(
        update={
            "nodes": list(nodes_by_id.values()),
            "edges": list(edges_by_id.values()),
        }
    )
    return sanitize_graph_state(new_graph), applied
