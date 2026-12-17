"""Pedalway ride-feed ETL.

Loads operator ride exports into a SQLite warehouse and writes the daily
station report. See docs/DATA_CONTRACT.md for the rules the output follows
and docs/PIPELINE.md for how the stages fit together.
"""

__version__ = "2.3.1"
