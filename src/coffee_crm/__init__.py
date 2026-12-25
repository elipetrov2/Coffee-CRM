"""Coffee CRM: CSV-to-SQLite ETL and SMS Loyalty Targeting Pipeline."""

from .pipeline import PipelineResult, run_pipeline

__all__ = ["PipelineResult", "run_pipeline"]
