"""The use cases the API calls, each typed by its driving port.

main.py builds the implementations and hands them to create_app. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.curation import ReviewPromptUseCase, SubmitPromptUseCase
from bot.core.ports.driving.queries.curation import ListGuildPromptsUseCase, ListMyPromptsUseCase
from bot.core.ports.driving.queries.journaling import ListJournalingChannelsUseCase


@dataclass(frozen=True)
class ApiUseCases:
    # --- Commands ---
    submit_prompt: SubmitPromptUseCase  # POST /prompts
    review_prompt: ReviewPromptUseCase  # POST /prompts/{id}/approve and /reject

    # --- Queries ---
    list_journaling_channels: ListJournalingChannelsUseCase  # GET /channels
    list_guild_prompts: ListGuildPromptsUseCase  # GET /guilds/{id}/prompts
    list_my_prompts: ListMyPromptsUseCase  # GET /prompts/mine
