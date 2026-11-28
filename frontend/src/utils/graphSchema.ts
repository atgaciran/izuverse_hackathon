import { z } from 'zod';

export const speakerInfoSchema = z.object({
  userId: z.string(),
  name: z.string(),
  color: z.string(),
  timestamp: z.string(),
});

export const graphNodeSchema = z.object({
  id: z.string().min(1),
  type: z.enum(['start', 'process', 'decision', 'actor', 'note', 'end']),
  label: z.string().min(1),
  description: z.string().optional(),
  speaker: speakerInfoSchema.optional(),
  position: z.object({ x: z.number(), y: z.number() }).optional(),
  pinned: z.boolean().optional(),
});

export const graphEdgeSchema = z.object({
  id: z.string().min(1),
  source: z.string().min(1),
  target: z.string().min(1),
  label: z.string().optional(),
  animated: z.boolean().optional(),
});

export const graphEditablePayloadSchema = z.object({
  nodes: z.array(graphNodeSchema),
  edges: z.array(graphEdgeSchema),
});

export function validateGraphJson(rawJson: string) {
  try {
    const parsed = JSON.parse(rawJson);
    const result = graphEditablePayloadSchema.safeParse(parsed);
    if (!result.success) {
      return {
        ok: false as const,
        error: result.error.issues.map((i) => `${i.path.join('.')}: ${i.message}`).join(' | '),
      };
    }
    return { ok: true as const, data: result.data };
  } catch (err) {
    return {
      ok: false as const,
      error: err instanceof Error ? err.message : 'Geçersiz JSON formatı',
    };
  }
}
