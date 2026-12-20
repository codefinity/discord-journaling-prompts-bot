"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.curation import ReviewPromptUseCase, SubmitPromptUseCase
from bot.core.ports.driving.commands.journaling import ReactToPromptUseCase, ShowPromptUseCase
from bot.core.ports.driving.queries.curation import GetReviewCardUseCase
from bot.core.ports.driving.queries.journaling import GetPromptCardUseCase


@dataclass(frozen=True)
class DiscordUseCases:
    # --- Commands ---
    show_prompt: ShowPromptUseCase  # /journalingprompt
    react_to_prompt: ReactToPromptUseCase  # the Like and Dislike buttons
    submit_prompt: SubmitPromptUseCase  # /addjournalingprompt's Submit Prompt (main.py adds the review card)
    review_prompt: ReviewPromptUseCase  # the review card's Approve and Reject buttons

    # --- Queries ---
    get_prompt_card: GetPromptCardUseCase  # what a prompt's card shows
    get_review_card: GetReviewCardUseCase  # what a review card shows, and where it goes
