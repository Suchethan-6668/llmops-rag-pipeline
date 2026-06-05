"""Evaluation package: Ragas-based offline quality measurement.

Contains:
    - test_dataset.json: seed questions + ground-truth answers
    - eval_pipeline:      queries the live backend and scores Faithfulness +
                          Answer Relevance with the Ragas framework.
"""

__all__ = ["eval_pipeline"]
