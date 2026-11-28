"""Prompt templates and state serializers for the Whiteboard-Live AI engine."""

from app.ai_engine.prompts.graph_delta import (
    DEFAULT_MAX_CONTEXT_MESSAGES,
    GRAPH_DELTA_FEW_SHOT_EXAMPLES,
    GRAPH_DELTA_SYSTEM_INSTRUCTIONS,
    FewShotExample,
    GraphDeltaPromptBundle,
    PromptBuildError,
    build_graph_delta_prompts,
    build_graph_delta_system_prompt,
    build_graph_delta_user_prompt,
    format_few_shot_examples,
    serialize_graph_for_prompt,
)
from app.ai_engine.prompts.meeting_summary import (
    MEETING_SUMMARY_SYSTEM_INSTRUCTIONS,
    MeetingSummaryPromptBundle,
    SummaryPromptBuildError,
    build_meeting_summary_prompts,
    build_meeting_summary_system_prompt,
    build_meeting_summary_user_prompt,
    serialize_transcript_for_prompt,
)

__all__ = [
    "DEFAULT_MAX_CONTEXT_MESSAGES",
    "FewShotExample",
    "GRAPH_DELTA_FEW_SHOT_EXAMPLES",
    "GRAPH_DELTA_SYSTEM_INSTRUCTIONS",
    "GraphDeltaPromptBundle",
    "MEETING_SUMMARY_SYSTEM_INSTRUCTIONS",
    "MeetingSummaryPromptBundle",
    "PromptBuildError",
    "SummaryPromptBuildError",
    "build_graph_delta_prompts",
    "build_graph_delta_system_prompt",
    "build_graph_delta_user_prompt",
    "build_meeting_summary_prompts",
    "build_meeting_summary_system_prompt",
    "build_meeting_summary_user_prompt",
    "format_few_shot_examples",
    "serialize_graph_for_prompt",
    "serialize_transcript_for_prompt",
]
