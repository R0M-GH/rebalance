"""Sentiment signal scaffold (Phase 4)."""

from __future__ import annotations


class SentimentSignal:
    """Scaffold class for future sentiment-driven position adjustments."""

    def get_sentiment_zscore(self) -> float:
        """
        Compute z-score of current sentiment vs rolling historical baseline.

        Returns:
            Negative values imply fearful news; positive implies calmer tone.
        """
        pass

    def adjust_position_for_sentiment(
        self,
        base_position: float,
        sentiment_zscore: float,
    ) -> float:
        """
        Adjust base position using sentiment conditions near regime boundaries.

        Args:
            base_position: Position produced by primary signal stack.
            sentiment_zscore: Current sentiment z-score.
        """
        pass
